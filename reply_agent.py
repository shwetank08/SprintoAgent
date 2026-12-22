"""Reply & booking agent (Sequence 2), built with LangGraph. Design: docs/reply-agent-design.md

After the Growth Lead approves an email, this agent handles the conversation: it reads each reply, checks the
calendar, proposes times, books the meeting and keeps the CRM current. One LangGraph run per incoming reply;
the state is saved (checkpointed) in SQLite between replies, so a thread can wait for days and resume.
"""
import json
import sqlite3
import threading
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

import adapters
import discovery
import store
from adapters import PermanentError, SlotTaken, TransientError, classify_error

IST = timezone(timedelta(hours=5, minutes=30))   # India has no daylight saving, so a fixed offset is exact
MEETING = timedelta(minutes=30)
GAP = timedelta(minutes=30)                      # never back to back: half an hour free on each side
DAY_START, DAY_END = 10, 18                      # 10:00–18:00 IST
WORKING_DAYS_AHEAD = 10
SLOTS_PER_PROPOSAL = 3
MAX_ROUNDS = 3                                   # proposal rounds before a person takes over
# Demo Day rule: every email and calendar invite goes to this one address, never to the real contact the
# research found. The contact is still used for the greeting and shown in the dashboard.
RECIPIENT = "info@dayoneconsulting.in"
INTENTS = ["interested", "counter_proposed", "accepted", "not_interested", "out_of_office", "wrong_person", "unclear"]

# Decision 4: attempts per tool. Waits between attempts come from BACKOFF (1 s, then 2 s).
RETRY_TABLE = {
    "read_reply": 3,
    "check_calendar": 3,
    "propose_time": 2,      # sends email: fewer tries, and the send key stops duplicates
    "send_outreach": 2,
    "book_meeting": 3,
    "update_crm": 3,
}
BACKOFF = [1, 2]

_lock = threading.Lock()   # one agent run at a time: the server handles requests on several threads


# ---------------------------------------------------------------- Decision 2: state

class AgentState(TypedDict, total=False):
    thread_id: int
    company: str
    contact_name: str
    contact_email: str
    latest_reply: str
    reply_status: str          # one of INTENTS, or 'none' before the first reply
    calendar_checked: bool     # free slots are fresh; propose_time refuses to run without this
    free_slots: list           # ISO times from check_calendar
    times_proposed: list       # ISO times offered in the latest round; acceptance is matched only to these
    all_proposed: list         # every time ever offered, so a new round offers new times
    reply_round: int           # proposal rounds so far
    requested_time: str        # a specific time the prospect asked for, if any
    chosen_slot: str           # an offered time the prospect accepted
    meeting_status: str        # none · proposed · booked
    crm_logged: bool
    escalation: str            # why a person must take over; empty when the agent is fine
    last_event: str            # what update_crm records
    slot_taken: bool


class ToolFailed(Exception):
    def __init__(self, tool, kind, error, attempts):
        super().__init__(f"{tool} failed ({kind}) after {attempts} attempt{'s' if attempts > 1 else ''}: {error}")
        self.tool, self.kind, self.error, self.attempts = tool, kind, error, attempts


# ---------------------------------------------------------------- slot rules

