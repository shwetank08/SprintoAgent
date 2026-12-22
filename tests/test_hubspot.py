"""HubSpot as the CRM (leads, emails, notes, lead status) and as the meeting calendar."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402

import adapters  # noqa: E402
import discovery  # noqa: E402
import hubspot  # noqa: E402
import store  # noqa: E402
from adapters import PermanentError, TransientError  # noqa: E402
from reply_agent import IST, ReplyAgent  # noqa: E402
from test_reply_agent import FakeCalendar, FakeMailbox  # noqa: E402

LEAD = {"name": "Acme", "domain": "acme.com", "stage": "B", "segment": "SaaS", "size": 80, "status": "qualified",
        "points": [25, 20, 10, 15, 5, 5], "score": 80, "evidence": "Acme sells to banks.",
        "contact": "Jane Doe", "role": "CTO", "email": "jane@acme.com"}


class FakeHubSpot:
    """A stand-in HubSpot API: keeps created objects and records every call as (method, path, body)."""

    def __init__(self, companies=(), meetings=(), status=None):
        self.calls, self.objects, self.next_id = [], {}, 100
        self.companies = list(companies)           # [{"id", "domain"}]
        self.meetings = list(meetings)             # search results
        self.status = status                       # make every call fail with this HTTP status

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.status:
            return self.status, {"message": "refused"}
        if path == "/crm/v3/objects/companies/search":
            domain = body["filterGroups"][0]["filters"][0]["value"]
            return 200, {"results": [{"id": c["id"]} for c in self.companies if c["domain"] == domain]}
        if path == "/crm/v3/objects/meetings/search":
            return 200, {"results": self.meetings}
        if path == "/crm/v3/pipelines/deals":
            return 200, {"results": [{"id": "default", "stages": [
                {"id": "qualifiedtobuy", "label": "Qualified To Buy", "displayOrder": 1},
                {"id": "appointmentscheduled", "label": "Appointment Scheduled", "displayOrder": 0}]}]}
        if path == "/crm/v3/objects/contacts/batch/upsert":
            return 200, {"results": [{"id": "c-" + body["inputs"][0]["id"]}]}
        if method == "POST" and path.startswith("/crm/v3/objects/"):
            kind = path.split("/")[4]
            self.next_id += 1
            self.objects.setdefault(kind, []).append(body)
            if kind == "companies":
                self.companies.append({"id": str(self.next_id), "domain": body["properties"]["domain"]})
            return 201, {"id": str(self.next_id)}
        return 200, {}

    def made(self, kind):
        return self.objects.get(kind, [])

    def paths(self, method):
        return [path for m, path, _ in self.calls if m == method]


def associated(obj):
    return {(a["to"]["id"], a["types"][0]["associationTypeId"]) for a in obj.get("associations", [])}


class HubSpotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(discovery, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        support.isolate_database(self)
        discovery.init_db()
        store.init()
        store.import_leads([LEAD])
        company = store.get_workspace()["companies"][0]
        _, self.draft_id = store.decide(company["id"], "approved", company["draft"], "")
        self.api = FakeHubSpot()
        self.crm = hubspot.HubSpotCRM(hubspot.HubSpotAPI("token", send=self.api))
        self.calendar = hubspot.HubSpotCalendar(hubspot.HubSpotAPI("token", send=self.api))

    def tearDown(self):
        self.path.stop()
        self.temp.cleanup()

    def start_thread(self):
        agent = ReplyAgent(mailbox=FakeMailbox(), calendar=FakeCalendar(), crm=self.crm)
        return agent.send_outreach(self.draft_id)

    # ---------------------------------------------------------------- leads

    def test_an_imported_lead_becomes_a_hubspot_company_and_contact(self):
        self.crm.sync_leads([LEAD])
        company = self.api.made("companies")[0]["properties"]
        self.assertEqual((company["name"], company["domain"]), ("Acme", "acme.com"))
        upsert = next(body for _, path, body in self.api.calls if path.endswith("/contacts/batch/upsert"))
        contact = upsert["inputs"][0]
        self.assertEqual((contact["id"], contact["idProperty"]), ("jane@acme.com", "email"))
        self.assertEqual(contact["properties"]["hs_lead_status"], "NEW")
        self.assertEqual((contact["properties"]["firstname"], contact["properties"]["jobtitle"]), ("Jane", "CTO"))
        self.assertIn("/crm/v4/objects/contact/c-jane@acme.com/associations/default/company/101", self.api.paths("PUT"))

    def test_an_existing_company_is_reused_not_duplicated(self):
        self.api.companies.append({"id": "77", "domain": "acme.com"})
        self.crm.sync_leads([LEAD])
        self.assertEqual(self.api.made("companies"), [])
        self.assertIn("/crm/v4/objects/contact/c-jane@acme.com/associations/default/company/77", self.api.paths("PUT"))

    # ---------------------------------------------------------------- the conversation

    def test_the_sent_email_is_logged_on_the_contact_timeline(self):
        self.start_thread()
        email = self.api.made("emails")[0]
        self.assertEqual(email["properties"]["hs_email_direction"], "EMAIL")
        self.assertEqual(email["properties"]["hs_email_subject"], "Compliance at Acme")
        self.assertIn(("c-jane@acme.com", 198), associated(email))
        self.assertIn(("101", 186), associated(email))
        self.assertIn(("/crm/v3/objects/contacts/c-jane@acme.com",
                       {"properties": {"hs_lead_status": "ATTEMPTED_TO_CONTACT"}}),
                      [(p, b) for m, p, b in self.api.calls if m == "PATCH"])

    def test_a_reply_is_logged_as_an_incoming_email_and_sets_the_lead_status(self):
        tid = self.start_thread()
        with discovery.connect() as db:
            db.execute("INSERT INTO messages (thread_id, direction, body, created) VALUES (?,?,?,?)",
                       (tid, "in", "Not for us, thanks.", store.now()))
        self.crm.record(tid, "not interested", "Acme")
        reply = self.api.made("emails")[-1]["properties"]
        self.assertEqual((reply["hs_email_direction"], reply["hs_email_text"]), ("INCOMING_EMAIL", "Not for us, thanks."))
        self.assertEqual([b for m, p, b in self.api.calls if m == "PATCH"][-1],
                         {"properties": {"hs_lead_status": "UNQUALIFIED"}})

    def test_other_agent_steps_become_notes(self):
        tid = self.start_thread()
        self.crm.record(tid, "proposed 3 times (round 1)", "Acme")
        note = self.api.made("notes")[-1]
        self.assertIn("proposed 3 times", note["properties"]["hs_note_body"])
        self.assertIn(("c-jane@acme.com", 202), associated(note))

    # ---------------------------------------------------------------- meetings

    def test_busy_times_come_from_hubspot_meetings_except_cancelled_ones(self):
        self.api.meetings = [
            {"id": "1", "properties": {"hs_meeting_start_time": "2026-12-23T05:00:00Z",
                                       "hs_meeting_end_time": "2026-12-23T05:30:00Z", "hs_meeting_outcome": "SCHEDULED"}},
            {"id": "2", "properties": {"hs_meeting_start_time": "2026-12-23T07:00:00Z",
                                       "hs_meeting_end_time": "2026-12-23T07:30:00Z", "hs_meeting_outcome": "CANCELED"}}]
        start = datetime(2026, 12, 23, 9, 0, tzinfo=IST)
        busy = self.calendar.busy(start, start + timedelta(hours=8))
        self.assertEqual(busy, [(datetime(2026, 12, 23, 5, 0, tzinfo=timezone.utc),
                                 datetime(2026, 12, 23, 5, 30, tzinfo=timezone.utc))])
        search = next(b for _, p, b in self.api.calls if p == "/crm/v3/objects/meetings/search")
        filters = {f["propertyName"]: f for f in search["filterGroups"][0]["filters"]}
        self.assertEqual(filters["hs_meeting_start_time"]["operator"], "LT")
        self.assertEqual(filters["hs_meeting_end_time"]["operator"], "GT")

    def test_booking_records_the_meeting_and_opens_a_deal_at_appointment_scheduled(self):
        tid = self.start_thread()
        start = datetime(2026, 12, 23, 11, 0, tzinfo=IST)
        meeting_id = self.calendar.create_event(start, start + timedelta(minutes=30), "Sprinto × Acme",
                                                "info@dayoneconsulting.in", "Intro call", f"thread{tid}:book:x")
        deal = self.api.made("deals")[0]
        self.assertEqual((deal["properties"]["dealname"], deal["properties"]["dealstage"]),
                         ("Sprinto × Acme", "appointmentscheduled"))
        meeting = self.api.made("meetings")[0]
        self.assertEqual(meeting_id, str(self.api.next_id))
        self.assertEqual(meeting["properties"]["hs_meeting_outcome"], "SCHEDULED")
        self.assertEqual(meeting["properties"]["hs_meeting_start_time"], "2026-12-23T05:30:00Z")
        self.assertEqual(meeting["properties"]["hs_timestamp"], "2026-12-23T05:30:00Z")
        self.assertTrue({("c-jane@acme.com", 200), ("101", 188)} <= associated(meeting))
        self.assertIn(212, {t for _, t in associated(meeting)})
        # The same thread's later notes go on the deal too, without opening a second deal.
        self.crm.record(tid, "booked Wed 23 Dec, 11:00 IST", "Acme")
        self.assertEqual(len(self.api.made("deals")), 1)
        self.assertIn(214, {t for _, t in associated(self.api.made("notes")[-1])})

    # ---------------------------------------------------------------- errors and wiring

    def test_errors_are_sorted_for_the_retry_table(self):
        for status, kind in ((429, TransientError), (503, TransientError), (401, PermanentError), (400, PermanentError)):
            api = hubspot.HubSpotAPI("token", send=FakeHubSpot(status=status))
            with self.assertRaises(kind):
                api.call("GET", "/crm/v3/pipelines/deals")

    def test_hubspot_is_used_when_its_token_is_set(self):
        with patch.dict(os.environ, {"HUBSPOT_ACCESS_TOKEN": "pat-na1-x"}), \
             patch.object(adapters, "google_ready", return_value=False):
            self.assertEqual((adapters.crm().name, adapters.calendar().name), ("hubspot", "hubspot"))
            self.assertEqual(adapters.status()["crm"], "hubspot")
        with patch.dict(os.environ, {"HUBSPOT_ACCESS_TOKEN": ""}), patch.object(adapters, "google_ready", return_value=False):
            self.assertEqual((adapters.crm().name, adapters.calendar().name), ("local", "local"))

    def test_the_local_crm_accepts_leads_and_does_nothing(self):
        self.assertEqual(adapters.LocalCRM().sync_leads([LEAD]), 0)


if __name__ == "__main__":
    unittest.main()
