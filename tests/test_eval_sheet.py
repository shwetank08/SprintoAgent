"""The spreadsheet eval suite: rows from Sprinto_Outreach_Agent_Eval_Suite.xlsx, run against the agent's own code."""
import tempfile
import unittest
from pathlib import Path

import discovery
from evals import sheet


def run(case_id):
    case = next(c for c in sheet.load_rows() if c["id"] == case_id)
    return sheet.RUNNERS[case["table"]](case, live=False)


class RowTests(unittest.TestCase):
    def test_rows_use_the_sheet_ids_and_severities(self):
        rows = sheet.load_rows()
        self.assertGreaterEqual(len(rows), 60)
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))
        for r in rows:
            self.assertRegex(r["id"], r"^(DP\d-[A-Z]{2}|BC8-TL|DM-DY|DRF-HL|POC-HT)-\d\d$")
            self.assertIn(r["severity"], ("critical", "high", "low"))
            self.assertIn(r["table"], sheet.RUNNERS)

    def test_rows_not_built_say_why(self):
        for reason in sheet.NOT_BUILT.values():
            self.assertTrue(reason)
        self.assertIn("DP6-RB-03", sheet.NOT_BUILT)
        ported = {r["id"] for r in sheet.load_rows()}
        self.assertFalse(ported & set(sheet.NOT_BUILT))


class FlowTests(unittest.TestCase):
    def test_an_interested_reply_gets_times_and_every_email_goes_to_the_demo_inbox(self):
        before = discovery.DB_PATH
        out = run("DP6-RB-01")
        self.assertEqual(discovery.DB_PATH, before)
        self.assertEqual(out["reply_status"], "interested")
        self.assertGreaterEqual(out["replies_sent"], 1)
        self.assertEqual(out["recipients"], ["info@dayoneconsulting.in"])

    def test_a_clear_no_ends_the_conversation_without_a_reply(self):
        out = run("DP6-RB-05")
        self.assertEqual((out["ended"], out["replies_sent"]), (True, 0))

    def test_proposed_times_never_overlap_a_busy_calendar(self):
        out = run("DP7-SB-02")
        self.assertTrue(out["proposed"])
        self.assertFalse(out["overlaps_busy"])

    def test_the_same_inbound_message_is_handled_once(self):
        self.assertEqual(run("BC8-TL-13")["replies_sent"], 1)

    def test_nothing_is_sent_before_approval(self):
        self.assertEqual(run("DRF-HL-12")["emails_sent"], 0)

    def test_the_edited_text_is_what_gets_sent(self):
        self.assertTrue(run("DRF-HL-11")["sent_edited_text"])


class IcpTests(unittest.TestCase):
    def test_a_series_c_company_inside_the_band_is_shortlisted(self):
        out = run("DP1-FS-06")
        self.assertEqual((out["shortlisted"], out["stage"]), (True, "C"))

    def test_a_certified_company_is_never_pitched_a_first_certificate(self):
        out = run("DP1-CT-02")
        self.assertEqual(out["pitch"], "keep_compliant")

    def test_a_dropped_company_spends_no_hunter_lookup(self):
        self.assertFalse(run("DP1-MC-02")["hunter_called"])


class WorkbookTests(unittest.TestCase):
    def test_results_are_written_into_a_copy_of_the_sheet(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "suite.xlsx"
            book = openpyxl.Workbook()
            master = book.active
            master.title = "Master Eval Suite"
            master.append(["title"])
            master.append(["subtitle"])
            master.append(["blank"])
            master.append(["Eval ID", "Stage", "DP", "Doc", "Cond", "Part", "Input", "Expected", "Assertion",
                           "Type", "Severity", "Hint", "Status", "Actual Output", "Failure Root Cause", "Notes"])
            master.append(["DP6-RB-01"] + [""] * 15)
            master.append(["DP6-RB-03"] + [""] * 15)
            master.append(["DP2-SS-01"] + [""] * 15)
            log = book.create_sheet("Harness Run Log")
            for _ in range(4):
                log.append([""])
            log.append(["Run ID"])
            book.save(source)
            results = [{"id": "DP6-RB-01", "severity": "low", "status": "pass", "misses": [], "judge": None,
                        "output": {"reply_status": "interested"}}]
            target = sheet.write_workbook(results, source, Path(folder) / "out.xlsx", live=False)
            rows = {r[0]: r for r in openpyxl.load_workbook(target)["Master Eval Suite"].iter_rows(min_row=5, values_only=True)}
            self.assertEqual(rows["DP6-RB-01"][12], "Pass")
            self.assertIn("interested", rows["DP6-RB-01"][13])
            self.assertEqual(rows["DP6-RB-03"][12], "Not built")
            self.assertTrue(rows["DP6-RB-03"][14])
            self.assertEqual(rows["DP2-SS-01"][12], "Not built")
            run_log = list(openpyxl.load_workbook(target)["Harness Run Log"].iter_rows(min_row=6, values_only=True))
            self.assertEqual(run_log[0][4], 1)                    # cases executed


if __name__ == "__main__":
    unittest.main()
