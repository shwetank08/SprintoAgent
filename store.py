"""Review workspace and outreach records in SQLite.

Companies, contacts, drafts and human review decisions used to live in browser storage. They are the
training data for the feedback loop, so they now live here. The rules (routing, drafting from past
corrections, disagreement scores) are the same ones the dashboard used, ported from TypeScript.
"""
import json
import re
import time
import uuid
from datetime import datetime, timezone

import db as db_layer
import discovery

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL UNIQUE,                 -- domain, or lower-case name when no website is known
    name TEXT NOT NULL, domain TEXT NOT NULL DEFAULT '',
    stage TEXT, segment TEXT, size INTEGER, score INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('pending','flagged','dropped','sent','rejected')),
    lead_id INTEGER REFERENCES leads(id),     -- the research snapshot it was imported from
    research TEXT NOT NULL DEFAULT '{}',      -- full snapshot (evidence, quotes, pages) for the evidence views
    created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    name TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '',
    ladder_rank INTEGER, source TEXT, confidence INTEGER
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id),
    contact_id INTEGER REFERENCES contacts(id),
    body TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','approved','edited','rejected')),
    guided_by TEXT NOT NULL DEFAULT '[]',     -- review ids whose corrections shaped this draft
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY,
    draft_id INTEGER UNIQUE REFERENCES drafts(id),
    company TEXT NOT NULL, segment TEXT, stage TEXT, role TEXT NOT NULL DEFAULT '', evidence TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL CHECK (decision IN ('approved','edited','rejected')),
    original TEXT NOT NULL, final TEXT NOT NULL, reason TEXT NOT NULL,
    disagreement INTEGER NOT NULL CHECK (disagreement BETWEEN 0 AND 100),
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY,
    draft_id INTEGER UNIQUE REFERENCES drafts(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    contact_id INTEGER REFERENCES contacts(id),
    provider TEXT NOT NULL,                   -- 'gmail' or 'local' (test outbox)
    provider_thread_id TEXT,
    reply_status TEXT NOT NULL DEFAULT 'none',
    calendar_checked INTEGER NOT NULL DEFAULT 0,
    times_proposed TEXT NOT NULL DEFAULT '[]',
    reply_round INTEGER NOT NULL DEFAULT 0,
    meeting_status TEXT NOT NULL DEFAULT 'none',
    crm_logged INTEGER NOT NULL DEFAULT 0,
    escalation TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','escalated','booked','closed')),
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES threads(id),
    direction TEXT NOT NULL CHECK (direction IN ('out','in')),
    subject TEXT NOT NULL DEFAULT '', body TEXT NOT NULL,
    intent TEXT,
    reason TEXT NOT NULL DEFAULT '',           -- inbound: why the agent chose that label
    quote TEXT NOT NULL DEFAULT '',            -- inbound: the reply's exact words that decided it
    sent_key TEXT UNIQUE,                     -- outbound only: the same key is never sent twice
    provider_message_id TEXT UNIQUE,          -- inbound only: the same reply is never processed twice
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES threads(id),
    round INTEGER NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'offered' CHECK (status IN ('offered','accepted','superseded')),
    UNIQUE(thread_id, round, start)
);
CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL REFERENCES threads(id),
    start TEXT NOT NULL, end TEXT NOT NULL,
    event_id TEXT, booking_key TEXT NOT NULL UNIQUE,
    meeting_link TEXT NOT NULL DEFAULT '',     -- the video call (a Jitsi room) sent with the invite
    status TEXT NOT NULL DEFAULT 'booked' CHECK (status IN ('booked','cancelled')),
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_log (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER REFERENCES threads(id),
    event TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('logged','failed')),
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_attempts (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER REFERENCES threads(id),
    tool TEXT NOT NULL, attempt INTEGER NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('ok','transient','permanent')),
    error TEXT NOT NULL DEFAULT '',
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS crm_links (          -- the CRM deal opened for a conversation (HubSpot)
    thread_id INTEGER PRIMARY KEY REFERENCES threads(id), deal_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leases (             -- jobs only one server copy may do at a time (the inbox check)
    name TEXT PRIMARY KEY, holder TEXT NOT NULL, until DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS contacts_company ON contacts(company_id);
CREATE INDEX IF NOT EXISTS drafts_company ON drafts(company_id);
CREATE INDEX IF NOT EXISTS messages_thread ON messages(thread_id);
CREATE INDEX IF NOT EXISTS attempts_thread ON tool_attempts(thread_id);
"""

SMALL_COMPANY = 50
MIN_REVIEWS = 5


def init():
    with discovery.connect() as db:
        db.executescript(SCHEMA)
        have = db_layer.columns(db, "messages")
        for column in ("reason", "quote"):                 # databases made before these columns existed
            if column not in have:
                db.execute(f"ALTER TABLE messages ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if "meeting_link" not in db_layer.columns(db, "meetings"):
            db.execute("ALTER TABLE meetings ADD COLUMN meeting_link TEXT NOT NULL DEFAULT ''")


def claim(name, seconds):
    """True for exactly one caller until `seconds` pass, even across server copies sharing the database."""
    holder, moment = uuid.uuid4().hex, time.time()
    with discovery.connect() as db:
        db.execute("INSERT INTO leases (name, holder, until) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE "
                   "SET holder=excluded.holder, until=excluded.until WHERE leases.until <= ?",
                   (name, holder, moment + seconds, moment))
        return db.execute("SELECT holder FROM leases WHERE name=?", (name,)).fetchone()[0] == holder


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ReviewError(ValueError):
    """A decision the reviewer has to fix (missing reason, empty draft, already decided)."""

    def __init__(self, message, field="draft"):
        super().__init__(message)
        self.field = field


# ---------------------------------------------------------------- disagreement (0 untouched … 100 rejected)

def change_percent(a, b):
    """Character edit distance as a percentage of the longer text, common prefix and suffix trimmed."""
    if a == b:
        return 0
    start, end_a, end_b = 0, len(a), len(b)
    while start < end_a and start < end_b and a[start] == b[start]:
        start += 1
    while end_a > start and end_b > start and a[end_a - 1] == b[end_b - 1]:
        end_a -= 1
        end_b -= 1
    x, y = a[start:end_a], b[start:end_b]
    prev = list(range(len(y) + 1))
    for i in range(1, len(x) + 1):
        row = [i] + [0] * len(y)
        for j in range(1, len(y) + 1):
            row[j] = min(row[j - 1] + 1, prev[j] + 1, prev[j - 1] + (x[i - 1] != y[j - 1]))
        prev = row
    return round(100 * prev[len(y)] / max(len(a), len(b), 1))


def disagreement(decision, original, final):
    if decision == "approved":
        return 0
    if decision == "rejected":
        return 100
    return change_percent(original, final)


# ---------------------------------------------------------------- drafting from past corrections

def _words(text):
    return set(re.findall(r"[a-z]{4,}", (text or "").lower()))


def related_corrections(company, reviews):
    """Up to 5 edited drafts for the same segment and stage whose evidence shares words with this one."""
    context = _words(company.get("evidence"))
    scored = []
    for r in reviews:
        if r["decision"] != "edited" or r.get("segment") != company.get("segment") or r.get("stage") != company.get("stage"):
            continue
        words = _words(r.get("evidence"))
        overlap = len(words & context) / max(1, (len(words) * len(context)) ** 0.5)
        if overlap >= 0.15:
            scored.append((overlap, r["created"], r))
    scored.sort(key=lambda x: (-x[0], _reverse(x[1])))
    return [r for _, _, r in scored[:5]]


def _reverse(text):
    return [-ord(ch) for ch in text]   # newest first on ties


# Notes discovery adds to the front of a summary for the reviewer. They are never written to a prospect.
INTERNAL_NOTE = re.compile(
    r"^\s*(Funding stage not confirmed; check before outreach\.|Not a SaaS company\.|Outside Series A.C \([^)]*\)\.|"
    r"\d+ employees: (close to|far outside) the [^.]*\.|Already certified \(keep-compliant pitch\)\.|Already certified:[^.]*\.?|"
    r"Website could not be read[^.]*\.(\s*Check it yourself before deciding\.)?)\s*")


def prospect_fact(evidence):
    """The evidence summary without the reviewer notes at its start."""
    text = evidence or ""
    while True:
        cleaned = INTERNAL_NOTE.sub("", text, count=1)
        if cleaned == text:
            return text.strip()
        text = cleaned


def certificate_named(quote):
    """SOC 2 and/or ISO 27001 as the quote names them; never a certificate the quote does not name."""
    found = [label for label, pattern in (("SOC 2", r"soc\s?(2|ii)"), ("ISO 27001", r"iso(\s?/\s?iec)?\s?27001"))
             if re.search(pattern, quote or "", re.I)]
    return " and ".join(found) or "a security certification"


def keep_compliant_email(company, name, fact, ask):
    """For a company that already holds a certificate: the pitch is keeping it, not getting it."""
    company_name = company.get("name") or "your team"
    certificate = certificate_named(company.get("certified_quote"))
    detail = f" {fact}." if fact else ""
    others = [f for f in ("SOC 2", "ISO 27001", "GDPR", "HIPAA") if f not in certificate]
    nxt = ", ".join(others[:-1]) + " or " + others[-1]
    return (f"Hi {name},\n\nI saw {company_name} already holds {certificate}.{detail} Keeping it audit-ready every "
            f"year, and adding the next framework ({nxt}) without another scramble, is "
            "usually where the work piles up.\n\nSprinto keeps the evidence collecting itself between audits. "
            f"{ask}\n\nBest,\nSprinto Growth")


def draft_for(company, reviews=()):
    guides = related_corrections(company, reviews)
    guidance = " ".join(r["reason"].lower() for r in guides)
    fact = prospect_fact(company.get("evidence")).rstrip(".")
    company_name = company.get("name") or "your team"   # Demo Day: one shared inbox, so the body names the company
    opening = (f"{company_name}\u2019s recent signal stood out: {fact}." if "opening" in guidance or "hook" in guidance
               else f"I noticed this about {company_name}: {fact}.")
    ask = ("Open to a 15-minute conversation?" if "short" in guidance or "cta" in guidance
           else "Would a short conversation about your current approach be useful?")
    name = (company.get("contact") or "").split(" ")[0] or "there"
    if company.get("pitch") == "keep_compliant":
        return keep_compliant_email(company, name, fact, ask), [r["id"] for r in guides]
    body = (f"Hi {name},\n\n{opening} That can make gathering audit evidence a time-consuming process.\n\n"
            f"Sprinto helps SaaS teams organize compliance workflows. {ask}\n\nBest,\nSprinto Growth")
    return body, [r["id"] for r in guides]


# ---------------------------------------------------------------- reading the workspace

def _reviews(db):
    return [dict(r) for r in db.execute("SELECT * FROM reviews ORDER BY created, id")]


def get_workspace():
    """Companies and review records, in the shape the dashboard uses."""
    with discovery.connect() as db:
        rows = db.execute("""
            SELECT c.*, ct.name AS contact, ct.role, ct.email, ct.source AS contact_source,
                   ct.confidence AS contact_confidence,
                   d.id AS draft_id, d.body AS draft, d.guided_by, r.final AS sent_text
            FROM companies c
            LEFT JOIN drafts d ON d.id = (SELECT MAX(id) FROM drafts WHERE company_id = c.id)
            LEFT JOIN contacts ct ON ct.id = COALESCE(d.contact_id,
                                                      (SELECT MIN(id) FROM contacts WHERE company_id = c.id))
            LEFT JOIN reviews r ON r.draft_id = d.id
            ORDER BY c.id""").fetchall()
        reviews = _reviews(db)
    companies = []
    for row in rows:
        research = json.loads(row["research"] or "{}")
        companies.append({
            **research,
            "id": row["id"], "leadId": row["lead_id"], "name": row["name"], "domain": row["domain"], "stage": row["stage"],
            "segment": row["segment"], "size": row["size"], "status": row["status"],
            "contact": row["contact"] or "", "role": row["role"] or "", "email": row["email"] or "",
            "contact_source": row["contact_source"], "contact_confidence": row["contact_confidence"],
            "draft": row["draft"] or "", "draftId": row["draft_id"],
            "guidedBy": json.loads(row["guided_by"] or "[]"),
            "sentText": row["sent_text"] if row["status"] == "sent" else "",
        })
    logs = [{"id": r["id"], "company": r["company"], "segment": r["segment"], "stage": r["stage"],
             "role": r["role"], "evidence": r["evidence"], "decision": r["decision"], "original": r["original"],
             "final": r["final"], "reason": r["reason"], "date": r["created"], "score": r["disagreement"]}
            for r in reviews]
    return {"companies": companies, "logs": logs}


# ---------------------------------------------------------------- import and decide

def _key(lead):
    return (lead.get("domain") or "").lower() or (lead.get("name") or "").strip().lower()


def _insert_company(db, lead, status, lead_id=None, created=None):
    stamp = created or now()
    research = {k: v for k, v in lead.items()
                if k not in ("id", "status", "contact", "role", "email", "draft", "sentText", "run_id",
                             "run_started", "run_mode")}
    cur = db.execute("""INSERT INTO companies (key, name, domain, stage, segment, size, score, status, lead_id,
                                               research, created, updated)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (_key(lead), lead.get("name") or lead.get("domain") or "Unknown", lead.get("domain") or "",
                      lead.get("stage"), lead.get("segment"), lead.get("size"),
                      int(lead.get("score") or sum(lead.get("points") or [])), status, lead_id,
                      json.dumps(research), stamp, stamp))
    company_id = cur.lastrowid
    contact_id = None
    if lead.get("contact") or lead.get("email"):
        contact_id = db.execute("""INSERT INTO contacts (company_id, name, role, email, ladder_rank, source, confidence)
                                   VALUES (?,?,?,?,?,?,?)""",
                                (company_id, lead.get("contact") or "", lead.get("role") or "", lead.get("email") or "",
                                 discovery.role_rank(lead.get("role"), lead.get("size") or 0),
                                 lead.get("contact_source"), lead.get("contact_confidence"))).lastrowid
    return company_id, contact_id


def import_leads(leads):
    """Copy researched leads into the workspace. Qualified leads become drafts awaiting review."""
    added = 0
    with discovery.connect() as db:
        reviews = _reviews(db)
        for lead in leads:
            if not _key(lead) or db.execute("SELECT 1 FROM companies WHERE key=?", (_key(lead),)).fetchone():
                continue
            status = {"qualified": "pending", "dropped": "dropped"}.get(lead.get("status"), "flagged")
            lead_id = lead.get("id") if db.execute("SELECT 1 FROM leads WHERE id=?", (lead.get("id"),)).fetchone() else None
            company_id, contact_id = _insert_company(db, lead, status, lead_id)
            body, guided = draft_for(lead, reviews)
            db.execute("INSERT INTO drafts (company_id, contact_id, body, status, guided_by, created) VALUES (?,?,?,?,?,?)",
                       (company_id, contact_id, body, "pending", json.dumps(guided), now()))
            added += 1
    return added


def decide(company_id, requested, text, reason):
    """Record a review. Approving changed text counts as an edit; edits and rejections need a reason.

    Returns (kind, draft_id). Raises ReviewError for anything the reviewer must fix.
    """
    if requested not in ("approved", "edited", "rejected"):
        raise ReviewError("Unknown decision.")
    body, why = (text or "").strip(), (reason or "").strip()
    with discovery.connect() as db:
        row = db.execute("""SELECT c.*, d.id AS draft_id, d.body AS draft, ct.role FROM companies c
                            JOIN drafts d ON d.id = (SELECT MAX(id) FROM drafts WHERE company_id = c.id)
                            LEFT JOIN contacts ct ON ct.id = d.contact_id
                            WHERE c.id = ?""", (company_id,)).fetchone()
        if not row or row["status"] != "pending":
            raise ReviewError("This draft is no longer awaiting review.")
        kind = requested
        if kind != "rejected" and not body:
            raise ReviewError("Enter a draft before approving.")
        if kind == "approved" and body != row["draft"].strip():
            kind = "edited"
        if kind == "edited" and body == row["draft"].strip():
            kind = "approved"
        if kind != "approved" and not why:
            raise ReviewError("Add a reason for the correction record.", "reason")
        final = "" if kind == "rejected" else body
        evidence = json.loads(row["research"] or "{}").get("evidence", "")
        stamp = now()
        db.execute("""INSERT INTO reviews (draft_id, company, segment, stage, role, evidence, decision, original, final,
                                           reason, disagreement, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (row["draft_id"], row["name"], row["segment"], row["stage"], row["role"] or "", evidence, kind,
                    row["draft"], final, why or "Approved as written.", disagreement(kind, row["draft"], final), stamp))
        db.execute("UPDATE drafts SET status=? WHERE id=?", (kind, row["draft_id"]))
        db.execute("UPDATE companies SET status=?, updated=? WHERE id=?",
                   ("rejected" if kind == "rejected" else "sent", stamp, company_id))
    return kind, row["draft_id"]


def import_legacy(workspace):
    """Copy the browser-stored workspace in, once. Does nothing if the database already has a workspace."""
    companies, logs = workspace.get("companies") or [], workspace.get("logs") or []
    with discovery.connect() as db:
        if db.execute("SELECT (SELECT COUNT(*) FROM companies) + (SELECT COUNT(*) FROM reviews)").fetchone()[0]:
            return {"imported": False, "companies": 0, "reviews": 0}
        unmatched = list(logs)
        review_count = 0
        for c in companies:
            if not _key(c) or db.execute("SELECT 1 FROM companies WHERE key=?", (_key(c),)).fetchone():
                continue
            status = c.get("status") if c.get("status") in ("pending", "flagged", "dropped", "sent", "rejected") else "flagged"
            company_id, contact_id = _insert_company(db, c, status)
            log = next((l for l in unmatched if l.get("company") == c.get("name")), None)
            draft_status = log["decision"] if log else "pending"
            draft_id = db.execute("""INSERT INTO drafts (company_id, contact_id, body, status, created)
                                     VALUES (?,?,?,?,?)""",
                                  (company_id, contact_id, (log or {}).get("original") or c.get("draft") or "",
                                   draft_status, (log or {}).get("date") or now())).lastrowid
            if log:
                unmatched.remove(log)
                _insert_review(db, log, draft_id)
                review_count += 1
        for log in unmatched:   # decisions on companies no longer in the workspace: keep the training data
            _insert_review(db, log, None)
            review_count += 1
    return {"imported": True, "companies": len(companies), "reviews": review_count}


def _insert_review(db, log, draft_id):
    decision = log.get("decision") if log.get("decision") in ("approved", "edited", "rejected") else "edited"
    original, final = log.get("original") or "", log.get("final") or ""
    db.execute("""INSERT INTO reviews (draft_id, company, segment, stage, role, evidence, decision, original, final,
                                       reason, disagreement, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
               (draft_id, log.get("company") or "Unknown", log.get("segment"), log.get("stage"), log.get("role") or "",
                log.get("evidence") or "", decision, original, final, log.get("reason") or "Approved as written.",
                disagreement(decision, original, final), log.get("date") or now()))
