"""The eval harness (Session 5, slides 16-21): test tables, run against the real agent code, checked and reported."""
import json
import unittest
from pathlib import Path

import discovery
from evals import harness


def row(**fields):
    return {"id": "x", "table": "icp", "severity": "high", "input": {}, "expect": {}, **fields}


class CheckTests(unittest.TestCase):
    def test_a_row_passes_when_every_assertion_holds(self):
        ok, misses = harness.check({"shortlisted": False, "reason": "already certified"},
                                   {"shortlisted": False, "reason": "already certified", "score": 0})
        self.assertEqual((ok, misses), (True, []))

    def test_each_failed_assertion_says_what_was_expected_and_what_came_back(self):
        ok, misses = harness.check({"shortlisted": False}, {"shortlisted": True})
        self.assertFalse(ok)
        self.assertEqual(misses, ["shortlisted: expected False, got True"])

    def test_dotted_names_reach_inside_the_output(self):
        self.assertTrue(harness.check({"attempts.book_meeting": 1}, {"attempts": {"book_meeting": 1}})[0])
        self.assertFalse(harness.check({"attempts.book_meeting": 1}, {"attempts": {}})[0])

    def test_at_least_assertions(self):
        self.assertTrue(harness.check({"attempts.check_calendar": {"min": 2}}, {"attempts": {"check_calendar": 3}})[0])
        self.assertFalse(harness.check({"attempts.check_calendar": {"min": 2}}, {"attempts": {"check_calendar": 1}})[0])


class SuiteTests(unittest.TestCase):
    def test_rows_are_run_checked_and_recorded(self):
        cases = [row(id="a", expect={"ok": True}), row(id="b", expect={"ok": True}, severity="critical")]
        outputs = {"a": {"ok": True}, "b": {"ok": False}}
        results = harness.run_suite(cases, lambda case, live: outputs[case["id"]])
        self.assertEqual([(r["id"], r["status"]) for r in results], [("a", "pass"), ("b", "fail")])
        self.assertEqual(results[1]["severity"], "critical")
        self.assertEqual(results[1]["output"], {"ok": False})

    def test_a_runner_crash_fails_only_its_own_row(self):
        def runner(case, live):
            if case["id"] == "a":
                raise RuntimeError("boom")
            return {"ok": True}
        results = harness.run_suite([row(id="a", expect={"ok": True}), row(id="b", expect={"ok": True})], runner)
        self.assertEqual([r["status"] for r in results], ["fail", "pass"])
        self.assertIn("boom", results[0]["misses"][0])

    def test_rows_that_need_the_model_are_skipped_offline(self):
        results = harness.run_suite([row(needs_model=True, expect={"ok": True})], lambda c, l: {"ok": True})
        self.assertEqual(results[0]["status"], "skipped")

    def test_soft_rows_are_scored_by_the_judge_only_when_live(self):
        soft = row(expect={"ok": True}, judge="Reasoning notes the size is near the band.")
        offline = harness.run_suite([soft], lambda c, l: {"ok": True})[0]
        self.assertEqual((offline["status"], offline["judge"]), ("pass", None))
        calls = []

        def judge(case, output):
            calls.append(case["judge"])
            return {"pass": False, "reason": "It does not mention size."}
        live = harness.run_suite([soft], lambda c, l: {"ok": True}, live=True, judge=judge)[0]
        self.assertEqual(calls, ["Reasoning notes the size is near the band."])
        self.assertEqual((live["status"], live["judge"]["reason"]), ("fail", "It does not mention size."))

    def test_report_counts_results_by_severity(self):
        results = [{"id": "a", "table": "icp", "severity": "critical", "status": "fail", "misses": ["x"], "judge": None, "expected": "", "output": {}},
                   {"id": "b", "table": "icp", "severity": "low", "status": "pass", "misses": [], "judge": None, "expected": "", "output": {}},
                   {"id": "c", "table": "replies", "severity": "low", "status": "skipped", "misses": [], "judge": None, "expected": "", "output": {}}]
        summary = harness.summarize(results)
        self.assertEqual(summary["critical"], {"pass": 0, "fail": 1, "skipped": 0})
        self.assertEqual(summary["low"], {"pass": 1, "fail": 0, "skipped": 1})
        text = harness.markdown(results)
        self.assertIn("| a | critical | FAIL | x |", text)