def working_window(now):
    """From the next working day 10:00 IST to the end of the 10th working day."""
    day = (now.astimezone(IST) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    days = []
    while len(days) < WORKING_DAYS_AHEAD:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days, days[0].replace(hour=DAY_START), days[-1].replace(hour=DAY_END)


def fits_rules(start):
    start = start.astimezone(IST)
    end = start + MEETING
    return (start.weekday() < 5 and start.hour >= DAY_START and
            (end.hour, end.minute) <= (DAY_END, 0) and end.date() == start.date())


def is_free(start, busy):
    end = start + MEETING
    return all(not (b_start < end + GAP and b_end > start - GAP) for b_start, b_end in busy)


def find_slots(busy, now, exclude=(), requested=None):
    """Up to 3 free 30-minute slots, one per day, earliest first. A requested time that fits is listed first."""
    days, _, _ = working_window(now)
    excluded = {datetime.fromisoformat(x) for x in exclude}
    slots = []
    if requested:
        asked = datetime.fromisoformat(requested).astimezone(IST)
        if asked > now and fits_rules(asked) and is_free(asked, busy) and asked not in excluded:
            slots.append(asked)
    for day in days:
        if len(slots) >= SLOTS_PER_PROPOSAL:
            break
        if any(s.date() == day.date() for s in slots):
            continue
        start = day.replace(hour=DAY_START)
        while start + MEETING <= day.replace(hour=DAY_END):
            if start not in excluded and is_free(start, busy):
                slots.append(start)
                break
            start += MEETING
    asked_first = slots[:1] if requested and slots and slots[0] == datetime.fromisoformat(requested).astimezone(IST) else []
    return [s.isoformat() for s in asked_first + sorted(slots[len(asked_first):])]


def label(iso):
    return datetime.fromisoformat(iso).astimezone(IST).strftime("%a %d %b, %H:%M IST")


# ---------------------------------------------------------------- reading a reply (Gemini Flash-Lite)

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "option": {"type": "integer", "description": "Number of the offered time they accepted, or 0"},
        "requested_time": {"type": "string", "description": "ISO 8601 time with +05:30 they asked for, or empty"},
    },
    "required": ["intent", "option", "requested_time"],
}


def gemini_classify(reply, proposed, company, now=None):
    now = (now or datetime.now(IST)).astimezone(IST)
    options = "\n".join(f"{i}. {label(t)} ({t})" for i, t in enumerate(proposed, 1)) or "(no times offered yet)"
    prompt = f"""You read replies to a sales email from Sprinto (compliance automation) to {company}.
Today is {now.strftime('%A %d %B %Y, %H:%M')} IST.

Times offered in the last email:
{options}

Classify the reply into exactly one intent:
- interested: wants to talk, does not pick a time
- counter_proposed: none of the offered times work, or suggests other times
- accepted: clearly picks one of the offered times (give its number in "option")
- not_interested: declines
- out_of_office: automatic away message
- wrong_person: says someone else handles this
- unclear: anything else, or you are unsure

If they name one specific day and time, give it as ISO 8601 with +05:30 in "requested_time", otherwise "".
Use option 0 unless the intent is accepted.

Reply:
\"\"\"{reply[:4000]}\"\"\""""
    try:
        return discovery.gemini(prompt, REPLY_SCHEMA)
    except urllib.error.HTTPError as error:
        raise classify_error(error) from error
    except ValueError as error:
        raise PermanentError(str(error)) from error


# ---------------------------------------------------------------- the agent

