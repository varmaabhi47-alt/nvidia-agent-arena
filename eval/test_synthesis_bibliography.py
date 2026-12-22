"""Regression tests for synthesis audits."""
import unittest

from arena.evaluation import audit_metric_claims, audit_synthesis_claims


class SynthesisAuditTests(unittest.TestCase):
    def test_url_inside_verbatim_evidence_excerpt_is_not_bibliography(self):
        report = {
            "research": {"papers": [{"title": "Battery monitoring paper", "url": "https://doi.org/10.1234/example"}]},
            "internet_tools": {"calls_used": 1},
            "final_summary": {"text": 'Evidence [R1]: "Repository: https://github.com/example/project/tree/main/src"\n'},
        }
        audit = audit_synthesis_claims(report)
        self.assertTrue(audit["bibliography_passed"], audit["unverified_urls"])
        self.assertEqual(audit["unverified_urls"], [])

    def test_unverified_url_outside_evidence_excerpt_is_still_flagged(self):
        report = {
            "research": {"papers": [{"title": "Battery monitoring paper", "url": "https://doi.org/10.1234/example"}]},
            "internet_tools": {"calls_used": 1},
            "final_summary": {"text": "Bibliography: https://github.com/example/unverified"},
        }
        audit = audit_synthesis_claims(report)
        self.assertFalse(audit["bibliography_passed"])
        self.assertEqual(audit["unverified_urls"], ["https://github.com/example/unverified"])

    def test_success_criterion_is_not_a_measured_metric_claim(self):
        report = {"final_summary": {"text": "Success: demonstrate at least one viable cross-field transfer with falsifiable test and measurable improvement >20% earlier detection vs baseline."}}
        audit = audit_metric_claims(report)
        self.assertTrue(audit["passed"], audit["flagged_claims"])

    def test_actual_numeric_performance_claim_without_qualification_is_flagged(self):
        report = {"final_summary": {"text": "The method achieved 20% earlier detection and improved performance."}}
        audit = audit_metric_claims(report)
        self.assertFalse(audit["passed"])
        self.assertEqual(len(audit["flagged_claims"]), 1)


if __name__ == "__main__":
    unittest.main()
