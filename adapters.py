"""The outside services the reply agent acts through: mailbox, calendar and CRM.

Each has a local version, which works with no accounts (emails go to the test outbox, the calendar only knows
meetings booked here, the CRM is the crm_log table). Email can also go through any provider's SMTP and IMAP
servers with an app password (Zoho by default: set MAIL_ADDRESS and MAIL_PASSWORD in .env), or through Gmail and
Google Calendar once `python adapters.py connect` has stored an OAuth token.

Failures are sorted for the retry table: TransientError may succeed if tried again, PermanentError will not.
"""
import base64
import email.utils
import hashlib
import imaplib
import json
import os
import re
import smtplib
import socket
import ssl
import sys
import urllib.error
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.message import EmailMessage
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

    def send(self, to, subject, body, key, thread_ref=None, invite=None):
        """Nothing leaves the computer: the messages table is the test outbox."""
        return {"message_id": f"local:{key}", "thread_ref": thread_ref or f"local:{key}"}

    def fetch_replies(self, thread_ref, **_):
        return []   # replies are pasted in by hand on the Replies page


class LocalCalendar:
    name = "local"
    connected = False
    sends_invites = False   # the agent emails the invite itself

    def busy(self, start, end):
        with discovery.connect() as db:
            rows = db.execute("SELECT start, end FROM meetings WHERE status='booked' AND end > ? AND start < ?",
                              (start.isoformat(), end.isoformat())).fetchall()
        return [(datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])) for r in rows]

    def create_event(self, start, end, summary, attendee, description, key):
        return f"local:{key}"


class LocalCRM:
    name = "local"

    def sync_leads(self, leads):
        return 0    # no CRM connected: the workspace itself is the lead list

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

    def send(self, to, subject, body, key, thread_ref=None, invite=None):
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

    def fetch_replies(self, thread_ref, **_):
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
    sends_invites = True    # Google emails the attendee itself (sendUpdates="all")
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


# ---------------------------------------------------------------- any provider: SMTP and IMAP

class EmailMailbox:
    """Sends through SMTP and reads replies through IMAP with an app password (Zoho, Outlook, Gmail...)."""
    connected = True

    def __init__(self, address, password, smtp_host, imap_host, smtp=None, imap=None, timeout=20, smtp_port=587):
        self.address, self.password = address.strip().lower(), password
        self.name = provider_of(smtp_host)
        context = ssl.create_default_context()
        self._smtp = smtp or (lambda: smtp_connect(smtp_host, smtp_port, timeout, context))
        self._imap = imap or (lambda: imaplib.IMAP4_SSL(imap_host, 993, ssl_context=context, timeout=timeout))
        self._seen = {}                                # IMAP UID -> parsed message: each is downloaded once

    def send(self, to, subject, body, key, thread_ref=None, invite=None):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.address, to, subject
        msg["Message-ID"], msg["Date"] = message_id_for(key), email.utils.formatdate(localtime=True)
        if thread_ref:                                 # thread under the first email of the conversation
            msg["In-Reply-To"] = msg["References"] = thread_ref
        msg.set_content(body)
        if invite:
            msg.add_attachment(invite, subtype="calendar", filename="invite.ics", params={"method": "REQUEST"})

        def deliver():
            server = self._smtp()
            server.login(self.address, self.password)
            server.send_message(msg)
            server.quit()
        _mail_call(deliver)
        return {"message_id": msg["Message-ID"], "thread_ref": thread_ref or msg["Message-ID"]}

    def fetch_replies(self, thread_ref, message_ids=(), subject=""):
        """Inbox messages answering our emails: by their reply headers, or failing that by subject."""
        ours = {i for i in (*message_ids, thread_ref) if i}
        topic = base_subject(subject)
        replies = []
        for item in _mail_call(self._recent):
            if item["from"] == self.address:
                continue
            if ours & item["refs"] or (topic and item["topic"] == topic):
                replies.append({"id": item["id"], "text": item["text"], "auto": item["auto"]})
        return replies

    def _recent(self):
        """The last two days of the inbox, read-only so nothing is marked as read."""
        inbox = self._imap()
        inbox.login(self.address, self.password)
        inbox.select("INBOX", readonly=True)
        since = (datetime.now() - timedelta(days=2)).strftime("%d-%b-%Y")
        _, data = inbox.uid("search", None, "SINCE", since)
        uids = [int(u) for u in (data[0] or b"").split()]
        for uid in uids:
            if uid not in self._seen:
                _, parts = inbox.uid("fetch", str(uid).encode(), "(BODY.PEEK[])")
                raw = next(part[1] for part in parts if isinstance(part, tuple))
                self._seen[uid] = parse_mail(raw, uid)
        inbox.logout()
        return [self._seen[uid] for uid in uids]


def provider_of(smtp_host):
    """The mailbox's provider, from its SMTP server: zoho, gmail, or email for any other."""
    return next((name for name in ("zoho", "gmail") if name in smtp_host.lower()), "email")


