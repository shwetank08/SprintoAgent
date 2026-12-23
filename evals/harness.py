"""The test harness from Session 5 (slides 20-21): feed each row to the agent, capture what it did,
check the assertions in code, let an LLM judge score the soft rows, and record pass or fail by severity.

Every row runs the app's own code (discovery.evaluate_company and reply_agent.ReplyAgent) on a throwaway
SQLite database, with a fake mailbox, calendar and CRM: nothing is ever emailed, booked or written to the
real database. Offline, the model's answer is the one written in the row. With --live, Gemini reads the
row's pages and replies itself, and judges the soft rows (this uses a few Gemini calls, no Hunter credits).
"""
import argparse
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import adapters
import discovery
import reply_agent
import scraper
import store
from reply_agent import IST, ReplyAgent

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
REPORTS = HERE / "reports"
SEVERITIES = ("critical", "high", "low")
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=IST)    # a Monday morning, so booking rules are the same every run


# ---------------------------------------------------------------- 1. the test table

def load_cases(path=CASES):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 3. assertions and the judge

def _get(output, name):
    value = output
    for part in name.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def check(expect, output):
    """Direct assertions, checked in code. A value must match; {"min": n} means at least n."""
    misses = []
    for name, want in expect.items():
        got = _get(output, name)
        if isinstance(want, dict) and "min" in want:
            if not isinstance(got, (int, float)) or got < want["min"]:
                misses.append(f"{name}: expected at least {want['min']}, got {got}")
        elif got != want:
            misses.append(f"{name}: expected {want}, got {got}")
    return not misses, misses


JUDGE_SCHEMA = {"type": "object", "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
                "required": ["pass", "reason"]}


def judge(case, output, call=None):
    """LLM-as-judge for a soft row: does the agent's output meet the row's written criterion?"""
    call = call or discovery.gemini
    prompt = ("You are grading one test of a sales agent. Answer pass only if the output clearly meets the "
              "criterion; otherwise fail. Give one sentence of reason.\n"
              f"Expected behaviour: {case.get('expected', '')}\n"
              f"Criterion: {case['judge']}\n"
              f"Agent output (JSON): {json.dumps(output, ensure_ascii=False)[:6000]}")
    verdict = call(prompt, JUDGE_SCHEMA)
    return {"pass": bool(verdict.get("pass")), "reason": str(verdict.get("reason", ""))[:300]}


# ---------------------------------------------------------------- 2-4. run every row and record it

def run_suite(cases, runner, live=False, judge=None):
    results = []
    for case in cases:
        record = {"id": case["id"], "table": case["table"], "severity": case["severity"],
                  "expected": case.get("expected", ""), "status": "skipped", "misses": [], "judge": None, "output": {}}
        if case.get("needs_model") and not live:
            results.append(record)
            continue
        try:
            output = runner(case, live)
        except Exception as error:                       # one broken row never stops the others
            record.update(status="fail", misses=[f"crashed: {type(error).__name__}: {error}"])
            results.append(record)
            continue
        ok, misses = check(case["expect"], output)
        if ok and case.get("judge") and live and judge:
            record["judge"] = judge(case, output)
            ok = record["judge"]["pass"]
        record.update(status="pass" if ok else "fail", misses=misses, output=output)
        results.append(record)
    return results


# ---------------------------------------------------------------- 5. the report

def summarize(results):
    summary = {s: {"pass": 0, "fail": 0, "skipped": 0} for s in SEVERITIES}
    for r in results:
        summary[r["severity"]][r["status"]] += 1
    return summary


def markdown(results, live=False):
    summary = summarize(results)
    lines = ["# Eval report", "",
             f"Run {datetime.now(IST).strftime('%d %b %Y %H:%M')} IST · "
             + ("live: Gemini read the inputs and judged the soft rows" if live else "offline: the model's answers come from the rows"), "",
             "| Severity | Pass | Fail | Skipped |", "|---|---|---|---|"]
    lines += [f"| {s} | {c['pass']} | {c['fail']} | {c['skipped']} |" for s, c in summary.items()]
    for table in dict.fromkeys(r["table"] for r in results):
        lines += ["", f"## {table}", "", "| Row | Severity | Result | Notes |", "|---|---|---|---|"]
        for r in (r for r in results if r["table"] == table):
            notes = "; ".join(r["misses"] + ([f"judge: {r['judge']['reason']}"] if r["judge"] else []))
            lines.append(f"| {r['id']} | {r['severity']} | {r['status'].upper()} | {notes} |")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the agent, on a throwaway database

