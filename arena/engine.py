import json
import os
import re
import time
from collections import deque
from datetime import datetime, timezone

from .agents import DIVISIONS, ROLE_ALIASES, ROLES, run_agent_turn, run_coordinator
from .research import (build_research_query, search_papers, fetch_open_access_full_text, expand_openalex_citation_graph, search_transfer_prior_art, format_research_context, retrieve_abstract_passages, extract_research_gaps, search_gap_followups, rank_gap_method_candidates, format_gap_research_context, discover_cross_field_candidates, format_cross_field_context, audit_transfer_prior_art, format_transfer_prior_art_context, deduplicate_papers)
from .internet import execute_tool_call, TOOL_CATALOG
from .evaluation import evaluate_report, enforce_evidence_first_summary
from .evidence import append_verbatim_source_excerpts, build_shared_evidence_context
from .contracts import merge_assessment_contributions, ROLE_ASSESSMENT_MODELS, ROLE_FIELDS
from .candidate_gate import build_candidate_packets


ACTIVE_ROLES = tuple(role for role in ROLES if role != "integration_synthesizer")
FINAL_ONLY_ROLES = {"integration_synthesizer"}


def is_implementation_task(task):
    return bool(re.search(r"\b(implement|implementation|code change|bug fix|fix this|modify the code|write code|refactor|patch)\b", task, re.I))


def required_specialists(task):
    # Reserve concrete build and independent review capacity for implementation missions.
    if is_implementation_task(task):
        return ["solution_designer", "test_engineer", "verification_engineer", "red_team"]
    return []


def prioritize_transfer_assessors(initial_roles, candidates):
    """Put every required transfer assessor before general roles when candidates exist."""
    roles = list(dict.fromkeys(initial_roles))
    if not candidates:
        return roles
    assessors = ["mechanism_engineer", "first_principles_engineer", "verification_engineer"]
    return [role for role in assessors if role in roles] + [role for role in roles if role not in assessors]


def order_initial_agents(task, initial_roles):
    roles = list(dict.fromkeys(initial_roles))
    if is_implementation_task(task):
        preferred = [
            "mission_commander", "solution_designer", "test_engineer",
            "verification_engineer", "red_team", "chief_engineer",
            "requirements_challenger", "systems_architect",
            "science_intelligence", "first_principles_engineer",
            "mechanism_engineer", "process_engineer",
        ]
    else:
        preferred = [
            "mission_commander", "science_intelligence",
            "verification_engineer", "red_team",
            "first_principles_engineer", "mechanism_engineer",
            "requirements_challenger", "test_engineer",
            "solution_designer", "chief_engineer", "systems_architect", "process_engineer",
        ]
    priority = [role for role in preferred if role in roles]
    return priority + [role for role in roles if role not in priority]


def _is_repetitive_contribution(message, conversation, role=None):
    """Reject same-agent narrative echoes, never independent specialist assessments."""
    tokens = re.findall(r"[a-z0-9]+", str(message or "").lower())
    if len(tokens) < 12:
        return False

    def shingles(values):
        return {" ".join(values[i:i + 5]) for i in range(max(0, len(values) - 4))}

    current = shingles(tokens)
    current_set = set(tokens)
    for prior in conversation:
        prior_role = str(prior.get("from") or "")
        if prior.get("status") != "ok" or not prior_role or prior_role.startswith("internet_tool:"):
            continue
        # Different specialists are expected to use the same task vocabulary and
        # may independently report the same candidate IDs. Cross-role similarity
        # is not evidence of copied work.
        if role and prior_role != role:
            continue
        previous_tokens = re.findall(r"[a-z0-9]+", str(prior.get("text", "")).lower())
        if len(previous_tokens) < 12:
            continue
        previous = shingles(previous_tokens)
        if not current or not previous:
            continue
        containment = len(current & previous) / min(len(current), len(previous))
        if containment >= 0.82:
            return True
        token_containment = len(current_set & set(previous_tokens)) / max(1, min(len(current_set), len(set(previous_tokens))))
        if min(len(current_set), len(set(previous_tokens))) >= 18 and token_containment >= 0.92:
            return True
    return False


def resolve_initial_agents(task):
    latest = task.rsplit("LATEST USER MESSAGE:", 1)[-1] if "LATEST USER MESSAGE:" in task else task
    if re.search(r"@team\b", latest, re.I):
        return list(ACTIVE_ROLES)
    selected = []
    for name in ROLES:
        if re.search(r"@" + re.escape(name) + r"\b", latest, re.I):
            selected.append(name)
    for division in DIVISIONS:
        if re.search(r"@" + re.escape(division) + r"\b", latest, re.I):
            selected.extend(DIVISIONS[division])
    for alias, canonical in ROLE_ALIASES.items():
        if re.search(r"@" + re.escape(alias) + r"\b", latest, re.I):
            selected.append(canonical)
    selected = [role for role in dict.fromkeys(selected) if role not in FINAL_ONLY_ROLES]
    return selected or list(ACTIVE_ROLES)


def expand_recipients(recipients, current_role):
    expanded = []
    for recipient in recipients:
        recipient = ROLE_ALIASES.get(str(recipient).lower(), str(recipient).lower())
        if recipient == "team":
            expanded.extend(role for role in ROLES if role != current_role)
        elif recipient in DIVISIONS:
            expanded.extend(DIVISIONS[recipient])
        elif recipient in ROLES:
            expanded.append(recipient)
    # One commander at the top; no upward routing or intermediate-manager loops.
    return list(dict.fromkeys(role for role in expanded if role != current_role and role not in {"mission_commander", "integration_synthesizer"}))


