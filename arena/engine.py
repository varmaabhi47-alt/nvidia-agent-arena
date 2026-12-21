import json
import os
import time
import re
from collections import deque
from datetime import datetime, timezone
from .agents import ROLES, run_agent_turn, run_coordinator

def resolve_initial_agents(task):
    latest = task.rsplit("LATEST USER MESSAGE:", 1)[-1] if "LATEST USER MESSAGE:" in task else task
    direct = [name for name in ROLES if re.search(r"@" + re.escape(name) + r"\\b", latest, re.I)]
    if re.search(r"@team\\b", latest, re.I):
        return list(ROLES)
    return direct or ["lead_researcher"]

def execute(client, task, models, max_calls=50, max_tokens=500):
    if max_calls not in (6, 10, 12, 16, 50, 100, 200, 500):
        raise ValueError("max_calls must be one of 6, 10, 12, 16, 50, 100, 200 or 500")
    started = time.perf_counter()
    model = models.get("researcher") or next(iter(models.values()))
    report = {
        "task": task,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "limits": {"max_calls": max_calls, "max_tokens_per_call": max_tokens},
        "conversation": [],
        "coordination": {"style": "agent-directed, shared-transcript conversation", "turn_limit": max_calls - 1, "agent_roster": list(ROLES), "directly_addressed": []},
    }

    # One opening message starts the conversation. From there, agents choose
    # recipients; the queue is a routing mechanism, not a prescribed round.
    # Direct mentions let the user address one specialist or the whole team.
    direct = [name for name in ROLES if re.search(r"@" + re.escape(name) + r"\b", task, re.I)]
    if re.search(r"@team\b", task, re.I):
        direct = list(ROLES)
    pending = deque(direct or ["lead_researcher"])
    queued = set(pending)
    report["coordination"]["directly_addressed"] = list(pending)
    turns_by_agent = {role: 0 for role in ROLES}
    calls_used = 0
    while pending and calls_used < max_calls - 1:
        role = pending.popleft()
        queued.discard(role)
        turns_by_agent[role] += 1
        try:
            result = run_agent_turn(client, role, task, report["conversation"], models.get(role, model), max_tokens)
            status = "ok"
        except Exception as exc:
            result = {"message": f"{type(exc).__name__}: {exc}", "to": [], "protocol_valid": False}
            status = "error"
        calls_used += 1
        recipients = result.get("to", [])
        if "team" in recipients:
            recipients = [name for name in ROLES if name != role]
        recipients = [name for name in recipients if name in ROLES and name != role]
        report["conversation"].append({
            "sequence": len(report["conversation"]) + 1,
            "from": role,
            "to": recipients if recipients else "conversation ended",
            "status": status,
            "text": result.get("message", ""),
            "protocol_valid": result.get("protocol_valid", False),
            "latency_seconds": result.get("latency_seconds"),
            "model": result.get("model", models.get(role, model)),
        })
        for recipient in recipients:
            if recipient not in queued:
                pending.append(recipient)
                queued.add(recipient)

    report["coordination"]["pending_recipients_at_limit"] = list(pending)
    report["coordination"]["turns_by_agent"] = turns_by_agent
    report["coordination"]["stop_reason"] = "agent discussion ended" if not pending else "call budget reached"
    final = {"status": "skipped"}
    if calls_used < max_calls:
        try:
            final = {"status": "ok", **run_coordinator(client, task, report["conversation"], models.get("judge", model), max_tokens)}
        except Exception as exc:
            final = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        calls_used += 1
    report["final_summary"] = final
    report["calls_attempted"] = calls_used
    report["duration_seconds"] = round(time.perf_counter() - started, 3)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    os.makedirs("runs", exist_ok=True)
    filename = "runs/arena-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    report["report_file"] = filename
    with open(filename, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    return report
