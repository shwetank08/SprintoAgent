"""The outside services the reply agent acts through: mailbox, calendar and CRM.

Each has a local version, which works with no accounts (emails go to the test outbox, the calendar only knows
meetings booked here, the CRM is the crm_log table), and a Google version for Gmail and Google Calendar, used
once `python adapters.py connect` has stored an OAuth token.

Failures are sorted for the retry table: TransientError may succeed if tried again, PermanentError will not.
"""
import base64
import hashlib
import json
import re
import socket
import sys
import urllib.error
from datetime import datetime, timezone
from email.mime.text import MIMEText
from email.utils import parseaddr
from pathlib import Path

import discovery

DATA = Path(__file__).resolve().parent / "data"
CLIENT_FILE = DATA / "google_client.json"   # OAuth client downloaded from Google Cloud (never committed: data/ is ignored)
TOKEN_FILE = DATA / "google_token.json"     # created by `python adapters.py connect`
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",       # read replies in the threads the agent started
    "https://www.googleapis.com/auth/calendar.events",      # create the meeting
    "https://www.googleapis.com/auth/calendar.freebusy",    # see busy times without reading event details
]
IST = "Asia/Kolkata"


class TransientError(Exception):
    """Time-out, rate limit or server error: worth another try."""


class PermanentError(Exception):
    """Access revoked, invalid address or bad input: trying again will not help."""


class SlotTaken(Exception):
    """The chosen time stopped being free before it could be booked. A normal outcome, not a failure."""


def classify_error(error):
    """Turn any exception into TransientError or PermanentError for the retry table."""
    if isinstance(error, (TransientError, PermanentError, SlotTaken)):
        return error
    status = getattr(getattr(error, "resp", None), "status", None) or getattr(error, "code", None)
    if isinstance(status, int):
        if status == 429 or status >= 500:
            return TransientError(f"HTTP {status}")
        if status in (401, 403):
            return PermanentError(f"HTTP {status}: access was refused. Reconnect Google in Settings.")
        return PermanentError(f"HTTP {status}")
    if isinstance(error, (TimeoutError, socket.timeout, ConnectionError, urllib.error.URLError)):
        return TransientError(type(error).__name__)
    if type(error).__name__ == "RefreshError":
        return PermanentError("Google access expired or was revoked. Reconnect Google in Settings.")
    return PermanentError(f"{type(error).__name__}: {error}")


def message_id_for(key):
    """A fixed Message-ID per send key, so a retried send can be found instead of sent twice."""
    return f"<{hashlib.sha256(key.encode()).hexdigest()[:24]}@sprinto-agent>"


# ---------------------------------------------------------------- local versions

class LocalMailbox:
    name = "local"
    connected = False

    def send(self, to, subject, body, key, thread_ref=None):
        """Nothing leaves the computer: the messages table is the test outbox."""
        return {"message_id": f"local:{key}", "thread_ref": thread_ref or f"local:{key}"}

    def fetch_replies(self, thread_ref):
        return []   # replies are pasted in by hand on the Replies page


class LocalCalendar:
    name = "local"
    connected = False

    def busy(self, start, end):
        with discovery.connect() as db:
            rows = db.execute("SELECT start, end FROM meetings WHERE status='booked' AND end > ? AND start < ?",
                              (start.isoformat(), end.isoformat())).fetchall()
        return [(datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])) for r in rows]

    def create_event(self, start, end, summary, attendee, description, key):
        return f"local:{key}"


class LocalCRM:
    name = "local"

    def record(self, thread_id, event, detail):
        """The crm_log table is the CRM record until a real CRM is connected."""
        return True


# ---------------------------------------------------------------- Google versions

def google_ready():
    return TOKEN_FILE.exists()


def _google_service(api, version):
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as error:
        raise PermanentError("Google libraries are not installed. Run: pip install -r requirements.txt") from error
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as error:
            raise classify_error(error) from error
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return build(api, version, credentials=creds, cache_discovery=False)


def _call(request):
    try:
        return request.execute(num_retries=0)
    except Exception as error:
        raise classify_error(error) from error


