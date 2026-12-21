"""Deterministic, zero-inference quality diagnostics for completed missions.

These checks measure trace integrity and process discipline, not whether an
LLM's reasoning is factually correct. They deliberately make no model calls.
"""
import re
from .evidence import audit_citation_evidence


_METRIC_TERMS = re.compile(r"\b(accuracy|precision|recall|f1|latency|throughput|success rate|error rate|improvement|reduction|performance|benchmark score)\b", re.I)
_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:\.\d+)?\s*(?:%|ms|milliseconds?|seconds?|s\b|x\b)?", re.I)
_QUALIFIERS = re.compile(r"\b(target|targeted|goal|proposed|hypothesized|hypothesis|estimate|estimated|projected|simulation|simulated|not measured|unverified|illustrative|example|aims? to|could|may|might)\b", re.I)


def audit_metric_claims(report):
    """Flag numeric performance claims stated as achieved without an uncertainty label."""
    final = report.get("final_summary", {})
    content = str(final.get("text", "")) if isinstance(final, dict) else ""
    flagged = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", content):
        if _METRIC_TERMS.search(sentence) and _NUMBER.search(sentence):
            if not _QUALIFIERS.search(sentence):
                flagged.append(sentence.strip()[:300])
    return {"passed": not flagged, "flagged_claims": flagged, "scope": "heuristic review; not semantic fact verification"}



_TRANSFER_REQUIRED_FIELDS = (
    "mechanism", "assumptions", "target_domain_constraints", "predicted_effect",
    "falsification_test", "failure_criteria", "prior_art_status", "evidence_refs", "confidence",
)


def audit_transfer_assessments(report):
    """Require complete, source-linked mechanistic tests for every transfer candidate."""
    candidates = report.get("research", {}).get("cross_field_candidates", [])
    if not candidates:
        return {"passed": True, "candidate_count": 0, "assessed_count": 0,
                "missing_or_incomplete": [], "scope": "no transfer candidates to assess"}
    assessments = []
    for message in report.get("conversation", []):
        values = message.get("transfer_assessments", [])
        if isinstance(values, list):
            assessments.extend(item for item in values if isinstance(item, dict))
    missing = []
    for candidate in candidates:
        key = (candidate.get("gap_id"), candidate.get("method_reference"))
        matches = [item for item in assessments
                   if (item.get("gap_id"), item.get("method_reference")) == key]
        complete = False
        absent = list(_TRANSFER_REQUIRED_FIELDS)
        for item in matches:
            absent = []
            for field in _TRANSFER_REQUIRED_FIELDS:
                value = item.get(field)
                valid = bool(value) if field not in {"assumptions", "target_domain_constraints", "evidence_refs"} else isinstance(value, list) and bool(value)
                if not valid:
                    absent.append(field)
            refs = set(item.get("evidence_refs", [])) if isinstance(item.get("evidence_refs"), list) else set()
            required_refs = {candidate.get("source_reference"), candidate.get("method_reference")} - {None, ""}
            if not required_refs.issubset(refs):
                absent.append("evidence_refs_must_include_source_and_method")
            if not absent:
                complete = True
                break
        if not complete:
            missing.append({"gap_id": key[0], "method_reference": key[1],
                            "missing_fields": absent if matches else ["structured_assessment_missing"]})
    return {"passed": not missing, "candidate_count": len(candidates),
            "assessed_count": len(candidates) - len(missing), "missing_or_incomplete": missing,
            "scope": "structural completeness and reference-presence check; not semantic mechanism verification"}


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
    urls = re.findall(r"https?://[^\s)\]>]+", content)
    unverified_urls = [url for url in urls if url.rstrip(".,)") not in known_urls]
    has_five_sigma = bool(re.search(r"five[- ]sigma|5\s*σ|5\s*sigma", content, re.I))
    has_loose_p = bool(re.search(r"p\s*(?:<|≤|less than)\s*0?\.0?1\b", content, re.I))
    sigma_mismatch = has_five_sigma and has_loose_p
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
    }


def evaluate_report(report):
    conversation = report.get("conversation", [])
    agent_messages = [
        item for item in conversation
        if item.get("from") not in ("",) and not str(item.get("from", "")).startswith("internet_tool:")
    ]
    agent_messages = [item for item in agent_messages if item.get("status") != "tool_result"]
    total_agents = len(agent_messages)
    protocol_valid = sum(bool(item.get("protocol_valid")) for item in agent_messages)
    agent_errors = sum(item.get("status") == "error" for item in agent_messages)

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

    checks = {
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
        "internet_tool_budget": {
            "passed": 0 <= tool_calls <= tool_limit,
            "calls_used": tool_calls,
            "limit": tool_limit,
        },
        "mission_call_budget": {
            "passed": call_limit == 0 or 0 <= calls_attempted <= call_limit,
            "calls_attempted": calls_attempted,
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
    evidence_audit = audit_citation_evidence(report)
    checks["citation_excerpt_verification"] = {
        "passed": evidence_audit["passed"],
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
