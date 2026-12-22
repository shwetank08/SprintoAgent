"""HubSpot as the CRM and the meeting calendar. Needs HUBSPOT_ACCESS_TOKEN (a private app's access token).

CRM: imported leads become a company and a contact (lead status New). Each step of a conversation goes
on the contact's timeline: the sent email and each reply as logged emails, other steps as notes, and
the contact's lead status follows along. Calendar: the agent reads HubSpot meetings to find busy
times, and a booking becomes a HubSpot meeting linked to the contact, company and a new deal at
"Appointment scheduled". HubSpot sends no invite for a logged meeting, so the agent emails one.
"""
import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone

import discovery
from adapters import PermanentError, TransientError, classify_error

BASE = "https://api.hubapi.com"

# HubSpot's default association type ids (CRM associations guide, "Association type ID values").
EMAIL_TO = {"contact": 198, "company": 186, "deal": 210}
NOTE_TO = {"contact": 202, "company": 190, "deal": 214}
MEETING_TO = {"contact": 200, "company": 188, "deal": 212}
DEAL_TO = {"contact": 3, "company": 5}

# What each agent event means for the contact's lead status (HubSpot's default hs_lead_status values).
LEAD_STATUS = {"email sent": "ATTEMPTED_TO_CONTACT", "not interested": "UNQUALIFIED", "wrong person": "UNQUALIFIED",
               "booked": "OPEN_DEAL"}
REPLIES = {"interested", "counter proposed", "accepted", "not interested", "out of office", "wrong person", "unclear"}


def utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    if str(value).isdigit():
        return datetime.fromtimestamp(int(value) / 1000, timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


class HubSpotAPI:
    def __init__(self, token, send=None):
        self.token = token
        self.send = send or self._http

    def _http(self, method, path, body=None):
        request = urllib.request.Request(BASE + path, method=method,
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"Authorization": "Bearer " + self.token,
                                                  "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            with error:
                raw = error.read()
            try:
                return error.code, json.loads(raw) if raw else {}
            except ValueError:
                return error.code, {}

    def call(self, method, path, body=None):
        try:
            status, data = self.send(method, path, body)
        except (TransientError, PermanentError):
            raise
        except Exception as error:
            raise classify_error(error) from error
        if status == 429 or status >= 500:
            raise TransientError(f"HubSpot HTTP {status}")
        if status in (401, 403):
            raise PermanentError(f"HubSpot refused the access token (HTTP {status}). Check HUBSPOT_ACCESS_TOKEN "
                                 "and the private app's scopes.")
        if status >= 400:
            raise PermanentError(f"HubSpot HTTP {status}: {str(data.get('message', ''))[:200]}")
        return data


def split_name(name):
    first, _, last = (name or "").strip().partition(" ")
    return first, last


def associations(ids, types):
    return [{"to": {"id": ids[kind]}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": type_id}]}
            for kind, type_id in types.items() if ids.get(kind)]


class _Records:
    """Finding or creating the HubSpot records one lead or conversation belongs to."""

    def __init__(self, api):
        self.api = api
        self._stage = None

    def company(self, name, domain):
        if domain:
            found = self.api.call("POST", "/crm/v3/objects/companies/search", {
                "filterGroups": [{"filters": [{"propertyName": "domain", "operator": "EQ", "value": domain}]}],
                "limit": 1})
            if found.get("results"):
                return found["results"][0]["id"]
        properties = {"name": name, **({"domain": domain} if domain else {})}
        return self.api.call("POST", "/crm/v3/objects/companies", {"properties": properties})["id"]

    def contact(self, name, role, email, company_id, lead_status=None):
        if not email:
            return None
        first, last = split_name(name)
        properties = {"email": email, "firstname": first, "lastname": last, "jobtitle": role or "",
                      "lifecyclestage": "lead"}
        if lead_status:
            properties["hs_lead_status"] = lead_status
        result = self.api.call("POST", "/crm/v3/objects/contacts/batch/upsert",
                               {"inputs": [{"id": email, "idProperty": "email", "properties": properties}]})
        contact_id = result["results"][0]["id"]
        if company_id:
            self.api.call("PUT", f"/crm/v4/objects/contact/{contact_id}/associations/default/company/{company_id}")
        return contact_id

    def thread(self, thread_id):
        """The conversation's company, contact, messages and deal, from the app's database."""
        with discovery.connect() as db:
            row = db.execute("""SELECT c.name AS company, c.domain, ct.name AS contact, ct.role, ct.email
                                FROM threads t JOIN companies c ON c.id = t.company_id
                                LEFT JOIN contacts ct ON ct.id = t.contact_id WHERE t.id=?""", (thread_id,)).fetchone()
            if not row:
                raise PermanentError(f"No conversation {thread_id} to record in HubSpot.")
            first_out = db.execute("SELECT subject, body FROM messages WHERE thread_id=? AND direction='out' "
                                   "ORDER BY id LIMIT 1", (thread_id,)).fetchone()
            last_in = db.execute("SELECT body FROM messages WHERE thread_id=? AND direction='in' "
                                 "ORDER BY id DESC LIMIT 1", (thread_id,)).fetchone()
            deal = db.execute("SELECT deal_id FROM crm_links WHERE thread_id=?", (thread_id,)).fetchone()
        return {**dict(row), "first_out": dict(first_out) if first_out else None,
                "last_in": last_in["body"] if last_in else "", "deal": deal["deal_id"] if deal else None}

    def ids(self, thread_id, lead_status=None):
        info = self.thread(thread_id)
        company_id = self.company(info["company"], info["domain"])
        contact_id = self.contact(info["contact"], info["role"], info["email"], company_id, lead_status)
        return info, {"company": company_id, "contact": contact_id, "deal": info["deal"]}

    def appointment_stage(self):
        """(pipeline id, stage id) of "Appointment scheduled" in the account's first deal pipeline."""
        if self._stage is None:
            pipelines = self.api.call("GET", "/crm/v3/pipelines/deals").get("results") or []
            pipeline = pipelines[0] if pipelines else {"id": "default", "stages": []}
            stages = sorted(pipeline.get("stages") or [], key=lambda s: s.get("displayOrder", 0))
            stage = next((s["id"] for s in stages if s["id"] == "appointmentscheduled"
                          or "appointment" in s.get("label", "").lower()),
                         stages[0]["id"] if stages else "appointmentscheduled")
            self._stage = (pipeline["id"], stage)
        return self._stage


class HubSpotCRM:
    name = "hubspot"

    def __init__(self, api):
        self.api, self.records = api, _Records(api)

    def sync_leads(self, leads):
        """Create or update a company and contact for each imported lead. Returns how many were sent."""
        for lead in leads:
            company_id = self.records.company(lead["name"], lead.get("domain") or "")
            self.records.contact(lead.get("contact"), lead.get("role"), lead.get("email"), company_id, "NEW")
        return len(leads)

    def record(self, thread_id, event, detail):
        status = next((value for key, value in LEAD_STATUS.items() if event.startswith(key)), None)
        if status is None and event in REPLIES:
            status = "CONNECTED"
        info, ids = self.records.ids(thread_id)
        now = utc(datetime.now(timezone.utc))
        if event == "email sent" and info["first_out"]:
            self.api.call("POST", "/crm/v3/objects/emails", {
                "properties": {"hs_timestamp": now, "hs_email_direction": "EMAIL", "hs_email_status": "SENT",
                               "hs_email_subject": info["first_out"]["subject"], "hs_email_text": info["first_out"]["body"]},
                "associations": associations(ids, EMAIL_TO)})
        elif event in REPLIES and info["last_in"]:
            self.api.call("POST", "/crm/v3/objects/emails", {
                "properties": {"hs_timestamp": now, "hs_email_direction": "INCOMING_EMAIL",
                               "hs_email_subject": f"Re: Compliance at {info['company']}", "hs_email_text": info["last_in"]},
                "associations": associations(ids, EMAIL_TO)})
        else:
            self.api.call("POST", "/crm/v3/objects/notes", {
                "properties": {"hs_timestamp": now, "hs_note_body": f"Sprinto agent: {event}."},
                "associations": associations(ids, NOTE_TO)})
        if status and ids["contact"]:
            self.api.call("PATCH", f"/crm/v3/objects/contacts/{ids['contact']}", {"properties": {"hs_lead_status": status}})
        return True


class HubSpotCalendar:
    name = "hubspot"
    connected = True
    sends_invites = False        # a logged HubSpot meeting sends no invite, so the agent emails one

    def __init__(self, api):
        self.api, self.records = api, _Records(api)

    def busy(self, start, end):
        result = self.api.call("POST", "/crm/v3/objects/meetings/search", {
            "filterGroups": [{"filters": [
                {"propertyName": "hs_meeting_start_time", "operator": "LT", "value": utc(end)},
                {"propertyName": "hs_meeting_end_time", "operator": "GT", "value": utc(start)}]}],
            "properties": ["hs_meeting_start_time", "hs_meeting_end_time", "hs_meeting_outcome"], "limit": 100})
        busy = []
        for meeting in result.get("results") or []:
            props = meeting.get("properties") or {}
            if str(props.get("hs_meeting_outcome") or "").upper() == "CANCELED":
                continue
            if props.get("hs_meeting_start_time") and props.get("hs_meeting_end_time"):
                busy.append((parse_time(props["hs_meeting_start_time"]), parse_time(props["hs_meeting_end_time"])))
        return busy

    def create_event(self, start, end, summary, attendee, description, key):
        match = re.match(r"thread(\d+):", key)
        if not match:
            raise PermanentError("A HubSpot meeting needs the conversation it belongs to.")
        thread_id = int(match.group(1))
        _, ids = self.records.ids(thread_id, "OPEN_DEAL")
        if not ids["deal"]:
            pipeline, stage = self.records.appointment_stage()
            ids["deal"] = self.api.call("POST", "/crm/v3/objects/deals", {
                "properties": {"dealname": summary, "pipeline": pipeline, "dealstage": stage},
                "associations": associations(ids, DEAL_TO)})["id"]
            with discovery.connect() as db:
                db.execute("INSERT INTO crm_links (thread_id, deal_id) VALUES (?,?) ON CONFLICT DO NOTHING",
                           (thread_id, ids["deal"]))
        meeting = self.api.call("POST", "/crm/v3/objects/meetings", {
            "properties": {"hs_timestamp": utc(start), "hs_meeting_start_time": utc(start), "hs_meeting_end_time": utc(end),
                           "hs_meeting_title": summary, "hs_meeting_body": f"{description} Invite sent to {attendee}.",
                           "hs_meeting_outcome": "SCHEDULED"},
            "associations": associations(ids, MEETING_TO)})
        return meeting["id"]