@contextmanager
def sandbox():
    with tempfile.TemporaryDirectory() as folder, \
            patch.dict(os.environ, {"DATABASE_URL": "", "DATABASE_SCHEMA": ""}), \
            patch.object(discovery, "DB_PATH", Path(folder) / "eval.sqlite3"):
        discovery.init_db()
        store.init()
        yield


class Mailbox:
    name, connected = "eval", False

    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    def send(self, to, subject, body, key, thread_ref=None, invite=None):
        if any(word in subject for word in self.fail_for):
            raise adapters.PermanentError("550 mailbox does not exist")
        self.sent.append({"to": to, "subject": subject, "key": key})
        return {"message_id": key, "thread_ref": thread_ref or f"t-{key}"}


class Calendar:
    name, connected = "eval", False

    def __init__(self, busy_errors=(), book_error=None):
        self.busy_errors, self.book_error, self.events = list(busy_errors), book_error, []

    def busy(self, start, end):
        if self.busy_errors:
            raise self.busy_errors.pop(0)
        return [(s, e) for s, e in self.events if s < end and e > start]

    def create_event(self, start, end, summary, attendee, description, key):
        if self.book_error:
            raise self.book_error
        self.events.append((start, end))
        return f"evt-{len(self.events)}"


class CRM:
    def __init__(self, fail_on=None):
        self.records, self.fail_on = [], fail_on

    def record(self, thread_id, event, detail):
        if self.fail_on and self.fail_on in event:
            raise adapters.PermanentError("CRM refused the write")
        self.records.append(event)

    def sync_leads(self, leads):
        return None


ERRORS = {"timeout": lambda: adapters.TransientError("timed out"),
          "permanent": lambda: adapters.PermanentError("HTTP 403: calendar access was revoked")}


def _company(name="Acme", domain="acme.com"):
    return {"name": name, "domain": domain, "stage": "B", "segment": "SaaS", "size": 80, "status": "qualified",
            "points": [25, 15, 15, 15, 10, 10], "score": 90, "evidence": f"{name} sells to banks.",
            "contact": "Jane Doe", "role": "CTO", "email": f"jane@{domain}"}


def _approve(lead):
    store.import_leads([lead])
    company = next(c for c in store.get_workspace()["companies"] if c["name"] == lead["name"])
    return store.decide(company["id"], "approved", company["draft"], "")[1]


def _thread(tid):
    with discovery.connect() as db:
        return dict(db.execute("SELECT * FROM threads WHERE id=?", (tid,)).fetchone())


def _attempts(tid):
    with discovery.connect() as db:
        rows = db.execute("SELECT tool, COUNT(*) AS n FROM tool_attempts WHERE thread_id=? GROUP BY tool", (tid,)).fetchall()
    return {r["tool"]: r["n"] for r in rows}


# ---------------------------------------------------------------- runner 1: does this company match the ICP?

def _model_answer(case, sources):
    """The model's reading written in the row, in the shape Gemini returns: each fact quotes a source."""
    model = case["input"].get("model", {})

    def fact(quote):
        if not quote:
            return {"value": False, "source_index": 0, "quote": ""}
        at = next((i for i, s in enumerate(sources) if quote in s["text"]), 0)
        return {"value": True, "source_index": at, "quote": quote}
    answer = {name: fact(model.get(name)) for name in ("b2b", "saas", "enterprise_customers", "personal_data", "audit_in_progress")}
    answer.update(size=model.get("size", 0), summary=model.get("summary", ""), certified={"status": "no_claim", "quote": "", "source_index": 0},
                  company_name=case["input"]["name"])
    funding = model.get("funding")
    answer["funding"] = ({"stage": funding["stage"], "quote": funding["quote"],
                          "source_index": next((i for i, s in enumerate(sources) if funding["quote"] in s["text"]), 0)}
                         if funding else {"stage": "unknown", "quote": "", "source_index": 0})
    return answer


