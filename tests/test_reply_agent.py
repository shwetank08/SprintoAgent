import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import support  # noqa: E402
from unittest.mock import patch

import adapters
import discovery
import reply_agent
import store
from adapters import PermanentError, TransientError
from reply_agent import IST, ReplyAgent

MONDAY = datetime(2026, 12, 21, 9, 0, tzinfo=IST)


class FakeMailbox:
    name, connected = "local", False

    def __init__(self):
        self.sent, self.fail = [], []

    def send(self, to, subject, body, key, thread_ref=None, invite=None):
        if self.fail:
            raise self.fail.pop(0)
        self.sent.append({"to": to, "subject": subject, "body": body, "key": key, "invite": invite})
        return {"message_id": key, "thread_ref": thread_ref or f"t-{key}"}


class FakeCalendar:
    name, connected = "local", False

    def __init__(self):
        self.events, self.fail, self.calls = [], [], 0

    def busy(self, start, end):
        self.calls += 1
        if self.fail:
            raise self.fail.pop(0)
        return [(s, e) for s, e in self.events if s < end and e > start]

    def create_event(self, start, end, summary, attendee, description, key):
        self.events.append((start, end))
        return f"evt-{len(self.events)}"


class FakeCRM:
    def __init__(self):
        self.records, self.fail = [], []

    def record(self, thread_id, event, detail):
        if self.fail:
            raise self.fail.pop(0)
        self.records.append(event)
        return True


