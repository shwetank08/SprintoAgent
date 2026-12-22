# Reply & Booking Agent: Design

Sequence 2 of the Sprinto outbound system: what happens **after** the Growth Lead approves an email.
A prospect replies, and the agent has to understand the reply, offer meeting times, book the call and keep the CRM current, without double-booking, without sending an email twice, and handing over to a human when it cannot finish the job safely.

The five decisions below are made in order. Each depends on the ones before it:

```
1 Tools ──► 2 State ──► 3 Edges ──► 4 Retry table ──► 5 Framework
 (what it can do) (what it remembers) (what follows what) (what to do when a step fails) (what can run all that)
```

---

## Decision 1: Tools and descriptions

A *tool* is a real action with an effect outside the agent. Reading and classifying the reply is the agent's own reasoning step, not a tool.

| Tool | What it does | Side effect | Safe to repeat? |
|---|---|---|---|
| `check_calendar` | Finds free 30-minute slots in the next 10 working days, **weekdays 10:00–18:00 IST**, never back to back with an existing meeting (30-minute gap on both sides). Returns up to 3 slots on different days where possible. | None (read only) | Yes |
| `propose_time` | Emails the prospect the slots from `check_calendar`, in the same email thread as the outreach. | **Sends an email** | **No**: a retry could send it twice, so every send carries a key (`thread:round`) and a key already sent is never sent again |
| `book_meeting` | Re-checks that the chosen slot is still free, then creates the calendar event and sends the invite. | **Creates an event** | Only with the same key (`thread:slot`); a slot that is no longer free is a normal outcome, not an error |
| `update_crm` | Records what happened (proposed, booked, declined, escalated) against the company. | Writes a CRM record | Yes (one record per event key) |

Reasoning step (not a tool): **`read_reply`** sorts the latest reply into one intent with Gemini Flash-Lite:

| Intent | Meaning |
|---|---|
| `interested` | Wants to talk, no specific time |
| `counter_proposed` | Suggests other times, or none of the offered times work |
| `accepted` | Picks one of the offered times |
| `not_interested` | Declines |
| `out_of_office` | Auto-reply |
| `wrong_person` | Redirects to someone else |
| `unclear` | Anything the agent should not guess about |

---

## Decision 2: State schema

One state object per email thread. LangGraph saves it after every step (a *checkpoint*), so the agent can stop while it waits days for a reply and carry on exactly where it was.

| Field | Type | Set by | Why it exists |
|---|---|---|---|
| `thread_id` | text | start | Ties the state to one conversation |
| `company`, `contact_name`, `contact_email` | text | start | Who the agent is talking to |
| `latest_reply` | text | inbound email | What `read_reply` classifies |
| **`reply_status`** | intent (see above) | `read_reply` | Chooses the next edge |
| **`calendar_checked`** | bool | `check_calendar` | `propose_time` refuses to run on slots that were not freshly checked |
| `free_slots` | list of times | `check_calendar` | Input to `propose_time` |
| **`times_proposed`** | list of times | `propose_time` | What the prospect can accept; an acceptance is matched only against these |
| **`reply_round`** | int | `propose_time` | Counts proposal rounds; after **3** the agent hands over to a human |
| `chosen_slot` | time | `read_reply` | The slot to book |
| **`meeting_status`** | `none` · `proposed` · `booked` | `propose_time`, `book_meeting` | Stops the agent from booking twice |
| **`crm_logged`** | bool | `update_crm` | False means a CRM write is still owed and will be retried |
| `escalation` | text or empty | any step | Why a human must take over; empty when the agent is fine |
| `last_event` | text | each tool | What `update_crm` records |

The fields in bold are the six from the brief.

---

## Decision 3: Edges

```mermaid
flowchart TD
    START([Reply arrives]) --> R[read_reply]
    R -->|interested / counter_proposed| C[check_calendar]
    R -->|accepted, slot was offered| B[book_meeting]
    R -->|accepted, slot not offered| C
    R -->|not_interested / out_of_office / wrong_person| U[update_crm]
    R -->|unclear| E[escalate]
    R -->|reply_round already 3| E
    C -->|slots found| P[propose_time]
    C -->|no free slot in 10 working days| E
    C -->|calendar failed after retries| E
    P --> U
    B -->|booked| U
    B -->|slot taken meanwhile| C
    E --> U
    U --> STOP([Wait for the next reply])
```

Rules behind the arrows:

- **Loop-back:** a counter-proposal, or a slot taken between proposing and booking, goes back to `check_calendar`, so new times are always based on a fresh check.
- **`propose_time` only follows `check_calendar`.** Times are never proposed from memory.
- **`book_meeting` only books a slot from `times_proposed`.** If the prospect names some other time, the agent checks the calendar instead of booking blind.
- **Every path ends in `update_crm`**, so the CRM always reflects the latest state.
- **Escalation is a path, not a crash.** It records why and stops the agent for that thread until a person acts.
- The graph then stops. The next reply starts it again on the same thread, from the saved state.

---

## Decision 4: Retry table

Errors are sorted into **transient** (likely to work if tried again: time-outs, rate limits, 5xx) and **permanent** (will fail again: revoked access, invalid address, bad input). Every attempt is written to the `tool_attempts` table.