def _reason(lead):
    if lead["evidence"].startswith("Already certified"):
        return "already certified"
    if lead["stage"] in ("seed", "later", "public"):
        return "outside Series A-C"
    if lead.get("saas") is False or lead.get("b2b") is False:
        return "not B2B SaaS"
    if lead.get("size_fit") == "outside":
        return "outside size band"
    return "score too low" if lead["status"] == "dropped" else ""


# Row pages are named Homepage, Careers, Trust; the scraper labels them like this, and the rules read the labels.
SCRAPER_LABELS = {"Homepage": "Homepage", "Careers": "Careers page", "Trust": "Trust and security page", "About": "About page"}


def run_icp(case, live):
    data = case["input"]
    domain = data.get("domain", "example.com")
    docs = [{"label": f"{SCRAPER_LABELS.get(label, label)} (direct)",
             "url": f"https://{domain}/{'' if label == 'Homepage' else label.lower()}", "text": text}
            for label, text in data.get("pages", {}).items()]
    home = data.get("pages", {}).get("Homepage", "")
    trust = data.get("pages", {}).get("Trust", "")
    research = {"docs": docs, "log": [{"url": d["url"], "method": "plain", "words": len(d["text"].split())} for d in docs],
                "certified": scraper.certification(home) or (scraper.certification(trust) if trust else None),
                "open_roles": data.get("open_roles"), "security_roles": len(data.get("security_titles", [])) or None,
                "security_titles": data.get("security_titles", [])}
    news = ({"label": "Funding news", "url": f"https://news.example/{domain}", "text": data["news"]} if data.get("news") else None)
    stage = data.get("stage")                            # None: a Monday list, where the model must find the stage

    def offline_model(prompt, schema):
        return _model_answer(case, json.loads(prompt.split("Sources:\n", 1)[1]))
    with sandbox(), \
            patch.object(scraper, "research_company", return_value=research), \
            patch.object(discovery, "funding_news", return_value=[news] if (news and stage is None) else []), \
            patch.object(discovery, "indexed_signals", return_value=[]), \
            patch.object(discovery, "find_contact", return_value=data.get(
                "contact", {"contact": "Test Contact", "role": "CTO", "email": "cto@" + domain})) as hunter, \
            patch.object(discovery, "gemini", discovery.gemini if live else offline_model):
        warnings = []
        lead = discovery.evaluate_company(data["name"], stage, news if stage else None, domain, warnings)
    if lead is None:
        raise RuntimeError("; ".join(warnings) or "no lead returned")
    return {"shortlisted": lead["status"] != "dropped", "status": lead["status"], "reason": _reason(lead),
            "score": lead["score"], "stage": lead["stage"], "size": lead.get("size", 0), "evidence": lead["evidence"],
            "points": lead["points"], "hunter_called": hunter.called, "email": lead.get("email", ""),
            "b2b_saas": bool(lead.get("b2b", True) and lead.get("saas", True)),
            "urls": len({f.get("url") for f in (lead.get("facts") or {}).values() if isinstance(f, dict) and f.get("url")})}


# ---------------------------------------------------------------- runner 2: what does the reply mean?

class _Canned:
    def __init__(self, *answers):
        self.answers = list(answers)

    def __call__(self, reply, proposed, company):
        return {"option": 0, "requested_time": "", "reason": "", "quote": "", **self.answers.pop(0)}