class GmailMailbox:
    name = "gmail"
    connected = True

    def __init__(self, service=None):
        self._service = service
        self._address = None

    @property
    def service(self):
        if self._service is None:
            self._service = _google_service("gmail", "v1")
        return self._service

    def own_address(self):
        """The connected account's address, looked up once (polling runs every few seconds)."""
        if self._address is None:
            self._address = _call(self.service.users().getProfile(userId="me"))["emailAddress"].lower()
        return self._address

    def send(self, to, subject, body, key, thread_ref=None):
        users = self.service.users()
        message_id = message_id_for(key)
        found = _call(users.messages().list(userId="me", q=f"rfc822msgid:{message_id.strip('<>')}", maxResults=1))
        if found.get("messages"):                       # an earlier attempt did send: don't send it again
            sent = found["messages"][0]
            return {"message_id": sent["id"], "thread_ref": sent["threadId"]}
        mime = MIMEText(body, "plain", "utf-8")
        mime["To"], mime["Subject"], mime["Message-ID"] = to, subject, message_id
        payload = {"raw": base64.urlsafe_b64encode(mime.as_bytes()).decode()}
        if thread_ref:
            payload["threadId"] = thread_ref
            last = _call(users.threads().get(userId="me", id=thread_ref, format="metadata",
                                             metadataHeaders=["Message-ID"]))["messages"][-1]
            parent = next((h["value"] for h in last["payload"].get("headers", []) if h["name"].lower() == "message-id"), "")
            if parent:
                mime["In-Reply-To"] = mime["References"] = parent
                payload["raw"] = base64.urlsafe_b64encode(mime.as_bytes()).decode()
        sent = _call(users.messages().send(userId="me", body=payload))
        return {"message_id": sent["id"], "thread_ref": sent["threadId"]}

    def fetch_replies(self, thread_ref):
        """Messages in the thread that were not sent by the Growth Lead, oldest first."""
        me = self.own_address()
        thread = _call(self.service.users().threads().get(userId="me", id=thread_ref, format="full"))
        replies = []
        for message in thread.get("messages", []):
            headers = {h["name"].lower(): h["value"] for h in message["payload"].get("headers", [])}
            if parseaddr(headers.get("from", ""))[1].lower() == me:
                continue
            replies.append({"id": message["id"], "text": strip_quoted(plain_text(message["payload"])),
                            "auto": "auto-submitted" in headers and headers["auto-submitted"] != "no"})
        return replies


class GoogleCalendar:
    name = "google"
    connected = True

    def __init__(self, service=None):
        self._service = service

    @property
    def service(self):
        if self._service is None:
            self._service = _google_service("calendar", "v3")
        return self._service

    def busy(self, start, end):
        result = _call(self.service.freebusy().query(body={
            "timeMin": start.astimezone(timezone.utc).isoformat(), "timeMax": end.astimezone(timezone.utc).isoformat(),
            "items": [{"id": "primary"}]}))
        calendar = result["calendars"]["primary"]
        if calendar.get("errors"):
            raise PermanentError(f"Calendar busy times unavailable: {calendar['errors'][0].get('reason')}")
        return [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                 datetime.fromisoformat(b["end"].replace("Z", "+00:00"))) for b in calendar.get("busy", [])]

    def create_event(self, start, end, summary, attendee, description, key):
        events = self.service.events()
        existing = _call(events.list(calendarId="primary", privateExtendedProperty=f"booking_key={key}", maxResults=1))
        if existing.get("items"):                      # booked by an earlier attempt
            return existing["items"][0]["id"]
        event = _call(events.insert(calendarId="primary", sendUpdates="all", body={
            "summary": summary, "description": description,
            "start": {"dateTime": start.isoformat(), "timeZone": IST},
            "end": {"dateTime": end.isoformat(), "timeZone": IST},
            "attendees": [{"email": attendee}],
            "extendedProperties": {"private": {"booking_key": key}},
        }))
        return event["id"]


def plain_text(payload):
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "replace")
    for part in payload.get("parts", []) or []:
        text = plain_text(part)
        if text:
            return text
    return ""


def strip_quoted(text):
    """Keep only the new part of a reply: drop quoted lines and everything after 'On … wrote:'."""
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if re.match(r"^\s*On .+wrote:\s*$", line) or line.strip().startswith("-----Original Message"):
            break
        if not line.lstrip().startswith(">"):
            lines.append(line)
    return "\n".join(lines).strip()


# ---------------------------------------------------------------- choosing which to use

def mailbox():
    return GmailMailbox() if google_ready() else LocalMailbox()


def calendar():
    return GoogleCalendar() if google_ready() else LocalCalendar()


def crm():
    return LocalCRM()


def status():
    connected = google_ready()
    return {"gmail": connected, "calendar": connected, "client_file": CLIENT_FILE.exists(), "crm": "local"}


def connect():
    """Open Google's sign-in page once and store the token. Run: python adapters.py connect"""
    if not CLIENT_FILE.exists():
        sys.exit(f"Save your OAuth client file as {CLIENT_FILE} first (see README: Connect Gmail and Calendar).")
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        sys.exit("Install the Google libraries first: pip install -r requirements.txt")
    creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES).run_local_server(port=0)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    print(f"Connected. Token saved to {TOKEN_FILE}. Restart the dashboard server.")


def disconnect():
    if TOKEN_FILE.exists():
        TOKEN_FILE.unlink()
    print("Disconnected: the agent uses the local test outbox and calendar again.")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "connect":
        connect()
    elif command == "disconnect":
        disconnect()
    else:
        print(json.dumps(status(), indent=2))
