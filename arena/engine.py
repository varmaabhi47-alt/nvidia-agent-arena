import json
import os
import re
import time
from collections import deque
from datetime import datetime, timezone

from .agents import DIVISIONS, ROLE_ALIASES, ROLES, run_agent_turn, run_coordinator
from .research import search_papers, format_research_context
from .internet import execute_tool_call, TOOL_CATALOG
from .evaluation import evaluate_report


ACTIVE_ROLES = tuple(role for role in ROLES if role != "integration_synthesizer")
FINAL_ONLY_ROLES = {"integration_synthesizer"}


def is_implementation_task(task):
    return bool(re.search(r"\b(implement|implementation|code change|bug fix|fix this|modify the code|write code|refactor|patch)\b", task, re.I))


def required_specialists(task):
    # Reserve concrete build and independent review capacity for implementation missions.
    if is_implementation_task(task):
        return ["solution_designer", "test_engineer", "verification_engineer", "red_team"]
    return []


def order_initial_agents(task, initial_roles):
    roles = list(dict.fromkeys(initial_roles))
    if "mission_commander" not in roles or not is_implementation_task(task):
        return roles
    reserved = required_specialists(task)
    priority = ["mission_commander", *reserved]
    return priority + [role for role in roles if role not in priority]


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


def build_deterministic_synthesis(task, conversation, error):
    """Never discard completed agent work when the NVIDIA synthesizer truncates."""
    findings = [
        item for item in conversation
        if item.get("status") == "ok" and item.get("from") in ROLES
        and str(item.get("text", "")).strip()
    ]
    lines = [
        "## Mission synthesis (deterministic recovery)",
        "",
        "**Objective:** " + str(task).strip(),
        "",
        "The NVIDIA synthesis model did not return a complete answer. The following recovery preserves the actual specialist findings without inventing consensus.",
        "",
        "**Coordinator diagnostic:** " + str(error)[:400],
        "",
        "### Specialist findings",
    ]
    if findings:
        for item in findings:
            lines.extend(["", "#### " + item["from"].replace("_", " ").title(), str(item["text"]).strip()[:1800]])
    else:
        lines.append("No specialist returned a usable contribution.")
    lines.extend([
        "",
        "### Next step",
        "Use the findings above as the working record. Resolve explicit disagreements, verify cited sources and run the proposed tests before treating any conclusion as established.",
    ])
    return "\n".join(lines)