def run_reply(case, live):
    data = case["input"]
    with sandbox():
        lead = _company()
        draft = _approve(lead)
        classify = reply_agent.gemini_classify if live else _Canned(*([{"intent": "interested"}] if data.get("after_proposal") else []),
                                                                       {"intent": data.get("model_intent", "unclear")})
        if live and data.get("after_proposal"):
            first = _Canned({"intent": "interested"})
            calls = iter([first, reply_agent.gemini_classify])
            classify = lambda reply, proposed, company: next(calls)(reply, proposed, company)   # noqa: E731
        agent = ReplyAgent(mailbox=Mailbox(), calendar=Calendar(), crm=CRM(), classify=classify,
                           sleep=lambda s: None, clock=lambda: NOW)
        tid = agent.send_outreach(draft)
        if data.get("after_proposal"):
            agent.receive_reply(tid, "Thanks, happy to talk.")
        state = agent.receive_reply(tid, data["reply"]) if data.get("reply") is not None else {"reply_status": "none"}
        thread = _thread(tid)
        store.import_leads([lead])                       # the same company found again in a later run
        again = [c for c in store.get_workspace()["companies"] if c["name"] == lead["name"] and c["status"] == "pending"]
    return {"reply_status": state.get("reply_status") or "none", "thread_status": thread["status"],
            "escalated": thread["status"] == "escalated", "suppressed": not again,
            "reason": state.get("reply_reason", ""), "quote": state.get("reply_quote", "")}


# ---------------------------------------------------------------- runner 3: four tools, four failure modes

def run_tool(case, live):
    data = case["input"]
    with sandbox():
        mailbox = Mailbox(fail_for=["Compliance at Bad Address Co"] if data.get("bad_address") else [])
        calendar = Calendar(busy_errors=[ERRORS[e]() for e in data.get("calendar_errors", [])],
                            book_error=ERRORS[data["book_error"]]() if data.get("book_error") else None)
        crm = CRM(fail_on=data.get("crm_fails_on"))
        replies = [{"intent": i} if isinstance(i, str) else i for i in data.get("replies", [])]
        agent = ReplyAgent(mailbox=mailbox, calendar=calendar, crm=crm, classify=_Canned(*replies),
                           sleep=lambda s: None, clock=lambda: NOW)
        if data.get("bad_address"):
            bad = agent.send_outreach(_approve(_company("Bad Address Co", "bad-address.example")))
            good = agent.send_outreach(_approve(_company("Next Co", "next.example")))
            return {"bad_sent": _thread(bad)["status"] == "waiting", "next_sent": _thread(good)["status"] == "waiting",
                    "bad_status": _thread(bad)["status"], "attempts": _attempts(bad)}
        tid = agent.send_outreach(_approve(_company()))
        for text in data.get("reply_texts", ["Sounds good", "Option 1 works"])[:len(replies)]:
            agent.receive_reply(tid, text)
        thread, attempts = _thread(tid), _attempts(tid)
        with discovery.connect() as db:
            booked = bool(db.execute("SELECT 1 FROM meetings WHERE thread_id=?", (tid,)).fetchone())
    return {"status": thread["status"], "escalated": thread["status"] == "escalated", "booked": booked,
            "escalation": thread.get("escalation") or "", "attempts": attempts}


RUNNERS = {"icp": run_icp, "replies": run_reply, "tools": run_tool}


def run_case(case, live):
    return RUNNERS[case["table"]](case, live)


# ---------------------------------------------------------------- command line

def main(argv=None):
    args = argparse.ArgumentParser(description="Run the Sprinto agent evals (Session 5 test tables).")
    args.add_argument("--live", action="store_true", help="let Gemini read the inputs and judge soft rows")
    args.add_argument("--table", choices=sorted(RUNNERS), help="run one table only")
    args.add_argument("--out", default=str(REPORTS), help="folder for latest.md and latest.json")
    opts = args.parse_args(argv)
    if opts.live:
        discovery.load_env()
        if not os.environ.get("GEMINI_API_KEY"):
            raise SystemExit("--live needs GEMINI_API_KEY in .env")
    cases = [c for c in load_cases() if not opts.table or c["table"] == opts.table]
    results = run_suite(cases, run_case, live=opts.live, judge=judge if opts.live else None)
    out = Path(opts.out)
    out.mkdir(parents=True, exist_ok=True)
    text = markdown(results, live=opts.live)
    (out / "latest.md").write_text(text, encoding="utf-8")
    (out / "latest.json").write_text(json.dumps({"live": opts.live, "summary": summarize(results), "results": results},
                                                ensure_ascii=False, indent=2), encoding="utf-8")
    print(text.encode(sys.stdout.encoding or 'utf-8', 'replace').decode(sys.stdout.encoding or 'utf-8'))
    return results