| Tool | Transient failure | Permanent failure | Attempts (backoff) | When retries run out | What depends on it |
|---|---|---|---|---|---|
| `read_reply` (Gemini) | time-out, 429, 5xx | bad request | 3 (1 s, 2 s) | Escalate: a person reads the reply | Every edge, so never guess |
| `check_calendar` | time-out, 429, 5xx | access revoked (401/403) | 3 (1 s, 2 s) | **Escalate.** `propose_time` depends on it, and proposing unchecked times risks a double booking | `propose_time`, `book_meeting` |
| `propose_time` | time-out or 5xx **before** the send is confirmed | invalid recipient, access revoked | 2, same key | Escalate | The prospect's next reply |
| `book_meeting` | time-out, 429, 5xx | access revoked | 3 (1 s, 2 s), same key | Escalate | `update_crm` |
| `book_meeting` | *slot taken* is **not a failure** | – | – | Loop back to `check_calendar` | – |
| `update_crm` | time-out, 429, 5xx | bad record | 3 (1 s, 2 s) | **Don't escalate.** Leave `crm_logged = false` and try again on the next run. Nothing downstream waits for the CRM | Nothing |

Why the two cases differ: if `check_calendar` fails, the next step would act on missing information, so the agent stops. If `update_crm` fails, the meeting is still booked correctly. The CRM is only behind, so the agent carries on and settles it later.

---

## Decision 5: Framework choice: LangGraph

The design above needs four things a hand-built loop would have to reinvent:

| Need from Decisions 2–4 | LangGraph feature |
|---|---|
| Shared state with interdependent fields | `StateGraph` with a typed state |
| Branches and loop-backs chosen by state | `add_conditional_edges` |
| Pause for days between replies, then resume | **Checkpointer** (`SqliteSaver`) keyed by `thread_id` |
| Retries that remember earlier attempts | State plus the `tool_attempts` table, kept across checkpoints |

Sequence 1 (research, qualification, drafting) stays plain Python: it runs once, straight through, with no waiting and no loops, so a graph framework would add nothing there.

---

## Database design

One SQLite file, `data/growth.sqlite3`. LangGraph's own `checkpoints` and `writes` tables live in the same file.

```mermaid
erDiagram
    runs ||--o{ leads : "researched in"
    leads ||--o| companies : "imported as"
    companies ||--o{ contacts : has
    companies ||--o{ drafts : gets
    contacts ||--o{ drafts : "addressed to"
    drafts ||--o| reviews : "decided by"
    drafts ||--o| threads : "sent as"
    threads ||--o{ messages : contains
    threads ||--o{ proposals : offers
    threads ||--o| meetings : books
    threads ||--o{ crm_log : records
    threads ||--o{ tool_attempts : logs
```

| Table | One row per | Key columns |
|---|---|---|
| `runs` | Discovery run | mode, status, warnings |
| `leads` | Company per run (research snapshot) | run_id, domain, payload (JSON) |
| `companies` | Company in the review workspace | domain (unique), name, stage, segment, size, score, status, source lead |
| `contacts` | Decision-maker | company_id, name, role, email, ladder_rank, source, confidence |
| `drafts` | Outreach draft | company_id, contact_id, body, status, guided_by (review ids) |
| `reviews` | Human decision | draft_id, decision, original, final, reason, disagreement, context (segment, stage, role, evidence) |
| `threads` | Email conversation | draft_id, provider_thread_id, the Decision 2 fields, status |
| `messages` | Email in or out | thread_id, direction, body, intent, sent_key (unique: no double sends) |
| `proposals` | Offered slot | thread_id, round, start, end, status |
| `meetings` | Booked call | thread_id, start, end, event_id, booking_key (unique) |
| `crm_log` | CRM event | thread_id, event, detail, status |
| `tool_attempts` | Tool call | thread_id, tool, attempt, outcome (ok · transient · permanent), error |

Two changes from before:

1. **Review decisions move from the browser to the database.** They are the training data for the feedback loop, and browser storage can be wiped by clearing site data. Existing browser data is copied over once, on first load.
2. **Company facts get real columns** (stage, score, status, role) instead of living only inside a JSON blob, so they can be queried. The full research snapshot is kept as JSON for the evidence views.

## Demo Day rules

- **Fixed recipient:** every email (`propose_time`, outreach) and calendar invite (`book_meeting`) goes to `info@dayoneconsulting.in`, set once as `RECIPIENT` in `reply_agent.py`. The researched contact is kept for the greeting and the dashboard only.
- **Fast replies:** the evaluation bot answers within seconds, so open conversations are checked in the mailbox every 10 seconds (`GMAIL_POLL_SECONDS`), and the agent runs as soon as a reply is found.

## Connections

| Service | Without it | With it |
|---|---|---|
| Email: Zoho or any SMTP/IMAP mailbox (app password) | Approved emails go to the local test outbox; replies are pasted in by hand | Approved emails are sent from that address; replies are found in the inbox every 10 seconds by their reply headers or subject; a booked call is confirmed by email with a calendar invite (.ics) |
| Gmail (OAuth) | Approved emails go to the local test outbox; replies are pasted in by hand | Approved emails are sent from the Growth Lead's Gmail; replies are read from the same thread every 10 seconds |
| Google Calendar (OAuth) | Free/busy comes only from meetings this app booked | Free/busy and bookings use the Growth Lead's real calendar |
| CRM | The `crm_log` table is the record | A CRM adapter can be added; the case does not name one |
