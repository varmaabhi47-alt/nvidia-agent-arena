"""Deterministic, zero-inference quality diagnostics for completed missions.

These checks measure trace integrity and process discipline, not whether an
LLM's reasoning is factually correct. They deliberately make no model calls.
"""
import re
from .evidence import audit_citation_evidence
from .contracts import merge_assessment_contributions


_METRIC_TERMS = re.compile(r"\b(accuracy|precision|recall|f1|latency|throughput|success rate|error rate|improvement|reduction|performance|benchmark score)\b", re.I)
_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?\s*(?:%|ms|milliseconds?|seconds?|s\b|x\b)?", re.I)
_QUALIFIERS = re.compile(r"\b(target|targeted|goal|proposed|hypothesized|hypothesis|estimate|estimated|projected|simulation|simulated|not measured|unverified|illustrative|example|e\.g\.|for example|such as|success criteria|acceptance criteria|requirement|target value|threshold|aims? to|could|may|might)\b", re.I)


def audit_metric_claims(report):
    """Flag numeric performance outcomes, not goals or requested acceptance criteria."""
    final = report.get("final_summary", {})
    content = str(final.get("text", "")) if isinstance(final, dict) else ""
    flagged = []
    requirement_prefix = re.compile(
        r"^\s*(?:success(?: criteria)?|acceptance criteria|mission objective|objective|requirement|constraints?)\s*:",
        re.I,
    )
    directive = re.compile(
        r"\b(?:demonstrate|achieve|show|establish|target|require|must|should|aim(?:s)? for)\b",
        re.I,
    )
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", content):
        stripped = sentence.strip()
        # Targets and imperative acceptance criteria are not achieved-result claims.
        if requirement_prefix.match(stripped):
            continue
        if re.match(r'^(?:Evidence\s+\[R\d+\]|Constraints?\s*=|Acceptance criteria\s*:)', stripped, re.I):
            continue
        if _METRIC_TERMS.search(sentence) and _NUMBER.search(sentence):
            if not _QUALIFIERS.search(sentence) and not directive.search(sentence):
                flagged.append(stripped[:300])
    return {"passed": not flagged, "flagged_claims": flagged, "scope": "heuristic review; not semantic fact verification"}



_TRANSFER_REQUIRED_FIELDS = (
    "mechanism", "assumptions", "variables", "governing_equations", "derivation_steps", "dimensional_consistency", "boundary_conditions", "target_domain_constraints", "predicted_effect",
    "falsification_test", "failure_criteria", "prior_art_status", "evidence_refs", "confidence",
)


def audit_transfer_assessments(report):
    """Require all three independent roles; explicit evidence limits remain unvalidated."""
    research = report.get("research", {})
    # If the deterministic packet gate ran, only packets that passed it create
    # assessor obligations. Legacy reports without that field retain old behavior.
    candidates = research.get("candidate_packets", research.get("cross_field_candidates", []))
    if not candidates:
        return {"passed": True, "candidate_count": 0, "assessed_count": 0,
                "missing_or_incomplete": [], "insufficient_evidence": [],
                "scope": "no transfer candidates to assess"}
    completed = merge_assessment_contributions(report.get("conversation", []))
    missing, insufficient = [], []
    for candidate in candidates:
        key = (candidate.get("gap_id"), candidate.get("method_reference"))
        matches = [item for item in completed
                   if (item.get("gap_id"), item.get("method_reference")) == key]
        if not matches:
            missing.append({"gap_id": key[0], "method_reference": key[1],
                            "missing_fields": ["structured_assessment_missing"],
                            "missing_roles": ["mechanism_engineer", "first_principles_engineer", "verification_engineer"]})
            continue
        item = matches[0]
        if not item.get("complete"):
            missing.append({"gap_id": key[0], "method_reference": key[1],
                            "missing_fields": item.get("missing_fields", []),
                            "missing_roles": item.get("missing_roles", [])})
        elif item.get("assessment_state") == "insufficient_evidence":
            insufficient.append({"gap_id": key[0], "method_reference": key[1],
                                 "limitation_fields": item.get("limitation_fields", [])})
    return {
        "passed": not missing,
        "candidate_count": len(candidates),
        "assessed_count": len(candidates) - len(missing),
        "missing_or_incomplete": missing,
        "insufficient_evidence": insufficient,
        "scope": "all three role-scoped contributions are required; insufficient-evidence assessments are complete work but remain unvalidated; equations are not machine-proved",
    }