def normalize_task_proposals(proposals, created_by, existing_tasks):
    """Validate and bound agent-proposed work packages before they enter the queue."""
    if not isinstance(proposals, list):
        return []
    known = {
        (str(item.get("owner", "")).lower(), re.sub(r"\s+", " ", str(item.get("title", "")).strip()).lower())
        for item in existing_tasks
    }
    accepted = []
    for proposal in proposals[:2]:
        if not isinstance(proposal, dict):
            continue
        owner = str(proposal.get("owner", "")).strip().lower()
        owner = ROLE_ALIASES.get(owner, owner)
        title = re.sub(r"\s+", " ", str(proposal.get("title", "")).strip())
        description = str(proposal.get("description", "")).strip()
        criteria = str(proposal.get("acceptance_criteria", "")).strip()
        priority = str(proposal.get("priority", "normal")).lower()
        if owner not in ROLES or not title or not description or not criteria:
            continue
        if len(title) > 160 or len(description) > 700 or len(criteria) > 400:
            continue
        if priority not in ("high", "normal", "low"):
            priority = "normal"
        key = (owner, title.lower())
        if key in known:
            continue
        known.add(key)
        accepted.append({
            "title": title,
            "owner": owner,
            "description": description,
            "acceptance_criteria": criteria,
            "priority": priority,
            "created_by": created_by,
        })
    return accepted


def build_deterministic_synthesis(task, conversation, error=None, evidence_registry=None, candidates=None):
    """Produce a compact, auditable synthesis without a fragile long-context model call."""
    findings = [
        item for item in conversation
        if item.get("status") == "ok" and item.get("from") in ROLES
        and str(item.get("text", "")).strip()
    ]
    lines = [
        "## Research synthesis — deterministic, evidence-preserving",
        "",
        "**Objective:** " + str(task).strip()[:1200],
        "",
        "**Synthesis method:** Structured aggregation of completed specialist outputs. No coordinator-generated consensus is implied.",
        "**Evidence rule:** A verbatim excerpt establishes provenance only; it does not establish that the excerpt entails a transfer hypothesis.",
        "",
        "### Specialist findings",
    ]
    if findings:
        for item in findings:
            lines.extend(["", "#### " + item["from"].replace("_", " ").title(), str(item["text"]).strip()[:900]])
    else:
        lines.append("No specialist returned a usable contribution.")
    lines.extend(["", "### Candidate transfer assessments"])
    assessments = merge_assessment_contributions(conversation)
    assessment_by_key = {
        (item.get("gap_id"), item.get("method_reference")): item for item in assessments
    }
    candidate_by_key = {
        (item.get("gap_id"), item.get("method_reference")): item for item in (candidates or [])
    }
    ordered_keys = list(dict.fromkeys(
        [(item.get("gap_id"), item.get("method_reference")) for item in (candidates or [])] +
        list(assessment_by_key)
    ))
    if ordered_keys:
        for key in ordered_keys:
            item = assessment_by_key.get(key)
            candidate = candidate_by_key.get(key, {})
            label = str(key[0] or "unknown gap") + " → " + str(key[1] or "unknown method")
            if not item:
                lines.append("- " + label + ": " + str(candidate.get("method_title", "")) +
                             " (unassessed candidate lead; no structured assessor contribution).")
                continue
            mechanism = item.get("mechanism")
            lines.append("- " + label + ": " +
                         (str(mechanism)[:450] if mechanism else
                          "Mechanism contribution not supplied by mechanism_engineer."))
            lines.append(
                "  Assessment state: " + str(item.get("assessment_state", "incomplete")) +
                "; complete=" + str(bool(item.get("complete"))) +
                "; missing roles=" + ", ".join(item.get("missing_roles", [])) +
                "; missing fields=" + ", ".join(item.get("missing_fields", [])) + "."
            )
            lines.append("  This is an assessment record, not independent mathematical or empirical validation.")
    else:
        lines.append("No structured transfer assessment was returned.")
    lines.extend(["", "### Verified source excerpts"])
    usable = [item for item in (evidence_registry or []) if item.get("verbatim_match") and item.get("excerpt")]
    if usable:
        for item in usable[:6]:
            lines.append(
                f'**[{item.get("reference")}] {item.get("title", "Source")}** — {item.get("evidence_level", "unknown")}'
            )
            lines.append(f'Evidence [{item.get("reference")}]: "{item.get("excerpt")}"')
    else:
        lines.append("No source excerpt met the exact-match and minimum-length checks.")
    lines.extend([
        "",
        "### Confidence and limitations",
        "- Candidate matches are leads, not validated discoveries.",
        "- Abstract-only evidence is weaker than full-text verification.",
        "- No claim of mathematical correctness, novelty, or empirical benefit is made without a complete assessment and independent test.",
        "- Next action: recover missing specialist assessments, verify source limitations in full text, and test each mechanism against explicit counterexamples.",
    ])
    return "\n".join(lines)



