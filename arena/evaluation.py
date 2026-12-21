"""Deterministic, zero-inference quality diagnostics for completed missions.

These checks measure trace integrity and process discipline, not whether an
LLM's reasoning is factually correct. They deliberately make no model calls.
"""
import re
from .evidence import audit_citation_evidence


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
    evidence_audit = audit_citation_evidence(report)
    checks["citation_excerpt_verification"] = {
        "passed": evidence_audit["passed"],
        "checked_excerpts": evidence_audit["checked_excerpts"],
        "valid_excerpts": evidence_audit["valid_excerpts"],
        "missing_excerpts": evidence_audit["missing_excerpts"],
        "invalid_excerpts": evidence_audit["invalid_excerpts"],
    }
    failed = [name for name, result in checks.items() if not result["passed"]]
    return {
        "type": "deterministic_process_diagnostics",
        "not_a_semantic_accuracy_score": True,
        "checks": checks,
        "citation_evidence_audit": evidence_audit,
        "passed_checks": len(checks) - len(failed),
        "total_checks": len(checks),
        "failed_checks": failed,
        "agent_protocol_validity_rate": round(protocol_valid / total_agents, 3) if total_agents else None,
        "agent_error_rate": round(agent_errors / total_agents, 3) if total_agents else None,
    }