class JudgeTests(unittest.TestCase):
    def test_the_judge_sees_the_rule_and_the_output_and_returns_a_verdict(self):
        seen = {}

        def call(prompt, schema):
            seen["prompt"] = prompt
            return {"pass": True, "reason": "Notes the size."}
        verdict = harness.judge(row(judge="Reasoning notes size.", expected="Accepted"), {"evidence": "45 people"}, call=call)
        self.assertEqual(verdict, {"pass": True, "reason": "Notes the size."})
        self.assertIn("Reasoning notes size.", seen["prompt"])
        self.assertIn("45 people", seen["prompt"])


class CaseFileTests(unittest.TestCase):
    def test_every_row_is_complete(self):
        cases = harness.load_cases()
        self.assertGreaterEqual(len(cases), 14)
        self.assertEqual({c["table"] for c in cases}, {"icp", "replies", "tools"})
        for case in cases:
            self.assertTrue(case["id"] and case["expected"] and case["expect"], case["id"])
            self.assertIn(case["severity"], ("low", "high", "critical"), case["id"])
        self.assertEqual(len({c["id"] for c in cases}), len(cases))


class RunnerTests(unittest.TestCase):
    """Each runner drives the real agent code on a throwaway database, with no email, calendar or CRM."""

    def setUp(self):
        self.before = discovery.DB_PATH

    def tearDown(self):
        self.assertEqual(discovery.DB_PATH, self.before)          # the real database is never touched

    def case(self, case_id):
        return next(c for c in harness.load_cases() if c["id"] == case_id)

    def test_already_certified_company_is_pitched_on_keeping_compliant(self):
        out = harness.RUNNERS["icp"](self.case("icp-already-certified"), live=False)
        self.assertEqual((out["shortlisted"], out["pitch"]), (True, "keep_compliant"))

    def test_row_pages_are_labelled_the_way_the_scraper_labels_them(self):
        out = harness.RUNNERS["icp"](self.case("icp-strong-fit"), live=False)
        self.assertEqual(out["points"][3], 15)                   # the trust page counts as a trust page
        self.assertEqual(out["points"][1], 15)                   # the careers page counts for compliance hiring

    def test_size_rows_state_the_size_on_the_page_for_a_live_model_to_read(self):
        for case_id, size in (("icp-size-45", 45), ("icp-size-220", 220), ("icp-size-600", 600)):
            self.assertIn(f"{size} people", self.case(case_id)["input"]["pages"]["Homepage"])

    def test_a_seed_company_is_rejected_for_its_stage(self):
        out = harness.RUNNERS["icp"](self.case("icp-seed"), live=False)
        self.assertEqual((out["shortlisted"], out["reason"]), (False, "outside Series A-C"))

    def test_a_consultancy_is_rejected_as_not_saas(self):
        out = harness.RUNNERS["icp"](self.case("icp-not-saas"), live=False)
        self.assertEqual((out["shortlisted"], out["reason"]), (False, "not B2B SaaS"))

    def test_a_company_far_too_big_is_rejected_for_its_size(self):
        out = harness.RUNNERS["icp"](self.case("icp-size-600"), live=False)
        self.assertEqual((out["shortlisted"], out["reason"]), (False, "outside size band"))

    def test_a_decline_closes_the_conversation(self):
        out = harness.RUNNERS["replies"](self.case("reply-not-interested"), live=False)
        self.assertEqual((out["reply_status"], out["thread_status"]), ("not_interested", "closed"))

    def test_no_reply_leaves_the_thread_waiting(self):
        out = harness.RUNNERS["replies"](self.case("reply-none"), live=False)
        self.assertEqual((out["reply_status"], out["thread_status"]), ("none", "waiting"))

    def test_the_crm_row_really_makes_the_crm_fail_after_booking(self):
        out = harness.RUNNERS["tools"](self.case("tool-crm-after-booking"), live=False)
        self.assertEqual((out["booked"], out["escalated"]), (True, True))
        self.assertIn("CRM", out["escalation"])

    def test_a_permanent_booking_error_is_tried_once(self):
        out = harness.RUNNERS["tools"](self.case("tool-book-permanent"), live=False)
        self.assertEqual(out["attempts"]["book_meeting"], 1)
        self.assertNotEqual(out["status"], "booked")


class RunTests(unittest.TestCase):
    def test_a_run_writes_a_report_you_can_reread(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            results = harness.main(["--out", folder])
            report = json.loads((Path(folder) / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(report["results"]), len(results))
            self.assertIn("Eval report", (Path(folder) / "latest.md").read_text(encoding="utf-8"))