def audit_synthesis_claims(report):
    """Flag unsupported author-year references, ungrounded URLs, and a known sigma/p-value error."""
    final = report.get("final_summary", {})
    content = str(final.get("text", "")) if isinstance(final, dict) else ""
    papers = report.get("research", {}).get("papers", [])
    known_author_year = {
        (str(author).casefold(), str(paper.get("year")))
        for paper in papers for author in (paper.get("authors") or [])
        if author and paper.get("year")
    }
    named = re.findall(
        r"\b([A-Z][A-Za-z'’-]+(?:\s+[A-Z][A-Za-z'’-]+){0,2}(?:\s+et\s+al\.)?)\s*\(\s*((?:19|20)\d{2})\s*\)",
        content
    )
    unverified = [
        f"{author} ({year})" for author, year in named
        if (author.casefold(), year) not in known_author_year
        and not (author.casefold().endswith(" et al.") and
                 (author.casefold()[:-7], year) in known_author_year)
    ]
    known_urls = {str(p.get("url", "")).rstrip(".,)") for p in papers if p.get("url")}
    # URLs inside verbatim source excerpts are evidence payload, not bibliography entries.
    # Keep auditing ordinary synthesis/bibliography URLs while excluding quoted evidence.
    bibliography_text = re.sub(
        r'Evidence\s+\[R\d+\]:\s*".*?"',
        "",
        content,
        flags=re.I | re.S,
    )
    urls = re.findall(r"https?://[^\s)\]>]+", bibliography_text)
    unverified_urls = [url for url in urls if url.rstrip(".,)") not in known_urls]
    has_five_sigma = bool(re.search(r"five[- ]sigma|5\s*σ|5\s*sigma", content, re.I))
    has_three_sigma = bool(re.search(r"three[- ]sigma|3\s*σ|3\s*sigma", content, re.I))
    has_loose_p = bool(re.search(r"p\s*(?:<|≤|less than)\s*0?\.0?1\b", content, re.I))
    equivalence_language = bool(re.search(r"equivalent|corresponds? to|same as|equals?|i\.e\.", content, re.I))
    sigma_mismatch = (has_five_sigma and has_loose_p) or (has_three_sigma and has_loose_p and equivalence_language)

    scientific_flags = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", content):
        if re.search(r"born(?:'s)?[- ]rule", sentence, re.I) and re.search(r"50\s*%|0\.5\b", sentence) and not re.search(r"not (?:automatically )?(?:assumed|necessarily)|is not 50", sentence, re.I):
            scientific_flags.append({"type": "unjustified_born_rule_half_probability", "claim": sentence.strip()[:260]})
        if re.search(r"attenuat(?:ed|ing) laser", sentence, re.I) and re.search(r"single[- ]photon source", sentence, re.I) and not re.search(r"not (?:a )?(?:deterministic )?single[- ]photon", sentence, re.I):
            scientific_flags.append({"type": "attenuated_laser_mislabeled_as_single_photon_source", "claim": sentence.strip()[:260]})
        if re.search(r"observer[- ]specific", sentence, re.I) and re.search(r"non[- ]?replic|not reproducible", sentence, re.I):
            scientific_flags.append({"type": "unsupported_observer_specific_nonreplicability", "claim": sentence.strip()[:260]})
        if re.search(r"\bN\s*[≈~=]\s*\d+", sentence) and re.search(r"\b(?:sigma|significance|p\s*[<≤])", sentence, re.I) and not re.search(r"power analysis|statistical power|sample-size calculation", sentence, re.I):
            scientific_flags.append({"type": "sample_size_without_power_analysis", "claim": sentence.strip()[:260]})
    tool_calls = int(report.get("internet_tools", {}).get("calls_used", 0) or 0)
    unsupported_search_claim = tool_calls == 0 and bool(re.search(
        r"\b(?:we|agents?)\s+(?:searched|search|queried)|targeted\s+(?:web|arxiv|semantic scholar).*search|searches?\s+(?:were|was)\s+performed",
        content, re.I
    ))
    return {
        "bibliography_passed": not unverified and not unverified_urls,
        "unverified_author_year_claims": unverified,
        "unverified_urls": unverified_urls,
        "statistical_threshold_passed": not sigma_mismatch,
        "five_sigma_and_p_below_0_01_conflated": sigma_mismatch,
        "internet_search_claim_passed": not unsupported_search_claim,
        "claims_live_search_without_tool_calls": unsupported_search_claim,
        "scientific_sanity_passed": not scientific_flags,
        "scientific_sanity_flags": scientific_flags,
    }


