"""Deterministic, zero-inference diagnostics for trace integrity and evidence discipline."""
import re


def evaluate_report(report):
    conversation = report.get("conversation", [])
    agent_messages = [
        item for item in conversation
        if item.get("from") not in ("",)
        and not str(item.get("from", "")).startswith("internet_tool:")
        and item.get("status") != "tool_result"
    ]
    total_agents = len(agent_messages)
    protocol_valid = sum(bool(item.get("protocol_valid")) for item in agent_messages)
    agent_errors = sum(item.get("status") == "error" for item in agent_messages)

    papers = report.get("research", {}).get("papers", [])
    valid_refs = {f"R{i}" for i in range(1, len(papers) + 1)}
    cited_refs, invalid_refs = set(), set()
    for item in agent_messages:
        for ref in re.findall(r"\[(R\d+)\]", str(item.get("text", ""))):
            cited_refs.add(ref)
            if ref not in valid_refs:
                invalid_refs.add(ref)

    final_text = str(report.get("final_summary", {}).get("text", ""))
    for ref in re.findall(r"\[(R\d+)\]", final_text):
        cited_refs.add(ref)
        if ref not in valid_refs:
            invalid_refs.add(ref)

    known_author_year = {
        (str(author).casefold(), str(paper.get("year")))
        for paper in papers for author in (paper.get("authors") or [])
        if author and paper.get("year")
    }
    bibliography_claims = re.findall(
        r"\b([A-Z][A-Za-z'’-]+(?:\s+[A-Z][A-Za-z'’-]+){0,2}(?:\s+et\s+al\.)?)\s*\(\s*((?:19|20)\d{2})\s*\)",
        final_text
    )
    unverified_bibliography = [
        f"{name} ({year})" for name, year in bibliography_claims
        if (name.casefold(), year) not in known_author_year
        and not (name.casefold().endswith(" et al.") and
                 (name.casefold()[:-7], year) in known_author_year)
    ]
    known_urls = {str(p.get("url", "")).rstrip(".,)") for p in papers if p.get("url")}
    external_urls = re.findall(r"https?://[^\s)\]>]+", final_text)
    unverified_urls = [url for url in external_urls if url.rstrip(".,)") not in known_urls]

    has_five_sigma = bool(re.search(r"five[- ]sigma|5\s*σ|5\s*sigma", final_text, re.I))
    has_loose_p_threshold = bool(re.search(r"p\s*(?:<|≤|less than)\s*0?\.0?1\b", final_text, re.I))
    sigma_p_mismatch = has_five_sigma and has_loose_p_threshold

    tool_report = report.get("internet_tools", {})
    tool_calls = int(tool_report.get("calls_used", 0) or 0)
    tool_limit = int(tool_report.get("max_calls", 12) or 12)
    call_limit = int(report.get("limits", {}).get("max_calls", 0) or 0)
    calls_attempted = int(report.get("calls_attempted", report.get("inference_metrics", {}).get("requests_attempted", 0)) or 0)
    claims_live_search_without_calls = tool_calls == 0 and bool(re.search(
        r"\b(?:we|agents?)\s+(?:searched|search|queried)|targeted\s+(?:web|arxiv|semantic scholar).*search|searches?\s+(?:were|was)\s+performed",
        final_text, re.I
    ))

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

    checks = {
        "agent_protocol_validity": {
            "passed": total_agents == 0 or protocol_valid == total_agents,
            "valid": protocol_valid, "total": total_agents,
        },
        "agent_execution": {"passed": agent_errors == 0, "errors": agent_errors, "total": total_agents},
        "research_citation_integrity": {
            "passed": not invalid_refs, "cited_refs": sorted(cited_refs),
            "invalid_refs": sorted(invalid_refs), "available_references": len(valid_refs),
        },
        "synthesis_bibliography_grounding": {
            "passed": not unverified_bibliography and not unverified_urls,
            "unverified_author_year_claims": unverified_bibliography,
            "unverified_urls": unverified_urls,
        },
        "statistical_threshold_consistency": {
            "passed": not sigma_p_mismatch,
            "five_sigma_and_p_below_0_01_conflated": sigma_p_mismatch,
        },
        "internet_search_claim_integrity": {
            "passed": not claims_live_search_without_calls,
            "tool_calls_used": tool_calls,
            "claims_live_search_without_calls": claims_live_search_without_calls,
        },
        "task_package_integrity": {
            "passed": not malformed_tasks, "malformed_task_ids": malformed_tasks, "task_count": len(tasks),
        },
        "verification_discipline": {
            "passed": not completed_without_verification,
            "unverified_completion_claims": completed_without_verification,
        },
        "internet_tool_budget": {"passed": 0 <= tool_calls <= tool_limit, "calls_used": tool_calls, "limit": tool_limit},
        "mission_call_budget": {
            "passed": call_limit == 0 or 0 <= calls_attempted <= call_limit,
            "calls_attempted": calls_attempted, "limit": call_limit,
        },
        "final_summary": {
            "passed": report.get("final_summary", {}).get("status") == "ok",
            "status": report.get("final_summary", {}).get("status", "missing"),
        },
    }
    failed = [name for name, result in checks.items() if not result["passed"]]
    return {
        "type": "deterministic_process_diagnostics",
        "not_a_semantic_accuracy_score": True,
        "checks": checks,
        "passed_checks": len(checks) - len(failed), "total_checks": len(checks),
        "failed_checks": failed,
        "agent_protocol_validity_rate": round(protocol_valid / total_agents, 3) if total_agents else None,
        "agent_error_rate": round(agent_errors / total_agents, 3) if total_agents else None,
    }
