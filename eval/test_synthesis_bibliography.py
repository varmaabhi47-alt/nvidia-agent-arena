"""Regression tests for bibliography URL extraction."""
import unittest

from arena.evaluation import audit_synthesis_claims


class SynthesisBibliographyAuditTests(unittest.TestCase):
    def test_url_inside_verbatim_evidence_excerpt_is_not_bibliography(self):
        report = {
            "research": {"papers": [{"title": "Battery monitoring paper", "url": "https://doi.org/10.1234/example"}]},
            "internet_tools": {"calls_used": 1},
            "final_summary": {"text": (
                'Verified source excerpts\n'
                '**[R1] Battery monitoring paper** — open_access_full_text\n'
                'Evidence [R1]: "Repository: https://github.com/example/project/tree/main/src"\n'
            )},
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


if __name__ == "__main__":
    unittest.main()
