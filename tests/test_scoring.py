"""Scoring: the model only reports facts with quotes; fixed rules in code award every point."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scoring  # noqa: E402

TODAY = "2026-12-22"
HOME = {"label": "Homepage (direct)", "url": "https://acme.com/",
        "text": "Acme is cloud software for finance teams at banks and insurers. "
                "Trusted by 400 enterprises worldwide."}
PRICING = {"label": "Pricing page (direct)", "url": "https://acme.com/pricing",
           "text": "Starter $49 a month. Enterprise plan: SAML single sign-on, SCIM and audit logs."}
TRUST = {"label": "Trust and security page (direct)", "url": "https://acme.com/trust",
         "text": "We encrypt all data at rest. We are working towards SOC 2 Type II this year."}
CAREERS = {"label": "Careers page (direct)", "url": "https://acme.com/careers",
           "text": "Open roles: Senior Backend Engineer; GRC Analyst; Account Executive."}
NEWS = {"label": "Funding news", "url": "https://news.example/acme",
        "text": "Published 2026-06-01. Acme raises $20M Series B to expand in Europe."}


class CodeFactTests(unittest.TestCase):
    def facts(self, docs, **research):
        base = {"docs": docs, "open_roles": None, "security_roles": None, "security_titles": []}
        return scoring.code_facts(docs, {**base, **research}, funding_doc=NEWS, today=TODAY)

    def test_enterprise_controls_on_the_pricing_page_are_read_by_code(self):
        fact = self.facts([HOME, PRICING])["enterprise_controls"]
        self.assertTrue(fact["value"])
        self.assertEqual((fact["by"], fact["url"]), ("code", PRICING["url"]))
        self.assertIn("SAML single sign-on", fact["quote"])

    def test_audit_preparation_is_read_by_code(self):
        fact = self.facts([HOME, TRUST])["audit_in_progress"]
        self.assertTrue(fact["value"])
        self.assertEqual(fact["quote"], "We are working towards SOC 2 Type II this year.")

    def test_compliance_job_titles_are_read_by_code(self):
        fact = self.facts([HOME, CAREERS])["compliance_hiring"]
        self.assertTrue(fact["value"])
        self.assertIn("GRC Analyst", fact["quote"])
        self.assertFalse(self.facts([HOME])["compliance_hiring"]["value"])

    def test_a_job_board_count_is_enough_for_compliance_hiring_and_open_roles(self):
        facts = self.facts([HOME], open_roles=12, security_roles=1, security_titles=["Security Engineer"])
        self.assertTrue(facts["compliance_hiring"]["value"])
        self.assertEqual(facts["open_roles"]["value"], 12)

    def test_months_since_funding_come_from_the_article_date(self):
        self.assertEqual(self.facts([HOME])["months_since_funding"]["value"], 6)
        undated = scoring.code_facts([HOME], {"docs": [HOME]}, funding_doc=None, today=TODAY)
        self.assertIsNone(undated["months_since_funding"]["value"])

    def test_regulated_sector_is_read_by_code(self):
        fact = self.facts([HOME])["regulated_sector"]
        self.assertTrue(fact["value"])
        self.assertIn("banks and insurers", fact["quote"])

    def test_trust_page_read_without_a_certification(self):
        self.assertTrue(self.facts([HOME, TRUST])["trust_page_read"]["value"])
        self.assertFalse(self.facts([HOME])["trust_page_read"]["value"])


class ModelFactTests(unittest.TestCase):
    def test_a_model_fact_counts_only_with_a_quote_found_in_its_source(self):
        sources = [HOME]
        result = {"enterprise_customers": {"value": True, "source_index": 0, "quote": "Trusted by 400 enterprises worldwide"},
                  "personal_data": {"value": True, "source_index": 0, "quote": "Handles payroll data for millions"},
                  "saas": {"value": True, "source_index": 5, "quote": "Acme is cloud software for finance teams"}}
        facts = scoring.model_facts(result, sources)
        self.assertTrue(facts["enterprise_customers"]["value"])
        self.assertEqual(facts["enterprise_customers"]["by"], "model")
        self.assertFalse(facts["personal_data"]["value"])          # invented quote
        self.assertTrue(facts["saas"]["value"])                     # miscounted index, quote found elsewhere
        self.assertFalse(facts["audit_in_progress"]["value"])       # not reported


    def test_the_prompt_says_what_counts_for_each_model_fact(self):
        prompt = scoring.model_prompt()
        for name in scoring.MODEL_FACTS:
            self.assertIn(f"- {name}:", prompt)
        self.assertIn("platform", prompt)                 # saas: what software looks like on a page
        self.assertIn("trusted by", prompt.lower())        # enterprise customers: named or counted customers
        self.assertIn("Read every source", prompt)

class ScoreTests(unittest.TestCase):
    def all_facts(self, **overrides):
        facts = {name: {"value": False, "quote": "", "url": "", "by": "code"} for name in scoring.FACTS}
        facts["months_since_funding"]["value"] = None
        facts["open_roles"]["value"] = None
        for name, value in overrides.items():
            facts[name] = {"value": value, "quote": f"quote for {name}", "url": "https://acme.com/", "by": "code"}
        return facts

    def test_the_table_has_six_signals_worth_100(self):
        self.assertEqual([s for s, _ in scoring.SIGNALS],
                         ["Enterprise buyer pressure", "Active compliance intent", "Growth momentum",
                          "Certification gap", "Security-sensitive buyers", "Cloud-native stack"])
        self.assertEqual(sum(m for _, m in scoring.SIGNALS), 100)
        for signal, maximum in scoring.SIGNALS:      # every signal's maximum is reachable
            self.assertGreaterEqual(sum(rule[1] for rule in scoring.RULES[signal]), maximum)

    def test_points_add_up_from_facts_and_never_pass_a_signal_maximum(self):
        facts = self.all_facts(enterprise_customers=True, enterprise_controls=True, compliance_hiring=True,
                               audit_in_progress=True, months_since_funding=6, open_roles=12,
                               trust_page_read=True, regulated_sector=True, personal_data=True, saas=True)
        points, evidence = scoring.score(facts)
        self.assertEqual(points, [25, 25, 15, 15, 10, 10])
        sector = [e for e in evidence if e["signal"] == "Security-sensitive buyers"]
        self.assertEqual(sum(e["points"] for e in sector), 10)       # capped: sector and personal data
        for item in evidence:
            self.assertTrue(item["rule"] and item["fact"] and item["by"] in ("code", "model"))

    def test_nothing_found_scores_zero(self):
        points, evidence = scoring.score(self.all_facts())
        self.assertEqual((points, evidence), ([0] * 6, []))

    def test_older_funding_earns_less_and_unknown_earns_nothing(self):
        self.assertEqual(scoring.score(self.all_facts(months_since_funding=15))[0][2], 5)
        self.assertEqual(scoring.score(self.all_facts(months_since_funding=30))[0][2], 0)

    def test_certification_gap_without_a_trust_page_gets_partial_points(self):
        self.assertEqual(scoring.score(self.all_facts(pages_read=True))[0][3], 7)
        self.assertEqual(scoring.score(self.all_facts(pages_read=True, trust_page_read=True))[0][3], 15)

    def test_same_facts_always_give_the_same_score(self):
        facts = self.all_facts(enterprise_customers=True, saas=True, months_since_funding=3)
        self.assertEqual(scoring.score(facts), scoring.score(facts))

    def test_bands(self):
        self.assertEqual([scoring.band(s) for s in (70, 69, 40, 39)], ["qualify", "review", "review", "drop"])


if __name__ == "__main__":
    unittest.main()