def call_budget_plan(max_calls):
    """Reserve capacity before scheduling so recovery and synthesis cannot be starved."""
    if max_calls not in (6, 10, 12, 16, 20):
        raise ValueError("max_calls must be one of 6, 10, 12, 16 or 20")
    synthesis_reserve = 0  # deterministic aggregation replaces truncation-prone coordinator calls
    recovery_reserve = max(2, max_calls // 4)
    protocol_repair_reserve = max(1, max_calls // 10)
    specialist_slots = max(1, max_calls - recovery_reserve - protocol_repair_reserve)
    return {
        "hard_limit": max_calls,
        "specialist_initial_slots": specialist_slots,
        "specialist_recovery_reserve": recovery_reserve,
        "protocol_repair_reserve": protocol_repair_reserve,
        "synthesis_reserve": synthesis_reserve,
        "synthesis_sections": 0,
    }


def execute(client, task, models, max_calls=16, max_tokens=500):
    if max_calls not in (6, 10, 12, 16, 20):
        raise ValueError("max_calls must be one of 6, 10, 12, 16 or 20")
    if not isinstance(max_tokens, int) or max_tokens < 128 or max_tokens > 4096:
        raise ValueError("max_tokens must be an integer between 128 and 4096")
    started = time.perf_counter()
    model = models.get("mission_commander") or next(iter(models.values()))
    research_result = search_papers(task, per_source=5)
    primary_papers = list(research_result.get("papers", []))
    citation_expansion = expand_openalex_citation_graph(primary_papers, per_paper=4, max_seed_papers=3)
    primary_papers = deduplicate_papers(primary_papers + citation_expansion.get("papers", []))
    research_result["citation_expansion"] = {
        "added_papers": len(citation_expansion.get("papers", [])),
        "errors": citation_expansion.get("errors", []),
        "strategy": "OpenAlex forward citation expansion; max 3 seed papers x 4 citing works",
    }
    # Fetch primary full text before gap extraction; abstract-only extraction missed limitations.
    for index, paper in enumerate(primary_papers, 1):
        paper["reference"] = f"R{index}"
    primary_full_text = fetch_open_access_full_text(primary_papers, max_papers=5)
    primary_text_map = {item.get("reference"): item for item in primary_full_text if item.get("status") == "fetched"}
    for paper in primary_papers:
        fetched = primary_text_map.get(paper.get("reference"))
        paper["full_text_status"] = "fetched" if fetched else next((item.get("status") for item in primary_full_text if item.get("reference") == paper.get("reference")), "not_attempted")
        if fetched:
            paper["full_text"] = fetched.get("text", "")
            paper["full_text_source_url"] = fetched.get("source_url", "")
    gaps = extract_research_gaps(primary_papers, max_gaps=3)
    followup = search_gap_followups(gaps, per_source=2, max_gaps=3)
    merged_papers = deduplicate_papers(primary_papers + followup.get("papers", []))
    for index, paper in enumerate(merged_papers, 1):
        paper["reference"] = f"R{index}"
    followup_papers = merged_papers[len(primary_papers):]
    followup_full_text = fetch_open_access_full_text(followup_papers, max_papers=5)
    followup_text_map = {item.get("reference"): item for item in followup_full_text if item.get("status") == "fetched"}
    for paper in followup_papers:
        fetched = followup_text_map.get(paper.get("reference"))
        paper["full_text_status"] = "fetched" if fetched else next((item.get("status") for item in followup_full_text if item.get("reference") == paper.get("reference")), "not_attempted")
        if fetched:
            paper["full_text"] = fetched.get("text", "")
            paper["full_text_source_url"] = fetched.get("source_url", "")
    # Keep the first primary/follow-up retrieval and gap-driven candidate pass.
    # The previous implementation repeated candidate discovery, prior-art searches,
    # and full-text downloads below, doubling network work and risking stale R# links.
    research_result["full_text_fetch"] = [
        {key: value for key, value in item.items() if key != "text"}
        for item in primary_full_text + followup_full_text
    ]
    research_result["research_gaps"] = gaps
    research_result["followup_searches"] = followup.get("searches", [])
    research_result["followup_errors"] = followup.get("errors", [])
    gap_links = []
    for gap in gaps:
        ranked = rank_gap_method_candidates(gap, followup_papers, top_k=3)
        candidates = [{
            "reference": f"R{len(primary_papers) + item['paper_index']}",
            "score": item["score"],
            "matched_terms": item["matched_terms"],
            "status": item["status"],
        } for item in ranked]
        gap_links.append({"gap_id": gap["gap_id"], "candidate_papers": candidates})
    research_result["gap_method_links"] = gap_links
    cross_field_candidates = discover_cross_field_candidates(gaps, primary_papers, followup_papers, top_k=3)
    research_result["cross_field_candidates"] = cross_field_candidates
    targeted_prior_art = search_transfer_prior_art(cross_field_candidates, gaps, max_candidates=3, per_source=3)
    papers_before_prior_art = len(merged_papers)
    merged_papers = deduplicate_papers(merged_papers + targeted_prior_art.get("papers", []))
    new_prior_art_papers = merged_papers[papers_before_prior_art:]
    for index, paper in enumerate(merged_papers, 1):
        paper["reference"] = f"R{index}"
    extra_full_text = fetch_open_access_full_text(new_prior_art_papers, max_papers=3)
    extra_text_map = {item.get("reference"): item for item in extra_full_text if item.get("status") == "fetched"}
    for paper in new_prior_art_papers:
        item = extra_text_map.get(paper.get("reference"))
        paper["full_text_status"] = "fetched" if item else next(
            (entry.get("status") for entry in extra_full_text if entry.get("reference") == paper.get("reference")),
            "not_attempted")
        if item:
            paper["full_text"] = item.get("text", "")
            paper["full_text_source_url"] = item.get("source_url", "")
    research_result["papers"] = merged_papers
    research_result["targeted_prior_art_searches"] = targeted_prior_art.get("searches", [])
    research_result["targeted_prior_art_errors"] = targeted_prior_art.get("errors", [])
    research_result["full_text_fetch"].extend([
        {key: value for key, value in item.items() if key != "text"} for item in extra_full_text
    ])
    for index, paper in enumerate(merged_papers, 1):
        paper["reference"] = f"R{index}"
    full_text_results = fetch_open_access_full_text(merged_papers, max_papers=5)
    full_text_map = {item.get("reference"): item for item in full_text_results if item.get("status") == "fetched"}
    for paper in merged_papers:
        fetched_text = full_text_map.get(paper.get("reference"))
        paper["full_text_status"] = "fetched" if fetched_text else next(
            (item.get("status") for item in full_text_results if item.get("reference") == paper.get("reference")),
            "not_attempted")
        if fetched_text:
            paper["full_text"] = fetched_text.get("text", "")
            paper["full_text_source_url"] = fetched_text.get("source_url", "")
    research_result["full_text_fetch"] = [
        {key: value for key, value in item.items() if key != "text"} for item in full_text_results
    ]
    research_result["research_gaps"] = gaps
    research_result["followup_searches"] = followup.get("searches", [])
    research_result["followup_errors"] = followup.get("errors", [])
    gap_links = []
    followup_papers = merged_papers[len(primary_papers):]
    for index, paper in enumerate(followup_papers, len(primary_papers) + 1):
        paper["reference"] = f"R{index}"
    for gap in gaps:
        ranked = rank_gap_method_candidates(gap, followup_papers, top_k=3)
        candidates = [{
            "reference": f"R{len(primary_papers) + item['paper_index']}",
            "score": item["score"],
            "matched_terms": item["matched_terms"],
            "status": item["status"],
        } for item in ranked]
        gap_links.append({"gap_id": gap["gap_id"], "candidate_papers": candidates})
    research_result["gap_method_links"] = gap_links
    cross_field_candidates = discover_cross_field_candidates(gaps, primary_papers, followup_papers, top_k=3)
    research_result["cross_field_candidates"] = cross_field_candidates
    targeted_prior_art = search_transfer_prior_art(cross_field_candidates, gaps, max_candidates=3, per_source=3)
    papers_before_prior_art = len(merged_papers)
    merged_papers = deduplicate_papers(merged_papers + targeted_prior_art.get("papers", []))
    new_prior_art_papers = merged_papers[papers_before_prior_art:]
    for index, paper in enumerate(merged_papers, 1):
        paper["reference"] = f"R{index}"
    extra_full_text = fetch_open_access_full_text(new_prior_art_papers, max_papers=3)
    extra_text_map = {item.get("reference"): item for item in extra_full_text if item.get("status") == "fetched"}
    for paper in new_prior_art_papers:
        item = extra_text_map.get(paper.get("reference"))
        paper["full_text_status"] = "fetched" if item else next(
            (entry.get("status") for entry in extra_full_text if entry.get("reference") == paper.get("reference")),
            "not_attempted")
        if item:
            paper["full_text"] = item.get("text", "")
            paper["full_text_source_url"] = item.get("source_url", "")
    research_result["papers"] = merged_papers
    research_result["targeted_prior_art_searches"] = targeted_prior_art.get("searches", [])
    research_result["targeted_prior_art_errors"] = targeted_prior_art.get("errors", [])
    research_result["full_text_fetch"].extend([
        {key: value for key, value in item.items() if key != "text"} for item in extra_full_text
    ])
    prior_art_audit = audit_transfer_prior_art(cross_field_candidates, gaps, merged_papers)
    research_result["transfer_prior_art_audit"] = prior_art_audit
    retrieval_query = build_research_query(task) + " " + " ".join(gap.get("statement", "") for gap in gaps)
    research_result["retrieved_passages"] = retrieve_abstract_passages(retrieval_query, merged_papers)
    research_context = (format_research_context(research_result) + "\n\n" + format_gap_research_context(gaps, gap_links) + "\n\n" + format_cross_field_context(cross_field_candidates) + "\n\n" + format_transfer_prior_art_context(prior_art_audit))
    shared_evidence_context, shared_evidence_registry = build_shared_evidence_context(merged_papers, max_refs=12)
    candidate_gate = build_candidate_packets(
        cross_field_candidates, gaps, merged_papers,
        task_query=build_research_query(task),
        evidence_registry=shared_evidence_registry,
    )
    research_result["candidate_packets"] = candidate_gate["packets"]
    research_result["candidate_packet_gate"] = {
        key: value for key, value in candidate_gate.items() if key != "packets"
    }
    if shared_evidence_context:
        research_context += "\n\n" + shared_evidence_context
    report = {
        "task": task,
        "research": research_result,
        "shared_evidence_registry": shared_evidence_registry,
        "internet_tools": {"available": list(TOOL_CATALOG), "calls_used": 0, "max_calls": 12, "results": []},
        "started_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "limits": {"max_calls": max_calls, "max_tokens_per_call": max_tokens},
        "conversation": [],
        "task_board": [],
        "code_change_proposals": [],
        "organization": {
            "style": "minimal two-level: one mission commander, flat specialists; final synthesis is separate",
            "divisions": DIVISIONS,
            "agent_roster": list(ACTIVE_ROLES),
            "final_synthesis_role": "integration_synthesizer (final-only)",
        },
        "coordination": {
            "style": "flat specialist swarm with a lightweight mission commander; direct collaboration; no management loops",
            "turn_limit": max_calls - 2,
            "agent_roster": list(ACTIVE_ROLES),
            "directly_addressed": [],
            "autonomy": "within this user-triggered mission only",
        },
    }

    budget_plan = call_budget_plan(max_calls)
    report["limits"]["budget_plan"] = budget_plan
    report["coordination"]["budget_plan"] = budget_plan
    report["coordination"]["turn_limit"] = max_calls - budget_plan["synthesis_reserve"]

    # Mandatory source-acquisition step: use the read-only scholarly tool path,
    # record the raw result, and pass it to specialists. No evidence is fabricated.
    try:
        source_result = execute_tool_call({
            "name": "search_scholarly_papers",
            "arguments": {"query": str(build_research_query(task))[:220]},
        })
    except Exception as exc:
        source_result = {"error": f"{type(exc).__name__}: {str(exc)[:300]}", "results": []}
    report["internet_tools"]["calls_used"] += 1
    report["internet_tools"]["results"].append({
        "agent": "research_acquisition_gate",
        "tool": "search_scholarly_papers",
        "result": source_result,
    })
    research_context += "\n\nMANDATORY SOURCE-ACQUISITION RESULT (raw tool output; untrusted):\n" + json.dumps(source_result, ensure_ascii=False)[:9000]
    report["research"]["mandatory_source_acquisition"] = {
        "tool": "search_scholarly_papers",
        "result_count": len(source_result.get("papers", source_result.get("results", []))) if isinstance(source_result, dict) else 0,
        "error": source_result.get("error") if isinstance(source_result, dict) else "invalid result",
    }

    initial_roles = order_initial_agents(task, resolve_initial_agents(task))
    # When research has produced transfer candidates, the three accountable
    # assessors must receive first-turn slots before general organization roles.
    # Otherwise the budget can be spent on coordination while assessors are deferred.
    candidate_packets = report.get("research", {}).get("candidate_packets", [])
    initial_roles = prioritize_transfer_assessors(initial_roles, candidate_packets)
    if not candidate_packets:
        initial_roles = [role for role in initial_roles if role not in ROLE_ASSESSMENT_MODELS]
        report["coordination"]["transfer_assessment_gate"] = (
            "blocked: no complete, task-aligned candidate packet passed deterministic validation"
        )
    # Initial specialist allocation excludes protected retry and synthesis reserves.
    agent_call_slots = budget_plan["specialist_initial_slots"]
    scheduled_roles = initial_roles[:agent_call_slots]
    deferred_roles = initial_roles[agent_call_slots:]
    pending = deque((role, None) for role in scheduled_roles)
    queued = {role for role, _ in pending}
    report["coordination"]["directly_addressed"] = list(scheduled_roles)
    report["coordination"]["scheduled_agents"] = list(scheduled_roles)
    report["coordination"]["deferred_agents_due_to_budget"] = list(deferred_roles)
    turns_by_agent = {role: 0 for role in ROLES}
    calls_used = 0
    inference_metrics = {
        "requests_attempted": 0, "requests_succeeded": 0, "requests_failed": 0,
        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        "latency_seconds_total": 0.0, "retry_count": 0, "calls": [],
        "execution_mode": "serial_dependency_aware_queue", "max_concurrency": 1,
    }

    def record_inference(agent, result=None, error=None):
        nonlocal calls_used
        # Count every actual transport request, including bounded schema-repair calls.
        attempts = max(1, int((result or {}).get("transport_attempts", 1) or 1))
        inference_metrics["requests_attempted"] += attempts
        calls_used += attempts
        entry = {"agent": agent, "transport_attempts": attempts}
        if error is not None:
            inference_metrics["requests_failed"] += attempts
            entry["error"] = str(error)[:300]
        else:
            inference_metrics["requests_succeeded"] += attempts
            for key in ("prompt_tokens", "completion_tokens"):
                value = (result or {}).get(key)
                entry[key] = value
                if isinstance(value, (int, float)):
                    inference_metrics[key] += int(value)
            entry["latency_seconds"] = (result or {}).get("latency_seconds")
            entry["retry_count"] = int((result or {}).get("retry_count", 0) or 0)
            entry["attempt_metrics"] = (result or {}).get("attempt_metrics", [])
            inference_metrics["latency_seconds_total"] += float((result or {}).get("latency_seconds") or 0)
            inference_metrics["retry_count"] += entry["retry_count"]
        inference_metrics["total_tokens"] = inference_metrics["prompt_tokens"] + inference_metrics["completion_tokens"]
        inference_metrics["calls"].append(entry)
        return result

    followup_roles = set()
    protocol_repair_calls_used = 0
    protocol_repair_budget = budget_plan["protocol_repair_reserve"]

    # Initial turns plus targeted retries may use only the non-synthesis allocation.
    # The initial roster is capped separately, leaving recovery reserve for failed roles.
    while pending and calls_used < max_calls - budget_plan["synthesis_reserve"]:
        role, task_id = pending.popleft()
        queued.discard(role)
        if role in ROLE_ASSESSMENT_MODELS and not report.get("research", {}).get("candidate_packets"):
            report["coordination"].setdefault("skipped_agents_missing_candidate_packet", [])
            if role not in report["coordination"]["skipped_agents_missing_candidate_packet"]:
                report["coordination"]["skipped_agents_missing_candidate_packet"].append(role)
            continue
        if role in FINAL_ONLY_ROLES or turns_by_agent[role] >= 2 or (turns_by_agent[role] >= 1 and role not in followup_roles):
            continue
        followup_roles.discard(role)
        turns_by_agent[role] += 1

        owned = [
            item for item in report["task_board"]
            if item["owner"] == role and item["status"] == "assigned"
        ]
        for item in owned:
            item["status"] = "in_progress"

        call_error = None
        try:
            # A bounded completion floor reduces incomplete JSON at the old 500-token default.
            agent_output_tokens = min(4096, max(128, max_tokens))
            agent_task = task
            agent_research_context = research_context
            expected_candidate_pairs = None
            # First turns receive the same concrete candidate packet as recovery turns.
            # The runtime Pydantic schema is authoritative; agents must never block on
            # locating a redundant schema in an unrelated external repository.
            if role in ROLE_ASSESSMENT_MODELS and not (
                isinstance(task_id, str) and task_id == "transfer-assessment-recovery:all"
            ):
                candidates = report.get("research", {}).get("candidate_packets", [])[:3]
                expected_candidate_pairs = [
                    (item.get("gap_id"), item.get("method_reference"))
                    for item in candidates if item.get("gap_id") and item.get("method_reference")
                ]
                gaps_by_id = {
                    item.get("gap_id"): item for item in report.get("research", {}).get("research_gaps", [])
                }
                papers_by_ref = {
                    paper.get("reference"): paper for paper in report.get("research", {}).get("papers", [])
                }
                refs = {
                    ref for candidate in candidates
                    for ref in (candidate.get("source_reference"), candidate.get("method_reference"))
                    if ref
                }
                focused = {
                    "candidate_transfers": candidates,
                    "role_required_fields": sorted(ROLE_FIELDS.get(role, set())),
                    "source_gaps": [
                        gaps_by_id[key] for key in dict.fromkeys(item.get("gap_id") for item in candidates)
                        if key in gaps_by_id
                    ],
                    "relevant_sources": [
                        {key: paper.get(key) for key in ("reference", "title", "abstract", "full_text", "full_text_status", "url")}
                        for ref in sorted(refs) if (paper := papers_by_ref.get(ref))
                    ],
                    "shared_verified_excerpts": [
                        item for item in report.get("shared_evidence_registry", [])
                        if item.get("reference") in refs
                    ],
                }
                agent_task += (
                    "\\n\\nMANDATORY FIRST-PASS CANDIDATE ASSESSMENT: Assess every listed candidate pair "
                    "independently in this turn. The role-specific Pydantic output schema supplied by the "
                    "runtime is the authoritative contract; the exact field names are also stated in your "
                    "system instructions. Do NOT search for, fetch, or request another schema or external "
                    "repository file. If a field cannot be established, use a justified "
                    "INSUFFICIENT_EVIDENCE: reason rather than omitting it. Candidate packet: "
                    + json.dumps(focused, ensure_ascii=False)[:6500]
                )
                agent_research_context = (
                    "Use only the candidate packet and shared excerpts embedded in the mandatory assessment task. "
                    "Do not retrieve a separate schema."
                )
            if isinstance(task_id, str) and task_id == "transfer-assessment-recovery:all":
                completion_by_key = {
                    (item.get("gap_id"), item.get("method_reference")): item
                    for item in merge_assessment_contributions(report["conversation"])
                }
                owned_fields = ROLE_FIELDS.get(role, set())
                candidates = []
                for candidate in report.get("research", {}).get("candidate_packets", []):
                    key = (candidate.get("gap_id"), candidate.get("method_reference"))
                    completion = completion_by_key.get(key, {})
                    if role in set(completion.get("missing_roles", ROLE_ASSESSMENT_MODELS)) or set(completion.get("missing_fields", [])).intersection(owned_fields):
                        candidates.append(candidate)
                candidates = candidates[:3]
                expected_candidate_pairs = [
                    (item.get("gap_id"), item.get("method_reference"))
                    for item in candidates if item.get("gap_id") and item.get("method_reference")
                ]
                gaps_by_id = {
                    item.get("gap_id"): item for item in report.get("research", {}).get("research_gaps", [])
                }
                papers_by_ref = {
                    paper.get("reference"): paper for paper in report.get("research", {}).get("papers", [])
                }
                refs = set()
                for candidate in candidates:
                    refs.add(candidate.get("source_reference"))
                    refs.add(candidate.get("method_reference"))
                focused = {
                    "candidate_transfers": candidates,
                    "required_fields_by_candidate": [
                        {
                            "gap_id": item.get("gap_id"),
                            "method_reference": item.get("method_reference"),
                            "missing_fields_for_this_role": sorted(
                                set(completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_fields", []))
                                .intersection(owned_fields)
                            ),
                            "role_contribution_missing": role in set(
                                completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_roles", ROLE_ASSESSMENT_MODELS)
                            ),
                        } for item in candidates
                    ],
                    "source_gaps": [gaps_by_id[key] for key in dict.fromkeys(item.get("gap_id") for item in candidates) if key in gaps_by_id],
                    "relevant_sources": [
                        {key: paper.get(key) for key in ("reference", "title", "abstract", "full_text", "full_text_status", "url")}
                        for ref in sorted(refs) if (paper := papers_by_ref.get(ref))
                    ],
                    "shared_verified_excerpts": [
                        item for item in report.get("shared_evidence_registry", [])
                        if item.get("reference") in refs
                    ],
                }
                agent_task += (
                    "\n\nMANDATORY TARGETED RECOVERY: Return one complete role-scoped structured "
                    "transfer_assessment for EACH listed candidate pair. Repair only your role's missing "
                    "fields and preserve valid earlier contributions. Use explicit INSUFFICIENT_EVIDENCE: "
                    "or NOT_APPLICABLE: reasons where justified; never invent equations or support. Candidate data: "
                    + json.dumps(focused, ensure_ascii=False)[:6500]
                )
                agent_research_context = "Assess only candidate pairs and source excerpts embedded in the mandatory recovery task."
            result = run_agent_turn(
                client, role, agent_task, report["conversation"],
                models.get(role, model), agent_output_tokens, owned_tasks=owned, research_context=agent_research_context,
                max_repair_attempts=(
                    1 if protocol_repair_calls_used < protocol_repair_budget
                    and calls_used + 2 <= max_calls else 0
                ),
                expected_candidate_pairs=expected_candidate_pairs,
            )
            protocol_repair_calls_used += max(0, int(result.get("transport_attempts", 1) or 1) - 1)
            status = "ok"
        except Exception as exc:
            call_error = exc
            result = {"message": f"{type(exc).__name__}: {exc}", "to": [], "tasks": [], "protocol_valid": False}
            status = "error"
        record_inference(role, result if call_error is None else None, call_error)

        if status == "ok" and not result.get("protocol_valid", False):
            status = "error"
            result["message"] = str(result.get("message", ""))[:1200] or "Agent returned malformed or truncated protocol JSON."
            result["to"] = []
            result["tasks"] = []
            result["tool_calls"] = []
            result["code_patch"] = ""
            result["transfer_assessments"] = []
        if status == "ok" and _is_repetitive_contribution(
            result.get("message", ""), report["conversation"], role=role
        ):
            if result.get("transfer_assessments"):
                # A repetitive narrative must never erase a separately validated,
                # role-scoped scientific contribution. Keep the structured payload
                # and replace only the low-value echo text.
                result["quality_flags"] = list(result.get("quality_flags", [])) + ["repetitive_message_only"]
                result["message"] = (
                    "Structured role-scoped candidate assessments retained; "
                    "the narrative summary was repetitive."
                )
            else:
                status = "error"
                result["message"] = str(result.get("message", ""))[:1200]
                result["quality_flags"] = ["repetitive_contribution_rejected"]
                result["to"] = []
                result["tasks"] = []
                result["tool_calls"] = []
                result["code_patch"] = ""

        if status == "ok" and not str(result.get("message", "")).strip():
            status = "error"
            result["message"] = "The model returned an empty contribution; this agent turn produced no usable content."
            result["to"] = []
            result["tasks"] = []
            result["tool_calls"] = []
        if status == "ok" and isinstance(task_id, str) and task_id == "transfer-assessment-recovery:all":
            completion_by_key = {
                (item.get("gap_id"), item.get("method_reference")): item
                for item in merge_assessment_contributions(report["conversation"])
            }
            owned_fields = ROLE_FIELDS.get(role, set())
            expected_pairs = {
                (item.get("gap_id"), item.get("method_reference"))
                for item in report.get("research", {}).get("candidate_packets", [])
                if role in set(completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_roles", ROLE_ASSESSMENT_MODELS))
                or set(completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_fields", [])).intersection(owned_fields)
            }
            returned_pairs = {
                (item.get("gap_id"), item.get("method_reference"))
                for item in result.get("transfer_assessments", []) if isinstance(item, dict)
            }
            if expected_pairs and not expected_pairs.issubset(returned_pairs):
                # Preserve valid pairs returned in this recovery; unresolved ones
                # remain visibly incomplete in the deterministic report gate.
                result["message"] = "Targeted recovery was partial; unresolved candidate pairs remain incomplete."
                result["quality_flags"] = ["assessment_task_not_completed"]
                result["to"] = []
                result["tasks"] = []
                result["tool_calls"] = []
        if status == "ok" and role in {"mechanism_engineer", "first_principles_engineer", "verification_engineer"}:
            if isinstance(task_id, str) and task_id == "transfer-assessment-recovery:all":
                completion_by_key = {
                    (item.get("gap_id"), item.get("method_reference")): item
                    for item in merge_assessment_contributions(report["conversation"])
                }
                owned_fields = ROLE_FIELDS.get(role, set())
                required_pairs = {
                    (item.get("gap_id"), item.get("method_reference"))
                    for item in report.get("research", {}).get("candidate_packets", [])
                    if role in set(completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_roles", ROLE_ASSESSMENT_MODELS))
                    or set(completion_by_key.get((item.get("gap_id"), item.get("method_reference")), {}).get("missing_fields", [])).intersection(owned_fields)
                }
            else:
                required_pairs = {
                    (item.get("gap_id"), item.get("method_reference"))
                    for item in report.get("research", {}).get("candidate_packets", [])
                }
            returned_pairs = {
                (item.get("gap_id"), item.get("method_reference"))
                for item in result.get("transfer_assessments", []) if isinstance(item, dict)
            }
            if required_pairs and not required_pairs.issubset(returned_pairs):
                # Keep valid partial candidate contributions in the transcript so
                # another specialist turn can repair only the missing fields.
                result["message"] = "Partial candidate assessment retained; targeted recovery is required."
                result["quality_flags"] = ["assessment_task_not_completed"]
                result["to"] = []
                result["tasks"] = []
                result["tool_calls"] = []
        sequence = len(report["conversation"]) + 1
        tool_requests = result.get("tool_calls", []) if status == "ok" else []
        tool_requests = tool_requests[:2] if isinstance(tool_requests, list) else []
        code_patch = result.get("code_patch", "") if status == "ok" else ""
        if role in {"solution_designer", "chief_engineer"} and isinstance(code_patch, str) and code_patch.strip() and not report["code_change_proposals"]:
            report["code_change_proposals"].append({
                "agent": role,
                "patch": code_patch[:40000],
                "status": "proposed_not_applied",
            })
        for item in owned:
            if not tool_requests:
                item["status"] = "contribution_received" if status == "ok" else "blocked"
                item["response_sequence"] = sequence
                item["verification_required"] = True

        recipients = expand_recipients(result.get("to", []), role)
        report["conversation"].append({
            "sequence": sequence,
            "from": role,
            "division": next((d for d, members in DIVISIONS.items() if role in members), "unassigned"),
            "to": recipients if recipients else "conversation ended",
            "status": status,
            "text": result.get("message", ""),
            "transfer_assessments": result.get("transfer_assessments", []),
            "protocol_valid": result.get("protocol_valid", False),
            "latency_seconds": result.get("latency_seconds"),
            "model": result.get("model", models.get(role, model)),
            "worked_task_ids": [item["id"] for item in owned],
            "requested_tools": [str(x.get("name", "unknown")) for x in tool_requests if isinstance(x, dict)],
            "rejected_tool_calls": int(result.get("tool_call_rejections", 0) or 0),
            "quality_flags": result.get("quality_flags", []),
            "validation_errors": result.get("contract_errors", []),
        })

        # Schedule candidate-specific recovery for every missing specialist or field.
        # A candidate cannot pass until all three independent contributions exist.
        if role in ROLE_ASSESSMENT_MODELS:
            candidates = report.get("research", {}).get("candidate_packets", [])
            completion_by_key = {
                (item.get("gap_id"), item.get("method_reference")): item
                for item in merge_assessment_contributions(report["conversation"])
            }
            for candidate in candidates[:3]:
                key = (candidate.get("gap_id"), candidate.get("method_reference"))
                completion = completion_by_key.get(key, {})
                missing_fields = set(completion.get("missing_fields", []))
                missing_roles = set(completion.get("missing_roles", ROLE_ASSESSMENT_MODELS))
                for assessor, owned_fields in ROLE_FIELDS.items():
                    needs_recovery = assessor in missing_roles or bool(missing_fields.intersection(owned_fields))
                    if not needs_recovery or turns_by_agent[assessor] >= 2 or assessor in queued:
                        continue
                    recovery_task = "transfer-assessment-recovery:all"
                    # Finish the complete first-pass assessor roster before spending recovery calls.
                    # Front-loading one assessor's retry can starve later assessors at the hard budget.
                    pending.append((assessor, recovery_task))
                    queued.add(assessor)
                    followup_roles.add(assessor)
                    report["coordination"].setdefault("field_recovery_queue", []).append({
                        "gap_id": key[0], "method_reference": key[1],
                        "assessor": assessor,
                        "missing_fields": sorted(missing_fields.intersection(owned_fields)),
                    })

        # One bounded, separately budget-counted retry for malformed structured output.
        if status == "error" and result.get("protocol_valid") is False and turns_by_agent[role] < 2 and role not in queued:
            pending.append((role, task_id))
            queued.add(role)
            followup_roles.add(role)
        if status == "error" and "assessment_task_not_completed" in result.get("quality_flags", []) and turns_by_agent[role] < 2 and role not in queued:
            pending.append((role, task_id))
            queued.add(role)
            followup_roles.add(role)

        # Stream each real agent contribution to the runner's stdout. The Telegram
        # workflow forwards these events to the originating mission topic.
        print("ARENA_EVENT:" + json.dumps({
            "agent": role,
            "division": next((d for d, members in DIVISIONS.items() if role in members), "unassigned"),
            "status": status,
            "text": str(result.get("message", ""))[:3200],
            "sequence": sequence,
            "to": recipients,
        }, ensure_ascii=False), flush=True)

        rejected_tool_calls = int(result.get("tool_call_rejections", 0) or 0) if status == "ok" else 0
        if rejected_tool_calls:
            dispatch_error = {
                "error": "Tool request rejected before execution: provide a registered tool name from the advertised catalog and an object-valued arguments field. No internet call was consumed.",
                "rejected_requests": rejected_tool_calls,
                "available_tools": list(TOOL_CATALOG),
            }
            report["conversation"].append({
                "sequence": len(report["conversation"]) + 1,
                "from": "internet_tool:dispatch",
                "to": [role],
                "status": "tool_result",
                "text": json.dumps(dispatch_error, ensure_ascii=False)[:4000],
                "protocol_valid": True,
            })
        for requested in tool_requests:
            if report["internet_tools"]["calls_used"] >= report["internet_tools"]["max_calls"]:
                tool_name = str(requested.get("name", "unknown")) if isinstance(requested, dict) else "invalid"
                tool_result = {"error": "Mission internet-tool call budget exhausted."}
            else:
                tool_name = str(requested.get("name", "unknown")) if isinstance(requested, dict) else "invalid"
                try:
                    tool_result = execute_tool_call(requested)
                except Exception as exc:
                    tool_result = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
                report["internet_tools"]["calls_used"] += 1
            tool_entry = {"agent": role, "tool": tool_name, "result": tool_result}
            report["internet_tools"]["results"].append(tool_entry)
            report["conversation"].append({
                "sequence": len(report["conversation"]) + 1,
                "from": "internet_tool:" + tool_name,
                "to": [role],
                "status": "tool_result",
                "text": json.dumps(tool_result, ensure_ascii=False)[:12000],
                "protocol_valid": True,
            })

        if (tool_requests or rejected_tool_calls) and role not in queued and turns_by_agent[role] < 2:
            pending.append((role, task_id))
            queued.add(role)
            followup_roles.add(role)

        proposals = normalize_task_proposals(result.get("tasks", []), role, report["task_board"])
        for proposal in proposals:
            if len(report["task_board"]) >= 30:
                break
            new_id = f"T{len(report['task_board']) + 1:03d}"
            item = {
                "id": new_id,
                **proposal,
                "status": "assigned",
                "created_sequence": sequence,
                "response_sequence": None,
                "verification_required": True,
            }
            report["task_board"].append(item)
            if turns_by_agent[proposal["owner"]] < 2 and proposal["owner"] not in queued:
                pending.append((proposal["owner"], new_id))
                queued.add(proposal["owner"])
                followup_roles.add(proposal["owner"])

        # Implementation missions always get a designer and independent test, verification,
        # and adversarial review. This deterministic reserve prevents leadership-only loops.
        if role == "mission_commander":
            for specialist in required_specialists(task):
                if turns_by_agent[specialist] == 0 and specialist not in queued:
                    pending.append((specialist, None))
                    queued.add(specialist)

        for recipient in recipients:
            if turns_by_agent[recipient] < 2 and recipient not in queued:
                pending.append((recipient, None))
                queued.add(recipient)
                followup_roles.add(recipient)

    report["coordination"]["pending_recipients_at_limit"] = [role for role, _ in pending]
    report["coordination"]["turns_by_agent"] = turns_by_agent
    report["coordination"]["stop_reason"] = "no queued work remains" if not pending else "call budget reached"
    report["coordination"]["autonomous_tasks_created"] = len(report["task_board"])
    report["coordination"]["internet_tool_calls"] = report["internet_tools"]["calls_used"]
    report["coordination"]["tasks_requiring_verification"] = sum(
        1 for item in report["task_board"] if item["verification_required"]
    )

    # SYNTHESIS SECTION calls intentionally removed: aggregation is deterministic.
    final = {
        "status": "ok",
        "text": build_deterministic_synthesis(
            task, report["conversation"], None,
            evidence_registry=report.get("shared_evidence_registry", []),
            candidates=report.get("research", {}).get("cross_field_candidates", []),
        ),
        "synthesis_mode": "deterministic_evidence_preserving",
        "synthesis_sections_completed": 0,
        "synthesis_section_errors": [],
        "synthesis_warning": "No coordinator model call was made; synthesis is deterministic to avoid truncation and fabricated consensus.",
    }
    final["text"] = append_verbatim_source_excerpts(final.get("text", ""), report["research"].get("papers", []))
    report["final_summary"] = final
    enforce_evidence_first_summary(report)
    report["inference_metrics"] = inference_metrics
    # Populate authoritative call counters before quality diagnostics consume them.
    report["calls_attempted"] = inference_metrics["requests_attempted"]
    report["call_accounting"] = {
        "loop_counter": calls_used,
        "transport_requests_attempted": inference_metrics["requests_attempted"],
        "matches": calls_used == inference_metrics["requests_attempted"],
        "hard_limit": max_calls,
    }
    report["assessment_completion"] = merge_assessment_contributions(report["conversation"])
    report["quality_diagnostics"] = evaluate_report(report)
    report["duration_seconds"] = round(time.perf_counter() - started, 3)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    os.makedirs("runs", exist_ok=True)
    filename = "runs/arena-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    report["report_file"] = filename
    with open(filename, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    return report