def smtp_connect(host, port, timeout, context):
    """Port 465 is encrypted from the start; any other port (587 by default) upgrades with STARTTLS.
    587 is the default because some networks block 465."""
    if port == 465:
        return smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
    server = smtplib.SMTP(host, port, timeout=timeout)
    server.ehlo()
    server.starttls(context=context)
    server.ehlo()
    return server


def _mail_call(action):
    """Run an SMTP or IMAP step, sorting failures for the retry table."""
    try:
        return action()
    except (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error) as error:
        raise PermanentError("The mail server refused the login. Check MAIL_ADDRESS, use an app password, "
                             "and make sure IMAP access is on in your mail settings.") from error
    except smtplib.SMTPResponseException as error:
        kind = PermanentError if error.smtp_code >= 500 else TransientError
        raise kind(f"SMTP {error.smtp_code}") from error
    except OSError as error:                           # time-outs, dropped connections, TLS hiccups
        raise TransientError(type(error).__name__) from error


def base_subject(subject):
    """'RE: Fwd: Compliance at Acme' and 'Compliance at Acme' are the same conversation."""
    return re.sub(r"^\s*((re|fwd?|aw)\s*:\s*)+", "", subject or "", flags=re.I).strip().lower()


def parse_mail(raw, uid):
    msg = message_from_bytes(raw, policy=policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    text = part.get_content() if part else ""
    if part is not None and part.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    links = f"{msg.get('In-Reply-To', '')} {msg.get('References', '')}"
    return {"id": msg.get("Message-ID") or f"uid:{uid}",
            "from": parseaddr(msg.get("From", ""))[1].lower(),
            "refs": set(re.findall(r"<[^>]+>", links)),
            "topic": base_subject(msg.get("Subject", "")),
            "text": strip_quoted(text),
            "auto": msg.get("Auto-Submitted", "no").lower() != "no"}


def calendar_invite(start, end, summary, organizer, attendee, key, link=""):
    """A standard calendar request (.ics) that Google, Outlook and Apple Calendar can add."""
    def utc(moment):
        return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def escape(text):
        return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Sprinto Outbound Agent//EN", "METHOD:REQUEST",
             "BEGIN:VEVENT", f"UID:{hashlib.sha256(key.encode()).hexdigest()[:24]}@sprinto-agent",
             f"DTSTAMP:{utc(datetime.now(timezone.utc))}", f"DTSTART:{utc(start)}", f"DTEND:{utc(end)}",
             f"SUMMARY:{escape(summary)}", f"ORGANIZER:mailto:{organizer}",
             f"ATTENDEE;RSVP=TRUE:mailto:{attendee}", "STATUS:CONFIRMED"]
    if link:                                    # the video call: where calendars show "Join"
        lines += [f"LOCATION:{link}", f"URL:{link}", f"DESCRIPTION:{escape('Join the video call: ' + link)}"]
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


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

def email_settings():
    """(address, app password, SMTP host, IMAP host) from .env, or None. Zoho's India servers by default."""
    address, password = os.environ.get("MAIL_ADDRESS", "").strip(), os.environ.get("MAIL_PASSWORD", "").strip()
    if not (address and password):
        return None
    return (address, password, os.environ.get("MAIL_SMTP_HOST", "smtp.zoho.in").strip(),
            os.environ.get("MAIL_IMAP_HOST", "imap.zoho.in").strip())


def mail_connected():
    return google_ready() or email_settings() is not None


def mailbox():
    if google_ready():
        return GmailMailbox()
    settings = email_settings()
    if not settings:
        return LocalMailbox()
    port = int(os.environ.get("MAIL_SMTP_PORT", "587").strip() or 587)
    return EmailMailbox(*settings, smtp_port=port)


def hubspot_token():
    return os.environ.get("HUBSPOT_ACCESS_TOKEN", "").strip()


def calendar():
    if google_ready():
        return GoogleCalendar()
    if hubspot_token():
        import hubspot
        return hubspot.HubSpotCalendar(hubspot.HubSpotAPI(hubspot_token()))
    return LocalCalendar()


def crm():
    if hubspot_token():
        import hubspot
        return hubspot.HubSpotCRM(hubspot.HubSpotAPI(hubspot_token()))
    return LocalCRM()


def status():
    connected = google_ready()
    settings = email_settings()
    email_state = {"connected": bool(settings), "address": settings[0].lower() if settings else "",
                   "provider": provider_of(settings[2]) if settings else ""}
    mail = "Gmail" if connected else {"zoho": "Zoho Mail", "gmail": "Gmail", "email": "Email"}.get(email_state["provider"], "")
    return {"gmail": connected, "calendar": connected, "client_file": CLIENT_FILE.exists(),
            "crm": "hubspot" if hubspot_token() else "local",
            "email": email_state, "mail": mail, "mail_address": email_state["address"] if mail and not connected else ""}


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