def execute(client, task, models, max_calls=12, max_tokens=500, resume_state=None, checkpoint_callback=None):
    if resume_state:
        saved_limits = resume_state.get("report", {}).get("limits", {})
        max_calls = int(saved_limits.get("max_calls", max_calls))
        max_tokens = int(saved_limits.get("max_tokens_per_call", max_tokens))
        models = resume_state.get("report", {}).get("models", models)
    if max_calls not in (6, 10, 12, 16):
        raise ValueError("max_calls must be one of 6, 10, 12 or 16")
    started = time.perf_counter()
    model = models.get("mission_commander") or next(iter(models.values()))
    research_result = search_papers(task, per_source=5)
    research_context = format_research_context(research_result)
    report = {
        "task": task,
        "research": research_result,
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
            "turn_limit": max_calls - 1,
            "agent_roster": list(ACTIVE_ROLES),
            "directly_addressed": [],
            "autonomy": "within this user-triggered mission only",
        },
    }

    initial_roles = order_initial_agents(task, resolve_initial_agents(task))
    if resume_state:
        if int(resume_state.get("version", 0)) != 1 or resume_state.get("task") != task:
            raise ValueError("Mission checkpoint version or task does not match.")
        report = resume_state["report"]
        research_context = resume_state["research_context"]
        pending = deque(tuple(item) for item in resume_state["pending"])
        queued = set(resume_state["queued"])
        turns_by_agent = {role: int(value) for role, value in resume_state["turns_by_agent"].items()}
        calls_used = int(resume_state["calls_used"])
        inference_metrics = resume_state["inference_metrics"]
        followup_roles = set(resume_state.get("followup_roles", []))
        inflight = resume_state.get("inflight")
        replaying_inflight = bool(resume_state.get("replay_pending") or (inflight and inflight.get("phase") == "agent"))
        if inflight and inflight.get("phase") == "agent":
            role = inflight["role"]
            turns_by_agent[role] = max(0, turns_by_agent.get(role, 0) - 1)
            for item in report["task_board"]:
                if item.get("id") in inflight.get("owned_task_ids", []) and item.get("status") == "in_progress":
                    item["status"] = "assigned"
            if role not in queued:
                pending.appendleft((role, inflight.get("task_id")))
                queued.add(role)
            followup_roles.add(role)
        report.setdefault("recovery", []).append({
            "resumed_at": datetime.now(timezone.utc).isoformat(),
            "checkpoint_version": resume_state.get("checkpoint_version"),
            "replayed_inflight": bool(inflight),
        })
    else:
        pending = deque((role, None) for role in initial_roles)
        queued = {role for role, _ in pending}
        report["coordination"]["directly_addressed"] = [role for role, _ in pending]
        turns_by_agent = {role: 0 for role in ROLES}
        calls_used = 0
        inference_metrics = {
            "requests_attempted": 0, "requests_succeeded": 0, "requests_failed": 0,
            "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            "latency_seconds_total": 0.0, "retry_count": 0, "calls": [],
            "execution_mode": "serial_dependency_aware_queue", "max_concurrency": 1,
        }
        followup_roles = set()
        inflight = None
        replaying_inflight = False

    def persist_checkpoint(stage, active=None):
        if checkpoint_callback is None:
            return
        state = {
            "version": 1, "task": task, "report": report,
            "research_context": research_context,
            "pending": list(pending), "queued": list(queued),
            "turns_by_agent": turns_by_agent, "calls_used": calls_used,
            "inference_metrics": inference_metrics,
            "followup_roles": list(followup_roles), "inflight": active,
            "replay_pending": replaying_inflight,
            "finalized": stage == "mission_finalized",
            "final_summary": final if stage == "mission_finalized" else None,
        }
        checkpoint_callback(state, stage)

    persist_checkpoint("mission_initialized")

    def record_inference(agent, result=None, error=None):
        inference_metrics["requests_attempted"] += 1
        entry = {"agent": agent}
        if error is not None:
            inference_metrics["requests_failed"] += 1
            entry["error"] = str(error)[:300]
        else:
            inference_metrics["requests_succeeded"] += 1
            entry["latency_seconds"] = result.get("latency_seconds")
            entry["prompt_tokens"] = result.get("prompt_tokens")
            entry["completion_tokens"] = result.get("completion_tokens")
            entry["retry_count"] = int(result.get("retry_count", 0) or 0)
            for key in ("prompt_tokens", "completion_tokens"):
                value = result.get(key)
                if isinstance(value, (int, float)):
                    inference_metrics[key] += int(value)
            inference_metrics["latency_seconds_total"] += float(result.get("latency_seconds") or 0)
            inference_metrics["retry_count"] += entry["retry_count"]
        inference_metrics["total_tokens"] = inference_metrics["prompt_tokens"] + inference_metrics["completion_tokens"]
        inference_metrics["calls"].append(entry)
        return result

    followup_roles = set()

    # Reserve two requests for final synthesis plus one compact recovery attempt.
    while pending and (calls_used < max_calls - 2 or (replaying_inflight and calls_used < max_calls - 1)):
        role, task_id = pending.popleft()
        queued.discard(role)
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

        # Reserve the NVIDIA call durably before invoking the provider. If the runner
        # dies during the request, the retry consumes another slot from the same mission cap.
        calls_used += 1
        inflight = {"phase": "agent", "role": role, "task_id": task_id,
                    "owned_task_ids": [item["id"] for item in owned]}
        persist_checkpoint("before_agent_call", inflight)

        call_error = None
        try:
            result = run_agent_turn(
                client, role, task, report["conversation"],
                models.get(role, model), max_tokens, owned_tasks=owned, research_context=research_context,
            )
            status = "ok"
        except Exception as exc:
            call_error = exc
            result = {"message": f"{type(exc).__name__}: {exc}", "to": [], "tasks": [], "protocol_valid": False}
            status = "error"
        record_inference(role, result if call_error is None else None, call_error)

        if status == "ok" and not str(result.get("message", "")).strip():
            status = "error"
            result["message"] = "The model returned an empty contribution; this agent turn produced no usable content."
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
            "protocol_valid": result.get("protocol_valid", False),
            "latency_seconds": result.get("latency_seconds"),
            "model": result.get("model", models.get(role, model)),
            "worked_task_ids": [item["id"] for item in owned],
            "requested_tools": [str(x.get("name", "unknown")) for x in tool_requests if isinstance(x, dict)],
        })

        # Stream each real agent contribution to the runner's stdout. The Telegram
        # workflow forwards these events to the originating mission topic.
        print("ARENA_EVENT:" + json.dumps({
            "agent": role,
            "division": next((d for d, members in DIVISIONS.items() if role in members), "unassigned"),
            "status": status,
            "text": str(result.get("message", ""))[:3200],
            "sequence": sequence,
            "latency_seconds": result.get("latency_seconds", 0),
            "model": result.get("model", models.get(role, model)),
            "to": recipients,
        }, ensure_ascii=False), flush=True)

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

        if tool_requests and role not in queued and turns_by_agent[role] < 2:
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

        inflight = None
        replaying_inflight = False
        persist_checkpoint("agent_turn_completed")

    report["coordination"]["pending_recipients_at_limit"] = [role for role, _ in pending]
    report["coordination"]["turns_by_agent"] = turns_by_agent
    report["coordination"]["stop_reason"] = "no queued work remains" if not pending else "call budget reached"
    report["coordination"]["autonomous_tasks_created"] = len(report["task_board"])
    report["coordination"]["internet_tool_calls"] = report["internet_tools"]["calls_used"]
    report["coordination"]["tasks_requiring_verification"] = sum(
        1 for item in report["task_board"] if item["verification_required"]
    )

    final = {"status": "skipped"}
    if resume_state and resume_state.get("finalized"):
        final = resume_state["final_summary"]
    elif (resume_state and resume_state.get("inflight") and
          str(resume_state["inflight"].get("phase", "")).startswith("synthesis") and calls_used >= max_calls):
        final = {
            "status": "ok",
            "text": build_deterministic_synthesis(
                task, report["conversation"],
                "The runner restarted after reserving the final synthesis call; the mission-wide NVIDIA call budget is exhausted.",
            ),
            "synthesis_mode": "evidence_preserving_fallback",
            "synthesis_warning": "Recovered without exceeding the persisted mission call ceiling.",
        }
    elif calls_used < max_calls:
        synthesis_model = models.get("judge", model)
        calls_used += 1
        persist_checkpoint("before_synthesis_call", {"phase": "synthesis"})
        try:
            final = {
                "status": "ok",
                **record_inference("integration_synthesizer", run_coordinator(
                    client, task, report["conversation"], synthesis_model,
                    max_tokens=max_tokens, task_board=report["task_board"],
                    research_context=research_context, reasoning_budget=768,
                )),
                "synthesis_mode": "nvidia",
            }
        except Exception as first_error:
            record_inference("integration_synthesizer", error=first_error)
            if calls_used < max_calls:
                calls_used += 1
                persist_checkpoint("before_synthesis_recovery", {"phase": "synthesis_recovery"})
                try:
                    final = {
                        "status": "ok",
                        **record_inference("integration_synthesizer", run_coordinator(
                            client, task, report["conversation"], synthesis_model,
                            max_tokens=max_tokens, task_board=report["task_board"],
                            research_context=research_context, reasoning_budget=384,
                            recovery=True,
                        )),
                        "synthesis_mode": "nvidia_recovery",
                        "first_attempt_error": str(first_error)[:400],
                    }
                except Exception as second_error:
                    record_inference("integration_synthesizer", error=second_error)
                    final = {
                        "status": "ok",
                        "text": build_deterministic_synthesis(task, report["conversation"], second_error),
                        "synthesis_mode": "evidence_preserving_fallback",
                        "synthesis_warning": str(second_error)[:500],
                    }
            else:
                final = {
                    "status": "ok",
                    "text": build_deterministic_synthesis(task, report["conversation"], first_error),
                    "synthesis_mode": "evidence_preserving_fallback",
                    "synthesis_warning": str(first_error)[:500],
                }

    report["final_summary"] = final
    persist_checkpoint("mission_finalized")
    report["inference_metrics"] = inference_metrics
    report["quality_diagnostics"] = evaluate_report(report)
    report["calls_attempted"] = calls_used
    report["duration_seconds"] = round(time.perf_counter() - started, 3)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    os.makedirs("runs", exist_ok=True)
    filename = "runs/arena-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    report["report_file"] = filename
    with open(filename, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    return report