class ReplyAgent:
    def __init__(self, mailbox=None, calendar=None, crm=None, classify=None, sleep=time.sleep, clock=None):
        self.mailbox = mailbox or adapters.mailbox()
        self.calendar = calendar or adapters.calendar()
        self.crm = crm or adapters.crm()
        self.classify = classify or gemini_classify
        self.sleep = sleep
        self.clock = clock or (lambda: datetime.now(IST))
        self.graph = self.build_graph()

    # ---------------------------------------------------------------- Decision 4: retries

    def call_tool(self, thread_id, tool, fn):
        """Run one tool call with the retry table: transient errors are retried, permanent ones are not."""
        attempts = RETRY_TABLE[tool]
        for attempt in range(1, attempts + 1):
            try:
                result = fn()
            except SlotTaken:
                self._log_attempt(thread_id, tool, attempt, "ok", "slot no longer free")
                raise
            except Exception as error:
                error = classify_error(error)
                kind = "transient" if isinstance(error, TransientError) else "permanent"
                self._log_attempt(thread_id, tool, attempt, kind, str(error))
                if kind == "permanent" or attempt == attempts:
                    raise ToolFailed(tool, kind, error, attempt) from error
                self.sleep(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
            else:
                self._log_attempt(thread_id, tool, attempt, "ok", "")
                return result

    def _log_attempt(self, thread_id, tool, attempt, outcome, error):
        with discovery.connect() as db:
            db.execute("INSERT INTO tool_attempts (thread_id, tool, attempt, outcome, error, created) VALUES (?,?,?,?,?,?)",
                       (thread_id, tool, attempt, outcome, error[:500], store.now()))

    # ---------------------------------------------------------------- Decision 1: tools

    def _send(self, thread_id, key, subject, body):
        """Send once per key. A key already in the outbox is never sent again, even after a crash or retry."""
        with discovery.connect() as db:
            if db.execute("SELECT 1 FROM messages WHERE sent_key=?", (key,)).fetchone():
                return None
            row = db.execute("SELECT provider_thread_id FROM threads WHERE id=?", (thread_id,)).fetchone()
        sent = self.mailbox.send(RECIPIENT, subject, body, key, row["provider_thread_id"])
        with discovery.connect() as db:
            db.execute("""INSERT INTO messages (thread_id, direction, subject, body, sent_key, created)
                          VALUES (?,?,?,?,?,?)""", (thread_id, "out", subject, body, key, store.now()))
            db.execute("UPDATE threads SET provider_thread_id=COALESCE(provider_thread_id, ?), updated=? WHERE id=?",
                       (sent.get("thread_ref"), store.now(), thread_id))
        return sent

    def read_reply(self, state):
        tid = state["thread_id"]
        try:
            result = self.call_tool(tid, "read_reply", lambda: self.classify(
                state.get("latest_reply", ""), state.get("times_proposed", []), state.get("company", "")))
        except ToolFailed as failed:
            return {"reply_status": "unclear", "escalation": f"The reply could not be read automatically ({failed.error}). Please read it."}
        intent = result.get("intent") if result.get("intent") in INTENTS else "unclear"
        update = {"reply_status": intent, "chosen_slot": "", "requested_time": "", "escalation": "", "slot_taken": False}
        requested = (result.get("requested_time") or "").strip()
        try:
            if requested and datetime.fromisoformat(requested).tzinfo:
                update["requested_time"] = datetime.fromisoformat(requested).astimezone(IST).isoformat()
        except ValueError:
            pass
        proposed = state.get("times_proposed", [])
        option = result.get("option") or 0
        if intent == "accepted" and 1 <= option <= len(proposed):
            update["chosen_slot"] = proposed[option - 1]
        needs_times = intent in ("interested", "counter_proposed") or (intent == "accepted" and not update["chosen_slot"])
        if intent == "unclear":
            update["escalation"] = "The reply's intent is unclear. Please read it and answer yourself."
        elif needs_times and state.get("reply_round", 0) >= MAX_ROUNDS:
            update["escalation"] = f"No time agreed after {MAX_ROUNDS} rounds of proposals. Please take over."
        elif intent in ("not_interested", "out_of_office", "wrong_person"):
            update["last_event"] = intent.replace("_", " ")
        return update

    def check_calendar(self, state):
        tid = state["thread_id"]
        _, start, end = working_window(self.clock())
        try:
            busy = self.call_tool(tid, "check_calendar", lambda: self.calendar.busy(start, end))
        except ToolFailed as failed:
            return {"calendar_checked": False, "free_slots": [],
                    "escalation": f"The calendar could not be read ({failed.error}), so no times were proposed."}
        slots = find_slots(busy, self.clock(), state.get("all_proposed", []), state.get("requested_time") or None)
        if not slots:
            return {"calendar_checked": True, "free_slots": [],
                    "escalation": f"No free 30-minute slot in the next {WORKING_DAYS_AHEAD} working days."}
        return {"calendar_checked": True, "free_slots": slots}

    def propose_time(self, state):
        tid = state["thread_id"]
        if not state.get("calendar_checked") or not state.get("free_slots"):
            return {"escalation": "Refused to propose times that were not freshly checked against the calendar."}
        round_ = state.get("reply_round", 0) + 1
        slots = state["free_slots"]
        first = (state.get("contact_name") or "").split(" ")[0] or "there"
        intro = ("No problem. Here are some other times" if state.get("reply_status") in ("counter_proposed", "accepted")
                 else "Thanks for getting back to me. Here are a few times")
        lines = "\n".join(f"  {i}. {label(s)}" for i, s in enumerate(slots, 1))
        body = (f"Hi {first},\n\n{intro} for a 30-minute call:\n\n{lines}\n\n"
                f"Reply with the number that suits you, or suggest another time.\n\nBest,\nSprinto Growth")
        subject = f"Re: Compliance at {state.get('company', '')}"
        try:
            self.call_tool(tid, "propose_time", lambda: self._send(tid, f"thread{tid}:propose:{round_}", subject, body))
        except ToolFailed as failed:
            return {"escalation": f"The proposed times could not be sent ({failed.error})."}
        with discovery.connect() as db:
            db.execute("UPDATE proposals SET status='superseded' WHERE thread_id=? AND status='offered'", (tid,))
            db.executemany("INSERT OR IGNORE INTO proposals (thread_id, round, start, end) VALUES (?,?,?,?)",
                           [(tid, round_, s, (datetime.fromisoformat(s) + MEETING).isoformat()) for s in slots])
        return {"times_proposed": slots, "all_proposed": state.get("all_proposed", []) + slots, "reply_round": round_,
                "meeting_status": "proposed", "calendar_checked": False, "free_slots": [],
                "last_event": f"proposed {len(slots)} times (round {round_})"}

    def book_meeting(self, state):
        tid = state["thread_id"]
        start = datetime.fromisoformat(state["chosen_slot"])
        end = start + MEETING
        key = f"thread{tid}:book:{start.isoformat()}"
        with discovery.connect() as db:
            if db.execute("SELECT 1 FROM meetings WHERE booking_key=?", (key,)).fetchone():
                return {"meeting_status": "booked", "last_event": f"booked {label(state['chosen_slot'])}"}

        def book():
            busy = self.calendar.busy(start - GAP, end + GAP)
            if not is_free(start, busy):
                raise SlotTaken()
            return self.calendar.create_event(
                start, end, f"Sprinto × {state.get('company', '')}", RECIPIENT,
                "30-minute intro call booked by the Sprinto outbound agent.", key)

        try:
            event_id = self.call_tool(tid, "book_meeting", book)
        except SlotTaken:
            update = {"slot_taken": True, "chosen_slot": "", "calendar_checked": False, "meeting_status": "proposed"}
            if state.get("reply_round", 0) >= MAX_ROUNDS:
                update["escalation"] = "The accepted time was taken before it could be booked, and the proposal limit is reached."
            return update
        except ToolFailed as failed:
            return {"escalation": f"The meeting could not be booked ({failed.error})."}
        with discovery.connect() as db:
            db.execute("INSERT INTO meetings (thread_id, start, end, event_id, booking_key, created) VALUES (?,?,?,?,?,?)",
                       (tid, start.isoformat(), end.isoformat(), event_id, key, store.now()))
            db.execute("UPDATE proposals SET status='accepted' WHERE thread_id=? AND start=?", (tid, start.isoformat()))
        return {"meeting_status": "booked", "last_event": f"booked {label(state['chosen_slot'])}"}

    def escalate(self, state):
        return {"last_event": f"handed to a person: {state.get('escalation', '')}"}

    def update_crm(self, state):
        """Record the latest event. A failure leaves crm_logged false and is retried on the next run."""
        tid = state["thread_id"]
        event = state.get("last_event") or state.get("reply_status", "")
        with discovery.connect() as db:
            owed = [dict(r) for r in db.execute("SELECT id, event, detail FROM crm_log WHERE thread_id=? AND status='failed'", (tid,))]
        logged = True
        for item in owed + [{"id": None, "event": event, "detail": state.get("company", "")}]:
            try:
                self.call_tool(tid, "update_crm", lambda item=item: self.crm.record(tid, item["event"], item["detail"]))
                status = "logged"
            except ToolFailed:
                status, logged = "failed", False
            with discovery.connect() as db:
                if item["id"]:
                    db.execute("UPDATE crm_log SET status=? WHERE id=?", (status, item["id"]))
                else:
                    db.execute("INSERT INTO crm_log (thread_id, event, detail, status, created) VALUES (?,?,?,?,?)",
                               (tid, item["event"], item["detail"], status, store.now()))
        return {"crm_logged": logged}

    # ---------------------------------------------------------------- Decision 3: edges

    def build_graph(self):
        graph = StateGraph(AgentState)
        for name in ("read_reply", "check_calendar", "propose_time", "book_meeting", "escalate", "update_crm"):
            graph.add_node(name, getattr(self, name))
        graph.add_edge(START, "read_reply")
        graph.add_conditional_edges("read_reply", after_read,
                                    ["check_calendar", "book_meeting", "update_crm", "escalate"])
        graph.add_conditional_edges("check_calendar", lambda s: "escalate" if s.get("escalation") else "propose_time",
                                    ["propose_time", "escalate"])
        graph.add_conditional_edges("propose_time", lambda s: "escalate" if s.get("escalation") else "update_crm",
                                    ["update_crm", "escalate"])
        graph.add_conditional_edges("book_meeting", after_book, ["check_calendar", "update_crm", "escalate"])
        graph.add_edge("escalate", "update_crm")
        graph.add_edge("update_crm", END)
        return graph

    # ---------------------------------------------------------------- running it

    def send_outreach(self, draft_id):
        """Start a thread by sending the approved email. Called when a draft is approved or edited."""
        with _lock:
            with discovery.connect() as db:
                if db.execute("SELECT 1 FROM threads WHERE draft_id=?", (draft_id,)).fetchone():
                    return None
                row = db.execute("""SELECT d.company_id, d.contact_id, c.name, r.final FROM drafts d
                                    JOIN companies c ON c.id = d.company_id JOIN reviews r ON r.draft_id = d.id
                                    WHERE d.id=? AND r.decision IN ('approved','edited')""", (draft_id,)).fetchone()
                if not row:
                    return None
                tid = db.execute("""INSERT INTO threads (draft_id, company_id, contact_id, provider, crm_logged, updated)
                                    VALUES (?,?,?,?,1,?)""",   # nothing is owed to the CRM yet
                                 (draft_id, row["company_id"], row["contact_id"], self.mailbox.name, store.now())).lastrowid
            try:
                self.call_tool(tid, "send_outreach",
                               lambda: self._send(tid, f"draft{draft_id}:outreach", f"Compliance at {row['name']}", row["final"]))
            except ToolFailed as failed:
                self._set_thread(tid, status="escalated", escalation=f"The email could not be sent ({failed.error}).")
            return tid

    def receive_reply(self, thread_id, text, provider_message_id=None):
        """Store a reply and run the graph once. Returns the thread's state afterwards."""
        with _lock:
            with discovery.connect() as db:
                thread = db.execute("""SELECT t.*, c.name AS company, ct.name AS contact_name, ct.email AS contact_email
                                       FROM threads t JOIN companies c ON c.id = t.company_id
                                       LEFT JOIN contacts ct ON ct.id = t.contact_id WHERE t.id=?""", (thread_id,)).fetchone()
                if not thread:
                    raise LookupError("No such thread.")
                if provider_message_id and db.execute("SELECT 1 FROM messages WHERE provider_message_id=?",
                                                      (provider_message_id,)).fetchone():
                    return None
                message_id = db.execute("""INSERT INTO messages (thread_id, direction, body, provider_message_id, created)
                                           VALUES (?,?,?,?,?)""",
                                        (thread_id, "in", text, provider_message_id, store.now())).lastrowid
            if thread["status"] != "waiting":   # escalated, booked or closed: a person handles anything further
                if thread["status"] != "escalated":
                    self._set_thread(thread_id, status="escalated",
                                     escalation="A new reply arrived after the conversation ended. Please read it.")
                return self._thread_state(thread_id)
            config = {"configurable": {"thread_id": f"thread-{thread_id}"}}
            conn = sqlite3.connect(discovery.DB_PATH, check_same_thread=False)
            try:
                app = self.graph.compile(checkpointer=SqliteSaver(conn))
                fresh = not app.get_state(config).values
                run_input = {"thread_id": thread_id, "company": thread["company"], "contact_name": thread["contact_name"] or "",
                             "contact_email": thread["contact_email"] or "", "latest_reply": text, "escalation": "",
                             "last_event": "", "chosen_slot": "", "requested_time": "", "slot_taken": False}
                if fresh:
                    run_input.update(reply_status="none", calendar_checked=False, free_slots=[], times_proposed=[],
                                     all_proposed=[], reply_round=0, meeting_status="none", crm_logged=True)
                state = app.invoke(run_input, config)
            finally:
                conn.close()
            with discovery.connect() as db:
                db.execute("UPDATE messages SET intent=? WHERE id=?", (state.get("reply_status"), message_id))
            status = ("escalated" if state.get("escalation") else "booked" if state.get("meeting_status") == "booked"
                      else "closed" if state.get("reply_status") in ("not_interested", "wrong_person") else "waiting")
            self._set_thread(thread_id, status=status, escalation=state.get("escalation", ""),
                             reply_status=state.get("reply_status", "none"),
                             calendar_checked=int(bool(state.get("calendar_checked"))),
                             times_proposed=json.dumps(state.get("times_proposed", [])),
                             reply_round=state.get("reply_round", 0), meeting_status=state.get("meeting_status", "none"),
                             crm_logged=int(bool(state.get("crm_logged"))))
            return state

    def resume(self, thread_id):
        """A person dealt with the escalation: let the agent handle the next reply again."""
        self._set_thread(thread_id, status="waiting", escalation="")

    def poll(self):
        """Fetch new replies from Gmail for every waiting thread. Returns how many were processed."""
        if not self.mailbox.connected:
            return 0
        with discovery.connect() as db:
            threads = db.execute("SELECT id, provider_thread_id FROM threads WHERE status='waiting' AND provider='gmail' "
                                 "AND provider_thread_id IS NOT NULL").fetchall()
        handled = 0
        for thread in threads:
            for reply in self.mailbox.fetch_replies(thread["provider_thread_id"]):
                if self.receive_reply(thread["id"], reply["text"], reply["id"]) is not None:
                    handled += 1
        return handled

    def _set_thread(self, thread_id, **fields):
        fields["updated"] = store.now()
        with discovery.connect() as db:
            db.execute(f"UPDATE threads SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?",
                       (*fields.values(), thread_id))

    def _thread_state(self, thread_id):
        with discovery.connect() as db:
            return dict(db.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone())


def after_read(state):
    if state.get("escalation"):
        return "escalate"
    intent = state.get("reply_status")
    if intent == "accepted" and state.get("chosen_slot"):
        return "book_meeting"
    if intent in ("interested", "counter_proposed", "accepted"):
        return "check_calendar"
    return "update_crm"   # not interested, out of office, wrong person


def after_book(state):
    if state.get("escalation"):
        return "escalate"
    if state.get("slot_taken"):
        return "check_calendar"   # loop back: offer fresh times
    return "update_crm"


def list_threads():
    """Every conversation with its messages, offered times, meeting, CRM log and tool attempts."""
    with discovery.connect() as db:
        threads = [dict(r) for r in db.execute("""
            SELECT t.*, c.name AS company, c.domain, ct.name AS contact, ct.role, ct.email FROM threads t
            JOIN companies c ON c.id = t.company_id LEFT JOIN contacts ct ON ct.id = t.contact_id
            ORDER BY t.updated DESC""")]
        for t in threads:
            t["times_proposed"] = json.loads(t["times_proposed"] or "[]")
            for table, order in (("messages", "id"), ("proposals", "round, start"), ("meetings", "id"),
                                 ("crm_log", "id"), ("tool_attempts", "id")):
                t[table] = [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE thread_id=? ORDER BY {order}", (t["id"],))]
    return threads


def graph_mermaid():
    """The compiled graph as a Mermaid diagram, generated from the code (for the design doc and the dashboard)."""
    return ReplyAgent(mailbox=adapters.LocalMailbox(), calendar=adapters.LocalCalendar(),
                      classify=lambda *a: {}).graph.compile().get_graph().draw_mermaid()


if __name__ == "__main__":
    print(graph_mermaid())