def evaluate_report(report):
    conversation = report.get("conversation", [])
    agent_messages = [
        item for item in conversation
        if item.get("from") not in ("",) and not str(item.get("from", "")).startswith("internet_tool:")
    ]
    agent_messages = [item for item in agent_messages if item.get("status") != "tool_result"]
    # Judge each agent by its latest terminal turn. A failed attempt that was
    # subsequently repaired remains visible in the transcript, but must not
    # count as a permanently failed agent or invalid final protocol.
    latest_by_agent = {}
    for item in agent_messages:
        latest_by_agent[str(item.get("from"))] = item
    terminal_agent_messages = list(latest_by_agent.values())
    total_agents = len(terminal_agent_messages)
    protocol_valid = sum(bool(item.get("protocol_valid")) for item in terminal_agent_messages)
    agent_errors = sum(item.get("status") != "ok" for item in terminal_agent_messages)

    papers = report.get("research", {}).get("papers", [])
    valid_refs = {f"R{i}" for i in range(1, len(papers) + 1)}
    cited_refs = set()
    invalid_refs = set()
    for item in agent_messages:
        for ref in re.findall(r"\[(R\d+)\]", str(item.get("text", ""))):
            cited_refs.add(ref)
            if ref not in valid_refs:
                invalid_refs.add(ref)

    tasks = report.get("task_board", [])
    malformed_tasks = [
        item.get("id", "unknown") for item in tasks
        if not item.get("owner") or not item.get("title")
        or not item.get("description") or not item.get("acceptance_criteria")
    ]
    completed_without_verification = [
        item.get("id", "unknown") for item in tasks
        if item.get("status") in {"completed", "done"}
        and item.get("verification_required", True)
    ]

    tool_report = report.get("internet_tools", {})
    tool_calls = int(tool_report.get("calls_used", 0) or 0)
    tool_limit = int(tool_report.get("max_calls", 12) or 12)
    call_limit = int(report.get("limits", {}).get("max_calls", 0) or 0)
    calls_attempted = int(report.get("calls_attempted", 0) or 0)
    transport_attempted = int(report.get("inference_metrics", {}).get("requests_attempted", calls_attempted) or 0)
    call_accounting_matches = calls_attempted == transport_attempted

    source_acquisition = report.get("research", {}).get("mandatory_source_acquisition", {})
    acquired_tool_results = [
        item for item in tool_report.get("results", [])
        if item.get("agent") == "research_acquisition_gate"
        and item.get("tool") == "search_scholarly_papers"
        and isinstance(item.get("result"), dict)
        and bool(item.get("result", {}).get("papers") or item.get("result", {}).get("results"))
    ]
    indexed_sources = [
        item for item in papers
        if item.get("title") and item.get("url")
        and (item.get("abstract") or item.get("open_access_pdf_url"))
        and (
            float(item.get("search_relevance_score", 0) or 0) >= 0.12
            or len(item.get("search_relevance_terms", [])) >= 3
        )
    ]
    source_acquisition_passed = bool((acquired_tool_results or indexed_sources) and len(indexed_sources) >= 3)
    checks = {
        "research_source_acquisition": {
            "passed": source_acquisition_passed,
            "minimum_relevant_indexed_sources": 3,
            "mandatory_tool": source_acquisition.get("tool", "missing"),
            "tool_result_count": int(source_acquisition.get("result_count", 0) or 0),
            "indexed_source_count": len(indexed_sources),
            "error": source_acquisition.get("error"),
        },
        "agent_protocol_validity": {
            "passed": total_agents == 0 or protocol_valid == total_agents,
            "valid": protocol_valid,
            "total": total_agents,
        },
        "agent_execution": {
            "passed": agent_errors == 0,
            "errors": agent_errors,
            "total": total_agents,
        },
        "research_citation_integrity": {
            "passed": not invalid_refs,
            "cited_refs": sorted(cited_refs),
            "invalid_refs": sorted(invalid_refs),
            "available_references": len(valid_refs),
        },
        "task_package_integrity": {
            "passed": not malformed_tasks,
            "malformed_task_ids": malformed_tasks,
            "task_count": len(tasks),
        },
        "verification_discipline": {
            "passed": not completed_without_verification,
            "unverified_completion_claims": completed_without_verification,
        },
        "internet_tool_protocol": {
            "passed": sum(int(item.get("rejected_tool_calls", 0) or 0) for item in conversation) == 0,
            "rejected_calls": sum(int(item.get("rejected_tool_calls", 0) or 0) for item in conversation),
        },
        "internet_tool_budget": {
            "passed": 0 <= tool_calls <= tool_limit,
            "calls_used": tool_calls,
            "limit": tool_limit,
        },
        "mission_call_budget": {
            "passed": (call_limit == 0 or 0 <= calls_attempted <= call_limit) and call_accounting_matches,
            "calls_attempted": calls_attempted,
            "transport_requests_attempted": transport_attempted,
            "accounting_matches": call_accounting_matches,
            "limit": call_limit,
        },
        "final_summary": {
            "passed": report.get("final_summary", {}).get("status") == "ok",
            "status": report.get("final_summary", {}).get("status", "missing"),
        },
    }
    addressed = report.get("coordination", {}).get("directly_addressed", [])
    successful_agents = {
        str(item.get("from")) for item in conversation
        if item.get("status") == "ok" and item.get("from")
    }
    missing_agents = sorted(set(addressed) - successful_agents)
    checks["agent_participation"] = {
        "passed": not missing_agents,
        "addressed_agents": len(set(addressed)),
        "successful_agents": len(set(addressed) & successful_agents),
        "missing_or_failed_agents": missing_agents,
    }
    metric_audit = audit_metric_claims(report)
    checks["unverified_metric_claims"] = metric_audit
    transfer_audit = audit_transfer_assessments(report)
    checks["mechanism_transfer_completeness"] = {"passed": transfer_audit["passed"], "candidate_count": transfer_audit["candidate_count"], "assessed_count": transfer_audit["assessed_count"], "missing_or_incomplete": transfer_audit["missing_or_incomplete"]}
    research_data = report.get("research", {}) if isinstance(report.get("research", {}), dict) else {}
    research_gaps = research_data.get("research_gaps", [])
    cross_field_candidates = research_data.get("cross_field_candidates", [])
    candidate_packets = research_data.get("candidate_packets", [])
    # Raw lexical candidates are only leads. The discovery gate must count packets
    # that passed deterministic validation and can actually be assigned to assessors.
    packet_count = len(candidate_packets) if isinstance(candidate_packets, list) else 0
    # Research is the product's primary mission: absence of sources is a failure,
    # never a reason to skip the discovery gate (which previously passed vacuously).
    research_quality_required = True
    research_quality_passed = (
        source_acquisition_passed
        and isinstance(research_gaps, list) and len(research_gaps) > 0
        and packet_count > 0
    )
    checks["research_discovery_quality_gate"] = {
        "passed": research_quality_passed,
        "required_for_every_research_mission": research_quality_required,
        "indexed_source_count": len(indexed_sources),
        "research_gap_count": len(research_gaps) if isinstance(research_gaps, list) else 0,
        "raw_cross_field_candidate_count": len(cross_field_candidates) if isinstance(cross_field_candidates, list) else 0,
        "validated_candidate_packet_count": packet_count,
        "reason": None if research_quality_passed else (
            "Research source acquisition failed (fewer than three relevant indexed sources); no explicit research gaps or validated candidate packets can be established."
            if not source_acquisition_passed else
            "Indexed sources exist, but no explicit research gaps and validated candidate packets were produced."
        ),
    }
    evidence_audit = audit_citation_evidence(report)
    evidence_required = bool(report.get("research", {}).get("papers")) and any(
        item.get("status") == "ok" for item in agent_messages
    )
    final_text = str(report.get("final_summary", {}).get("text", ""))
    final_excerpt_count = sum(1 for item in evidence_audit.get("evidence_registry", [])
                              if item.get("author") == "integration_synthesizer")
    final_citations = bool(re.search(r"\[R\d+\]", final_text))
    checks["citation_excerpt_verification"] = {
        "passed": evidence_audit["passed"] and
                  (not evidence_required or evidence_audit["checked_excerpts"] > 0) and
                  (not evidence_required or final_excerpt_count > 0),
        "evidence_required_when_papers_available": evidence_required,
        "final_summary_citations_present": final_citations,
        "final_summary_verified_excerpts": final_excerpt_count,
        "checked_excerpts": evidence_audit["checked_excerpts"],
        "valid_excerpts": evidence_audit["valid_excerpts"],
        "missing_excerpts": evidence_audit["missing_excerpts"],
        "invalid_excerpts": evidence_audit["invalid_excerpts"],
    }
    synthesis_audit = audit_synthesis_claims(report)
    checks["synthesis_bibliography_grounding"] = {
        "passed": synthesis_audit["bibliography_passed"],
        "unverified_author_year_claims": synthesis_audit["unverified_author_year_claims"],
        "unverified_urls": synthesis_audit["unverified_urls"],
    }
    checks["statistical_threshold_consistency"] = {
        "passed": synthesis_audit["statistical_threshold_passed"],
        "five_sigma_and_p_below_0_01_conflated": synthesis_audit["five_sigma_and_p_below_0_01_conflated"],
    }
    checks["internet_search_claim_integrity"] = {
        "passed": synthesis_audit["internet_search_claim_passed"],
        "calls_used": int(report.get("internet_tools", {}).get("calls_used", 0) or 0),
        "claims_live_search_without_tool_calls": synthesis_audit["claims_live_search_without_tool_calls"],
    }
    checks["scientific_claim_sanity"] = {
        "passed": synthesis_audit["scientific_sanity_passed"],
        "flags": synthesis_audit["scientific_sanity_flags"],
    }
    failed = [name for name, result in checks.items() if not result["passed"]]
    return {
        "type": "deterministic_process_diagnostics",
        "not_a_semantic_accuracy_score": True,
        "checks": checks,
        "citation_evidence_audit": evidence_audit,
        "metric_claim_audit": metric_audit,
        "mechanism_transfer_audit": transfer_audit,
        "passed_checks": len(checks) - len(failed),
        "total_checks": len(checks),
        "failed_checks": failed,
        "agent_protocol_validity_rate": round(protocol_valid / total_agents, 3) if total_agents else None,
        "agent_error_rate": round(agent_errors / total_agents, 3) if total_agents else None,
    }


def enforce_evidence_first_summary(report):
    """Downgrade the final verdict when no final-synthesis excerpts are verified."""
    final = report.get("final_summary", {})
    if not isinstance(final, dict) or final.get("status") != "ok":
        return report
    papers = report.get("research", {}).get("papers", [])
    if not papers:
        final["evidence_verdict"] = "insufficient_retrieved_sources"
        return report
    audit = audit_citation_evidence(report)
    final_verified = [
        item for item in audit.get("evidence_registry", [])
        if item.get("author") == "integration_synthesizer" and item.get("verbatim_match")
    ]
    if not final_verified:
        final["evidence_verdict"] = "unverified_no_final_source_excerpts"
        final["claim_status"] = "hypothesis_only"
        text = str(final.get("text", ""))
        final["text"] = (
            "## UNVERIFIED — evidence gate not met\n\n"
            "No verbatim source excerpt from the retrieved literature was verified in the final synthesis. "
            "Do not treat any proposed transfer as promising, supported, or validated. "
            "The following material is retained only as an unverified lead for further investigation.\n\n"
            + text
        )
    else:
        final["evidence_verdict"] = "verbatim_provenance_present_semantics_unverified"
        final["claim_status"] = "hypothesis_only"
    return report