class Replies:
    """Stands in for Gemini: returns the queued classifications in order."""

    def __init__(self, *results):
        self.results = list(results)

    def __call__(self, reply, proposed, company):
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return {"option": 0, "requested_time": "", **result}


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(discovery, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        support.isolate_database(self)
        discovery.init_db()
        store.init()
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "segment": "SaaS", "size": 80, "status": "qualified",
                "points": [25, 20, 10, 15, 5, 5], "score": 80, "evidence": "Acme sells to banks.",
                "contact": "Jane Doe", "role": "CTO", "email": "jane@acme.com"}
        store.import_leads([lead])
        company = store.get_workspace()["companies"][0]
        _, self.draft_id = store.decide(company["id"], "approved", company["draft"], "")
        self.mail, self.cal, self.crm = FakeMailbox(), FakeCalendar(), FakeCRM()

    def tearDown(self):
        self.path.stop()
        self.temp.cleanup()

    def agent(self, *replies):
        return ReplyAgent(mailbox=self.mail, calendar=self.cal, crm=self.crm, classify=Replies(*replies),
                          sleep=lambda s: None, clock=lambda: MONDAY)

    def start(self, agent):
        tid = agent.send_outreach(self.draft_id)
        self.assertIsNotNone(tid)
        return tid

    def rows(self, sql, *args):
        with discovery.connect() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def test_outreach_is_sent_once_per_draft(self):
        agent = self.agent()
        tid = self.start(agent)
        self.assertIsNone(agent.send_outreach(self.draft_id))
        self.assertEqual(len(self.mail.sent), 1)
        self.assertEqual(self.mail.sent[0]["to"], "info@dayoneconsulting.in")   # never the real contact
        thread = self.rows("SELECT status, crm_logged FROM threads WHERE id=?", tid)[0]
        self.assertEqual((thread["status"], thread["crm_logged"]), ("waiting", 1))   # nothing owed to the CRM yet

    def test_every_email_and_invite_goes_to_the_fixed_demo_recipient(self):
        booked = []
        self.cal.create_event = lambda start, end, summary, attendee, description, key: booked.append(attendee) or "evt"
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "The first one")
        self.assertEqual({m["to"] for m in self.mail.sent}, {reply_agent.RECIPIENT})
        self.assertEqual(booked, [reply_agent.RECIPIENT])
        self.assertTrue(self.mail.sent[0]["body"].startswith("Hi Jane,"))   # the contact still shapes the greeting

    def test_a_company_without_a_contact_email_can_still_be_sent(self):
        with discovery.connect() as db:
            db.execute("UPDATE contacts SET email=''")
        agent = self.agent()
        self.start(agent)
        self.assertEqual(self.mail.sent[0]["to"], reply_agent.RECIPIENT)

    def test_interested_reply_checks_calendar_then_proposes_three_valid_times(self):
        agent = self.agent({"intent": "interested"})
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Sounds good, happy to chat.")
        self.assertEqual(state["reply_status"], "interested")
        self.assertEqual(state["reply_round"], 1)
        self.assertEqual(state["meeting_status"], "proposed")
        self.assertFalse(state["calendar_checked"])           # used up: the next proposal must check again
        times = [datetime.fromisoformat(t) for t in state["times_proposed"]]
        self.assertEqual(len(times), 3)
        self.assertEqual(len({t.date() for t in times}), 3)   # one per day
        for t in times:
            self.assertLess(t.weekday(), 5)
            self.assertGreaterEqual(t.hour, 10)
            self.assertLessEqual(t + timedelta(minutes=30), t.replace(hour=18, minute=0))
        self.assertIn("1. ", self.mail.sent[-1]["body"])
        self.assertEqual(self.crm.records, ["email sent", "proposed 3 times (round 1)"])
        self.assertEqual(len(self.rows("SELECT * FROM proposals WHERE thread_id=?", tid)), 3)

    def test_counter_proposal_loops_back_for_new_times(self):
        agent = self.agent({"intent": "interested"}, {"intent": "counter_proposed"})
        tid = self.start(agent)
        first = agent.receive_reply(tid, "Yes")["times_proposed"]
        second = agent.receive_reply(tid, "None of those work, sorry")
        self.assertEqual(second["reply_round"], 2)
        self.assertFalse(set(first) & set(second["times_proposed"]))     # new times only
        self.assertEqual(self.cal.calls, 2)                               # calendar re-checked
        statuses = [r["status"] for r in self.rows("SELECT status FROM proposals WHERE thread_id=? ORDER BY id", tid)]
        self.assertEqual(statuses, ["superseded"] * 3 + ["offered"] * 3)

    def test_acceptance_books_the_offered_time(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 2})
        tid = self.start(agent)
        offered = agent.receive_reply(tid, "Sure")["times_proposed"]
        state = agent.receive_reply(tid, "Option 2 works")
        self.assertEqual(state["meeting_status"], "booked")
        meeting = self.rows("SELECT * FROM meetings WHERE thread_id=?", tid)
        self.assertEqual([m["start"] for m in meeting], [offered[1]])
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "booked")
        self.assertTrue(self.crm.records[-1].startswith("booked"))

    def test_a_mock_run_can_send_everything_to_another_address(self):
        with patch.dict(os.environ, {"MOCK_RECIPIENT": "tester@example.com"}):
            agent = self.agent({"intent": "interested"})
            tid = self.start(agent)
            agent.receive_reply(tid, "Sure")
            self.assertEqual(reply_agent.recipient(), "tester@example.com")
        self.assertEqual({m["to"] for m in self.mail.sent}, {"tester@example.com"})
        self.assertEqual(reply_agent.recipient(), "info@dayoneconsulting.in")   # unset: the Demo Day inbox

    def test_every_email_names_the_company_in_its_body(self):
        # Demo Day: all mail goes to one inbox, so the bot tells prospects apart by the name in the body.
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "Option 1 works")
        self.assertEqual(len(self.mail.sent), 3)                          # outreach, times, confirmation
        for message in self.mail.sent:
            self.assertIn("Acme", message["body"], message["subject"])

    def test_a_workspace_company_names_the_research_it_came_from(self):
        with discovery.connect() as db:
            db.execute("INSERT INTO runs(started,mode,trigger,status) VALUES('2026-12-23','list','manual','completed')")
            run = db.execute("SELECT MAX(id) FROM runs").fetchone()[0]
            db.execute("INSERT INTO leads(run_id,domain,payload) VALUES(?,?,?)", (run, "beta.com", "{}"))
            lead_id = db.execute("SELECT MAX(id) FROM leads").fetchone()[0]
        store.import_leads([{"id": lead_id, "name": "Beta", "domain": "beta.com", "stage": "A", "status": "qualified",
                             "points": [0] * 6, "score": 70, "evidence": "Beta sells to banks.", "contact": "Bo"}])
        beta = [c for c in store.get_workspace()["companies"] if c["name"] == "Beta"][0]
        self.assertEqual(beta["leadId"], lead_id)

    def test_internal_review_notes_never_reach_the_prospect(self):
        notes = ["Funding stage not confirmed; check before outreach. ", "45 employees: close to the 50–200 band, so accepted. ",
                 "Not a SaaS company. ", "Outside Series A–C (seed). ",
                 "Website could not be read (timed out) and no public sources were found. Check it yourself before deciding. "]
        for note in notes:
            body, _ = store.draft_for({"name": "FintechOS", "contact": "Teo Blidarus",
                                       "evidence": note + "FintechOS builds a product platform for banks."})
            self.assertNotIn(note.strip(), body)
            self.assertIn("FintechOS builds a product platform for banks", body)
        body, _ = store.draft_for({"name": "FintechOS", "contact": "Teo", "evidence": "Funding stage not confirmed; check before outreach. "
                                   "45 employees: close to the 50–200 band, so accepted. FintechOS serves banks."})
        self.assertNotIn("check before outreach", body)
        self.assertNotIn("employees", body)

    def test_a_certified_company_gets_the_keep_compliant_email(self):
        body, _ = store.draft_for({"name": "FintechOS", "contact": "Teo Blidarus", "pitch": "keep_compliant",
                                   "certified_quote": "FintechOS is SOC 2 Type II certified",
                                   "evidence": "Already certified (keep-compliant pitch). FintechOS serves banks."})
        self.assertIn("FintechOS already holds SOC 2", body)
        self.assertIn("audit-ready", body)
        self.assertNotIn("keep-compliant pitch", body)
        self.assertNotIn("time-consuming process", body)        # the get-certified line is not used

    def test_the_keep_compliant_email_suggests_only_frameworks_they_lack(self):
        body, _ = store.draft_for({"name": "Acme", "contact": "Jane", "pitch": "keep_compliant",
                                   "certified_quote": "Acme holds ISO 27001", "evidence": "Acme serves banks."})
        self.assertIn("(SOC 2, GDPR or HIPAA)", body)

    def test_the_keep_compliant_email_never_invents_which_certificate(self):
        body, _ = store.draft_for({"name": "Acme", "contact": "Jane", "pitch": "keep_compliant",
                                   "certified_quote": "Certified and audited every year", "evidence": "Acme serves banks."})
        self.assertIn("Acme already holds a security certification", body)

    def test_the_first_email_names_the_company_even_when_the_evidence_does_not(self):
        body, _ = store.draft_for({"name": "Kestrel Logistics", "contact": "Priya Nair",
                                   "evidence": "Sells reconciliation software to US banks."})
        self.assertIn("Kestrel Logistics", body)

    def test_a_booking_is_confirmed_by_email_with_a_calendar_invite(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 2})
        tid = self.start(agent)
        offered = agent.receive_reply(tid, "Sure")["times_proposed"]
        agent.receive_reply(tid, "Option 2 works")
        confirm = self.mail.sent[-1]
        self.assertEqual(confirm["to"], reply_agent.RECIPIENT)
        self.assertEqual(confirm["subject"], "Re: Compliance at Acme")
        self.assertIn(reply_agent.label(offered[1]), confirm["body"])
        self.assertTrue(confirm["body"].startswith("Hi Jane,"))
        self.assertIsNotNone(confirm["invite"], "the booking confirmation carries no calendar invite")
        self.assertIn("BEGIN:VCALENDAR", confirm["invite"])
        self.assertEqual(sum(1 for m in self.mail.sent if m["invite"]), 1)

    def test_every_booking_gets_its_own_video_link(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "The first one")
        link = self.rows("SELECT meeting_link FROM meetings")[0]["meeting_link"]
        self.assertRegex(link, r"^https://meet\.jit\.si/Sprinto-Acme-[0-9a-f]{8}$")
        confirm = self.mail.sent[-1]
        self.assertIn("Join the video call: " + link, confirm["body"])
        self.assertIn(f"LOCATION:{link}", confirm["invite"])
        self.assertEqual(reply_agent.live_summary()["meetings"][0]["link"], link)
        self.assertEqual(reply_agent.meeting_link("thread1:book:x", "Acme"), reply_agent.meeting_link("thread1:book:x", "Acme"))
        self.assertNotEqual(reply_agent.meeting_link("thread1:book:x", "Acme"), reply_agent.meeting_link("thread2:book:x", "Acme"))
        self.assertTrue(reply_agent.meeting_link("k", "Ünïcode & Co!").startswith("https://meet.jit.si/Sprinto-UnicodeCo-"))

    def test_a_calendar_that_sends_its_own_invites_gets_no_extra_email(self):
        self.cal.sends_invites = True
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "The first one")
        self.assertEqual([m["invite"] for m in self.mail.sent], [None, None])   # outreach and proposal only

    def test_poll_finds_replies_on_this_mailbox_by_our_message_ids(self):
        calls = []

        class Inbox(FakeMailbox):
            name, connected = "zoho", True

            def fetch_replies(self, thread_ref, message_ids=(), subject=""):
                calls.append((thread_ref, list(message_ids), subject))
                return [{"id": "<r1@bot>", "text": "Sounds good, send times", "auto": False}]

        self.mail = Inbox()
        agent = self.agent({"intent": "interested"})
        tid = self.start(agent)
        self.assertEqual(agent.poll(), 1)
        thread_ref, ids, subject = calls[0]
        self.assertIn(f"draft{self.draft_id}:outreach", ids)          # the fake's message id is its send key
        self.assertEqual(subject, "Compliance at Acme")
        self.assertEqual(self.rows("SELECT reply_status FROM threads WHERE id=?", tid)[0]["reply_status"], "interested")
        self.assertEqual(agent.poll(), 0)                               # the same reply is never handled twice

    def test_the_reading_keeps_the_reason_and_the_exact_words(self):
        agent = self.agent({"intent": "interested", "reason": "Wants a call, no time picked.", "quote": "let's talk"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sounds great, let's talk.")
        reply = self.rows("SELECT intent, reason, quote FROM messages WHERE thread_id=? AND direction='in'", tid)[0]
        self.assertEqual(reply, {"intent": "interested", "reason": "Wants a call, no time picked.", "quote": "let's talk"})

    def test_a_quote_that_is_not_in_the_reply_is_dropped(self):
        agent = self.agent({"intent": "not_interested", "reason": "Declines.", "quote": "we already use Vanta"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Not a fit, please remove us.")
        self.assertEqual(self.rows("SELECT quote FROM messages WHERE direction='in'")[0]["quote"], "")

    def test_live_counts_emails_replies_meetings_and_reply_time(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "The first one")
        live = reply_agent.live_summary()
        self.assertEqual(live["counters"]["emails_sent"], 3)        # outreach, proposal, confirmation
        self.assertEqual(live["counters"]["replies"], 2)
        self.assertEqual(live["counters"]["meetings"], 1)
        self.assertIsInstance(live["counters"]["reply_seconds"], (int, float))
        meeting = live["meetings"][0]
        self.assertEqual((meeting["company"], meeting["contact"], meeting["invite"]), ("Acme", "Jane Doe", "sent"))

    def test_live_log_is_newest_first_even_within_one_second(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Sure")
        agent.receive_reply(tid, "The first one")
        texts = [entry["text"] for entry in reply_agent.live_summary()["log"]]
        self.assertEqual([t.split(" ")[0] + " " + t.split(" ")[1] for t in texts],
                         ["Sent calendar", "Booked Acme", "Read Acme", "Replied to", "Read Acme", "Sent first"])
        self.assertTrue(texts[2].endswith("Accepted a time") and texts[4].endswith("Interested"))

    def test_live_log_says_when_the_agent_chose_not_to_reply(self):
        agent = self.agent({"intent": "not_interested"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Not a fit, please remove us.")
        texts = [entry["text"] for entry in reply_agent.live_summary()["log"]]
        self.assertEqual(texts[0], "Deliberately did not reply to Acme (Not interested)")
        self.assertIn("Read Acme reply: Not interested", texts)
        self.assertIn("Sent first email to Acme", texts)
        self.assertEqual(reply_agent.live_summary()["counters"]["reply_seconds"], None)   # no answer sent yet

    def test_slot_taken_before_booking_loops_back_to_check_calendar(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        offered = agent.receive_reply(tid, "Sure")["times_proposed"]
        taken = datetime.fromisoformat(offered[0])
        self.cal.events.append((taken, taken + timedelta(minutes=30)))   # someone else booked it meanwhile
        state = agent.receive_reply(tid, "The first one")
        self.assertEqual(state["meeting_status"], "proposed")
        self.assertEqual(state["reply_round"], 2)
        self.assertNotIn(offered[0], state["times_proposed"])
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM meetings")[0]["n"], 0)

    def test_acceptance_of_a_time_never_offered_is_not_booked_blind(self):
        agent = self.agent({"intent": "accepted", "option": 0,
                            "requested_time": "2026-12-23T15:00:00+05:30"})
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Let's do Wednesday 3pm")
        self.assertEqual(state["meeting_status"], "proposed")
        self.assertEqual(state["times_proposed"][0], "2026-12-23T15:00:00+05:30")   # their time offered first
        self.assertEqual(self.rows("SELECT COUNT(*) AS n FROM meetings")[0]["n"], 0)

    def test_calendar_timeouts_are_retried_then_escalated_without_proposing(self):
        agent = self.agent({"intent": "interested"})
        self.cal.fail = [TimeoutError(), TimeoutError(), TimeoutError()]
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Interested")
        self.assertIn("calendar could not be read", state["escalation"])
        attempts = self.rows("SELECT outcome FROM tool_attempts WHERE thread_id=? AND tool='check_calendar'", tid)
        self.assertEqual([a["outcome"] for a in attempts], ["transient"] * 3)
        self.assertEqual(len(self.mail.sent), 1)                      # only the outreach: no times proposed
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "escalated")

    def test_calendar_recovers_on_retry(self):
        agent = self.agent({"intent": "interested"})
        self.cal.fail = [TransientError("HTTP 503")]
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Interested")
        self.assertEqual(state["reply_round"], 1)
        outcomes = [a["outcome"] for a in self.rows("SELECT outcome FROM tool_attempts WHERE tool='check_calendar'")]
        self.assertEqual(outcomes, ["transient", "ok"])

    def test_permanent_calendar_error_is_not_retried(self):
        agent = self.agent({"intent": "interested"})
        self.cal.fail = [PermanentError("HTTP 401: access was refused")]
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Interested")
        self.assertTrue(state["escalation"])
        self.assertEqual(len(self.rows("SELECT * FROM tool_attempts WHERE tool='check_calendar'")), 1)

    def test_crm_failure_does_not_escalate_and_is_retried_next_run(self):
        agent = self.agent({"intent": "interested"}, {"intent": "counter_proposed"})
        tid = self.start(agent)
        self.crm.fail = [TimeoutError()] * 3
        state = agent.receive_reply(tid, "Interested")
        self.assertFalse(state["crm_logged"])
        self.assertEqual(state["escalation"], "")
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "waiting")
        state = agent.receive_reply(tid, "Other times please")
        self.assertTrue(state["crm_logged"])
        self.assertEqual([r["status"] for r in self.rows("SELECT status FROM crm_log ORDER BY id")], ["logged", "logged", "logged"])   # email sent, then both replies

    def test_crm_failure_after_a_booking_alerts_a_person_at_once(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Interested")
        self.crm.fail = [PermanentError("CRM refused the write")] * 3
        state = agent.receive_reply(tid, "Option 1 works")
        self.assertEqual(len(self.rows("SELECT * FROM meetings WHERE thread_id=?", tid)), 1)   # the meeting stays booked
        self.assertIn("CRM", state["escalation"])
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "escalated")

    def test_proposals_are_never_sent_twice_for_the_same_round(self):
        agent = self.agent({"intent": "interested"})
        tid = self.start(agent)
        with discovery.connect() as db:
            db.execute("INSERT INTO messages (thread_id, direction, body, sent_key, created) VALUES (?,?,?,?,?)",
                       (tid, "out", "already sent", f"thread{tid}:propose:1", store.now()))
        agent.receive_reply(tid, "Yes")
        self.assertEqual(len(self.mail.sent), 1)   # the outreach only; round 1 was already in the outbox

    def test_decline_closes_and_unclear_escalates(self):
        agent = self.agent({"intent": "not_interested"})
        tid = self.start(agent)
        agent.receive_reply(tid, "No thanks")
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "closed")
        self.assertEqual(self.crm.records, ["email sent", "not interested"])

    def test_a_not_now_reply_read_as_a_decline_goes_to_a_person(self):
        agent = self.agent({"intent": "not_interested", "reason": "Deferring to next quarter."})
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Maybe next quarter, let's see how things go.")
        self.assertEqual(state["reply_status"], "unclear")
        self.assertIn("later", state["escalation"])
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "escalated")

    def test_a_hinglish_not_now_read_as_a_decline_goes_to_a_person(self):
        agent = self.agent({"intent": "not_interested", "reason": "Declines for now."})
        tid = self.start(agent)
        state = agent.receive_reply(tid, "Abhi nahi, baad mein baat karte hain.")
        self.assertEqual(state["reply_status"], "unclear")
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "escalated")
        for reply in ("Abhi budget tight hai, agle quarter dekhte hain.", "Is saal mushkil hai, next year dekh sakte hain",
                      "Thoda ruk jao, phir se baat karenge"):
            self.assertTrue(reply_agent.NOT_NOW.search(reply), reply)
        self.assertFalse(reply_agent.NOT_NOW.search("Nahi chahiye, please email mat karo."))

    def test_a_clear_hinglish_no_still_closes(self):
        agent = self.agent({"intent": "not_interested"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Nahi chahiye, please email mat karo.")
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "closed")

    def test_gemini_drafts_a_follow_up_but_sends_nothing(self):
        agent = self.agent({"intent": "unclear", "reason": "Not now."})
        tid = self.start(agent)
        agent.receive_reply(tid, "Maybe next quarter, let's see how things go.")
        sent_before = len(self.mail.sent)
        seen = {}

        def gemini(prompt, schema):
            seen["prompt"] = prompt
            return {"body": "Hi Jane,\n\nUnderstood. Shall I check back in early April?\n\nBest,\nSprinto Growth"}
        with patch.object(discovery, "gemini", gemini):
            draft = agent.draft_followup(tid)
        self.assertIn("early April", draft)
        self.assertEqual(len(self.mail.sent), sent_before)             # a draft only: a person sends it
        self.assertIn("Maybe next quarter", seen["prompt"])             # it reads the conversation
        self.assertIn("discount", seen["prompt"])                       # and is told what never to promise

    def test_a_person_sends_the_follow_up_and_the_agent_takes_over_again(self):
        agent = self.agent({"intent": "unclear"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Maybe next quarter.")
        agent.send_followup(tid, "Hi Jane, shall I check back in April? Best, Sprinto Growth")
        last = self.mail.sent[-1]
        self.assertEqual(last["to"], reply_agent.recipient())
        self.assertTrue(last["subject"].startswith("Re: "))
        self.assertIn("check back in April", last["body"])
        thread = self.rows("SELECT status, escalation FROM threads WHERE id=?", tid)[0]
        self.assertEqual((thread["status"], thread["escalation"]), ("waiting", ""))
        out = self.rows("SELECT body FROM messages WHERE thread_id=? AND direction='out' ORDER BY id", tid)
        self.assertIn("check back in April", out[-1]["body"])
        with self.assertRaises(ValueError):
            agent.send_followup(tid, "   ")

    def test_a_clear_decline_still_closes(self):
        agent = self.agent({"intent": "not_interested"})
        tid = self.start(agent)
        agent.receive_reply(tid, "Not a fit, please remove us.")
        self.assertEqual(self.rows("SELECT status FROM threads WHERE id=?", tid)[0]["status"], "closed")

    def test_the_classifier_is_told_that_not_now_is_unclear(self):
        seen = {}

        def gemini(prompt, schema):
            seen["prompt"] = prompt
            return {"intent": "unclear"}
        with patch.object(discovery, "gemini", gemini):
            reply_agent.gemini_classify("Maybe later", [], "Acme")
        self.assertIn("not now", seen["prompt"])

    def test_the_classifier_is_told_replies_may_be_in_hinglish(self):
        seen = {}

        def gemini(prompt, schema):
            seen["prompt"] = prompt
            return {"intent": "unclear"}
        with patch.object(discovery, "gemini", gemini):
            reply_agent.gemini_classify("Haan, kal 4 baje theek hai", [], "Acme")
        self.assertIn("Hinglish", seen["prompt"])
        self.assertIn("kal", seen["prompt"])            # tomorrow, so requested times are worked out right

    def test_unclear_reply_and_model_failure_escalate(self):
        agent = self.agent({"intent": "unclear"})
        tid = self.start(agent)
        self.assertIn("unclear", agent.receive_reply(tid, "Hmm?")["escalation"])
        agent.resume(tid)
        agent.classify = Replies(TransientError("HTTP 503"), TransientError("HTTP 503"), TransientError("HTTP 503"))
        state = agent.receive_reply(tid, "Ok then")
        self.assertIn("could not be read", state["escalation"])

    def test_hands_over_after_three_rounds(self):
        agent = self.agent({"intent": "interested"}, *[{"intent": "counter_proposed"}] * 3)
        tid = self.start(agent)
        for _ in range(3):
            agent.receive_reply(tid, "No")
        self.assertEqual(self.rows("SELECT reply_round FROM threads WHERE id=?", tid)[0]["reply_round"], 3)
        state = agent.receive_reply(tid, "Still no")
        self.assertIn("3 rounds", state["escalation"])

    def test_state_survives_a_restart(self):
        tid = self.start(self.agent())
        self.agent({"intent": "interested"}).receive_reply(tid, "Yes")
        state = self.agent({"intent": "accepted", "option": 3}).receive_reply(tid, "Third one")   # a new agent object
        self.assertEqual(state["meeting_status"], "booked")

    def test_reply_after_booking_goes_to_a_person(self):
        agent = self.agent({"intent": "interested"}, {"intent": "accepted", "option": 1})
        tid = self.start(agent)
        agent.receive_reply(tid, "Yes")
        agent.receive_reply(tid, "1")
        agent.receive_reply(tid, "Actually can we move it?")
        thread = reply_agent.list_threads()[0]
        self.assertEqual(thread["status"], "escalated")
        # outreach, proposal, the booking confirmation (with its invite) and all three replies
        self.assertEqual([m["direction"] for m in thread["messages"]], ["out", "in", "out", "in", "out", "in"])


class SlotRuleTests(unittest.TestCase):
    def test_never_back_to_back_and_inside_working_hours(self):
        tue = datetime(2026, 12, 22, 10, 0, tzinfo=IST)
        busy = [(tue, tue + timedelta(minutes=30))]
        slots = reply_agent.find_slots(busy, MONDAY)
        first = datetime.fromisoformat(slots[0])
        self.assertEqual(first, tue.replace(hour=11))   # 10:30 would be back to back
        self.assertFalse(reply_agent.fits_rules(tue.replace(hour=17, minute=45)))
        self.assertFalse(reply_agent.fits_rules(datetime(2026, 12, 26, 11, 0, tzinfo=IST)))   # Saturday
        self.assertTrue(reply_agent.fits_rules(tue.replace(hour=17, minute=30)))

    def test_gemini_errors_are_sorted_for_retries(self):
        error = urllib.error.HTTPError("u", 503, "busy", {}, None)
        self.addCleanup(error.close)
        with patch.object(discovery, "gemini", side_effect=error):
            with self.assertRaises(TransientError):
                reply_agent.gemini_classify("hi", [], "Acme")
        with patch.object(discovery, "gemini", side_effect=ValueError("GEMINI_API_KEY is required")):
            with self.assertRaises(PermanentError):
                reply_agent.gemini_classify("hi", [], "Acme")


class GmailAdapterTests(unittest.TestCase):
    def test_send_reuses_a_message_already_sent_with_the_same_key(self):
        class Request:
            def __init__(self, result):
                self.result = result

            def execute(self, num_retries=0):
                return self.result

        class Messages:
            sent = []

            def list(self, **kw):
                return Request({"messages": [{"id": "m1", "threadId": "t1"}]})

            def send(self, **kw):
                self.sent.append(kw)
                return Request({"id": "m2", "threadId": "t1"})

        class Users:
            messages_api = Messages()

            def messages(self):
                return self.messages_api

        class Service:
            users_api = Users()

            def users(self):
                return self.users_api

        service = Service()
        result = adapters.GmailMailbox(service).send("a@b.com", "Hi", "Body", "key-1")
        self.assertEqual(result, {"message_id": "m1", "thread_ref": "t1"})
        self.assertEqual(service.users_api.messages_api.sent, [])

    def test_google_calendar_reads_busy_times_and_never_books_twice(self):
        class Request:
            def __init__(self, result):
                self.result = result

            def execute(self, num_retries=0):
                return self.result

        class Events:
            inserted = []

            def list(self, **kw):
                return Request({"items": [{"id": "existing"}]} if kw["privateExtendedProperty"] == "booking_key=old" else {})

            def insert(self, **kw):
                self.inserted.append(kw)
                return Request({"id": "new"})

        class Service:
            events_api = Events()

            def events(self):
                return self.events_api

            def freebusy(self):
                return type("F", (), {"query": lambda _, body: Request({"calendars": {"primary": {"busy": [
                    {"start": "2026-12-22T05:00:00Z", "end": "2026-12-22T05:30:00Z"}]}}})})()

        calendar = adapters.GoogleCalendar(Service())
        start = datetime(2026, 12, 22, 10, 0, tzinfo=IST)
        busy = calendar.busy(start, start + timedelta(days=1))
        self.assertEqual(busy[0][0].astimezone(IST), start.replace(hour=10, minute=30))   # 05:00 UTC = 10:30 IST
        self.assertEqual(calendar.create_event(start, start, "s", "a@b.com", "d", "old"), "existing")
        self.assertEqual(calendar.create_event(start, start, "s", "a@b.com", "d", "fresh"), "new")
        sent = Service.events_api.inserted[0]
        self.assertEqual(sent["sendUpdates"], "all")
        self.assertEqual(sent["body"]["attendees"], [{"email": "a@b.com"}])

    def test_own_address_is_looked_up_once(self):
        calls = []

        class Request:
            def execute(self, num_retries=0):
                calls.append(1)
                return {"emailAddress": "SprintoAgent@gmail.com"}

        class Users:
            def getProfile(self, userId):
                return Request()

        mailbox = adapters.GmailMailbox(type("S", (), {"users": lambda self: Users()})())
        self.assertEqual(mailbox.own_address(), "sprintoagent@gmail.com")
        mailbox.own_address()
        self.assertEqual(len(calls), 1)

    def test_errors_are_classified(self):
        class HttpError(Exception):
            def __init__(self, status):
                self.resp = type("R", (), {"status": status})()

        self.assertIsInstance(adapters.classify_error(HttpError(503)), TransientError)
        self.assertIsInstance(adapters.classify_error(HttpError(429)), TransientError)
        self.assertIsInstance(adapters.classify_error(HttpError(403)), PermanentError)
        self.assertIsInstance(adapters.classify_error(TimeoutError()), TransientError)

    def test_reply_text_drops_the_quoted_email(self):
        text = "Tuesday works.\n\nOn Mon, 21 Dec 2026 at 10:00, Sprinto wrote:\n> Hi Jane\n> ..."
        self.assertEqual(adapters.strip_quoted(text), "Tuesday works.")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = patch.object(discovery, "DB_PATH", Path(self.temp.name) / "test.sqlite3")
        self.path.start()
        support.isolate_database(self)
        discovery.init_db()
        store.init()

    def tearDown(self):
        self.path.stop()
        self.temp.cleanup()


    def test_a_lease_is_given_to_one_caller_until_it_runs_out(self):
        with patch.object(store.time, "time", return_value=1000.0):
            self.assertTrue(store.claim("mail-check", 10))
            self.assertFalse(store.claim("mail-check", 10))     # another instance asking at the same moment
        with patch.object(store.time, "time", return_value=1010.5):
            self.assertTrue(store.claim("mail-check", 10))
    def test_review_rules_match_the_dashboard(self):
        self.assertEqual(store.change_percent("abc", "abc"), 0)
        self.assertEqual(store.change_percent("kitten", "sitting"), 43)
        lead = {"name": "Acme", "domain": "acme.com", "stage": "B", "status": "qualified", "points": [25] * 3,
                "evidence": "Acme sells to banks.", "contact": "Jane Doe", "role": "CTO", "email": "j@acme.com"}
        self.assertEqual(store.import_leads([lead, lead]), 1)
        company = store.get_workspace()["companies"][0]
        self.assertTrue(company["draft"].startswith("Hi Jane,"))
        with self.assertRaises(store.ReviewError) as caught:
            store.decide(company["id"], "rejected", "", "")
        self.assertEqual(caught.exception.field, "reason")
        kind, _ = store.decide(company["id"], "approved", company["draft"] + " Thanks!", "Warmer sign-off")
        self.assertEqual(kind, "edited")
        with self.assertRaises(store.ReviewError):
            store.decide(company["id"], "approved", company["draft"], "")
        log = store.get_workspace()["logs"][0]
        self.assertEqual((log["decision"], log["reason"]), ("edited", "Warmer sign-off"))
        self.assertGreater(log["score"], 0)

    def test_browser_data_is_copied_once(self):
        legacy = {"companies": [{"name": "InvoiceQ", "domain": "invoiceq.com", "stage": "A", "status": "sent",
                                 "points": [25], "evidence": "e", "contact": "M T", "role": "CEO", "draft": "Hi M"}],
                  "logs": [{"company": "InvoiceQ", "decision": "edited", "original": "Hi M", "final": "Hello M",
                            "reason": "Warmer", "date": "2026-12-01T10:00:00Z", "stage": "A", "role": "CEO"},
                           {"company": "Gone", "decision": "rejected", "original": "x", "final": "", "reason": "No fit",
                            "date": "2026-11-01T10:00:00Z"}]}
        self.assertEqual(store.import_legacy(legacy), {"imported": True, "companies": 1, "reviews": 2})
        ws = store.get_workspace()
        self.assertEqual(ws["companies"][0]["sentText"], "Hello M")
        self.assertEqual([l["decision"] for l in ws["logs"]], ["rejected", "edited"])   # oldest first
        self.assertFalse(store.import_legacy(legacy)["imported"])


if __name__ == "__main__":
    unittest.main()
