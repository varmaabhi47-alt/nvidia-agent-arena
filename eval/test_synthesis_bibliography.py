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


class ResearchGapExtractionTests(unittest.TestCase):
    def test_full_text_limitations_are_extracted_when_abstract_has_none(self):
        from arena.research import extract_research_gaps
        papers = [{"reference": "R7", "title": "Battery monitoring under variable operating conditions",
                   "abstract": "We study acoustic emission and battery health monitoring.",
                   "full_text": "The method is evaluated on one cell configuration. It has not been validated across chemistries or operating regimes.",
                   "full_text_status": "fetched"}]
        gaps = extract_research_gaps(papers)
        self.assertTrue(gaps)
        self.assertEqual(gaps[0]["source_reference"], "R7")
        self.assertEqual(gaps[0]["evidence_level"], "open_access_full_text")
        self.assertIn("not been validated", gaps[0]["statement"].lower())

    def test_abstract_fallback_remains_available(self):
        from arena.research import extract_research_gaps
        papers = [{"reference": "R2", "title": "Acoustic battery monitoring",
                   "abstract": "However, this method does not address thermal effects during long-term battery cycling and pack-level degradation."}]
        gaps = extract_research_gaps(papers)
        self.assertTrue(gaps)
        self.assertEqual(gaps[0]["evidence_level"], "abstract_only")

    def test_real_paper_limitation_in_abstract_is_extracted(self):
        # Verbatim limitation statement from the R2 paper abstract in live run #628.
        from arena.research import extract_research_gaps
        statement = "The paper presents the empirical behavior of the method on this dataset without claiming generalization across chemistries or operating regimes."
        gaps = extract_research_gaps([{"reference": "R2", "title": "DSFB battery health monitoring", "abstract": statement}])
        self.assertTrue(gaps, "real limitation passage should produce a gap")
        self.assertEqual(gaps[0]["source_reference"], "R2")
        self.assertIn("without claiming generalization", gaps[0]["statement"].lower())

    def test_full_text_sentence_splitting_finds_late_limitation_after_long_front_matter(self):
        from arena.research import extract_research_gaps
        front_matter = ("Title authors abstract introduction methods results. " * 500)
        limitation = "The evaluation remains limited to a single cell configuration and has not been validated across chemistries or operating regimes."
        gaps = extract_research_gaps([{"reference": "R2", "title": "Battery health monitoring", "full_text": front_matter + limitation}])
        self.assertTrue(gaps)
        self.assertIn("single cell configuration", gaps[0]["statement"].lower())

    def test_deduplicated_followup_papers_keep_correct_reference_mapping(self):
        from arena.research import deduplicate_papers
        primary = [
            {"title": "Primary paper", "doi": "10.1234/primary", "reference": "R1"},
            {"title": "Shared follow-up paper", "doi": "10.1234/shared", "reference": "R2"},
        ]
        followups = [
            {"title": "Shared follow-up paper", "doi": "10.1234/shared",
             "research_role": "gap_followup_candidate"},
            {"title": "Distinct method paper", "doi": "10.1234/method",
             "research_role": "gap_followup_candidate"},
        ]
        merged = deduplicate_papers(primary + followups)
        for index, paper in enumerate(merged, 1):
            paper["reference"] = f"R{index}"
        surviving_followups = [
            paper for paper in merged
            if paper.get("research_role") == "gap_followup_candidate"
        ]
        self.assertEqual([p["title"] for p in surviving_followups], ["Distinct method paper"])
        self.assertEqual(surviving_followups[0]["reference"], "R3")

    def test_quality_gate_fails_when_sources_exist_but_discovery_is_empty(self):
        from arena.evaluation import evaluate_report
        report = {"research": {"papers": [{"title": "Relevant paper", "url": "https://doi.org/10.1234/test", "abstract": "Battery acoustic emission monitoring and failure detection.", "search_relevance_score": 0.8, "search_relevance_terms": ["battery", "acoustic", "monitoring"]}], "research_gaps": [], "cross_field_candidates": []}, "conversation": [], "task_board": [], "internet_tools": {}, "limits": {}, "final_summary": {"status": "ok", "text": ""}}
        diagnostics = evaluate_report(report)
        gate = diagnostics["checks"]["research_discovery_quality_gate"]
        self.assertFalse(gate["passed"])
        self.assertIn("no explicit research gaps", gate["reason"].lower())

    def test_quality_gate_rejects_raw_candidates_without_validated_packets(self):
        from arena.evaluation import evaluate_report
        paper = {"title": "Relevant paper", "url": "https://doi.org/10.1234/test",
                 "abstract": "Battery acoustic emission monitoring and failure detection.",
                 "search_relevance_score": 0.8,
                 "search_relevance_terms": ["battery", "acoustic", "monitoring"]}
        report = {"research": {"papers": [paper], "research_gaps": [
                    {"gap_id": "G1", "statement": "A limitation remains unclear across operating regimes."}],
                   "cross_field_candidates": [{"gap_id": "G1", "method_reference": "R2"}],
                   "candidate_packets": [], "candidate_packet_gate": {"status": "blocked_no_valid_candidate_packets"}},
                  "conversation": [], "task_board": [], "internet_tools": {}, "limits": {},
                  "final_summary": {"status": "ok", "text": ""}}
        gate = evaluate_report(report)["checks"]["research_discovery_quality_gate"]
        self.assertFalse(gate["passed"])
        self.assertEqual(gate["raw_cross_field_candidate_count"], 1)
        self.assertEqual(gate["validated_candidate_packet_count"], 0)


if __name__ == "__main__":
    unittest.main()
