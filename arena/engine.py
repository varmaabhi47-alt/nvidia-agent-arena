import json
import os
import time
from datetime import datetime, timezone
from .agents import run_specialists, run_discussion, run_critic, run_judge

def execute(client, task, models, max_calls=10, max_tokens=700):
    if max_calls not in (6, 10):
        raise ValueError("max_calls must be 6 (basic) or 10 (full team discussion)")
    started = time.perf_counter()
    report = {
        "task": task,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "limits": {"max_calls": max_calls, "max_tokens_per_call": max_tokens},
        "stages": {},
        "conversation": [],
    }

    drafts = run_specialists(client, task, models, max_tokens)
    report["stages"]["specialists"] = drafts
    for role, item in drafts.items():
        report["conversation"].append({
            "round": 1, "from": role, "to": "team", "status": item.get("status"),
            "text": item.get("text", item.get("error", "")),
        })
    successes = sum(item.get("status") == "ok" for item in drafts.values())
    calls_used = 4

    discussion = {}
    if max_calls >= 10 and successes:
        discussion = run_discussion(client, task, drafts, models, max_tokens)
        report["stages"]["discussion"] = discussion
        for role, item in discussion.items():
            report["conversation"].append({
                "round": 2, "from": role, "to": "team", "status": item.get("status"),
                "text": item.get("text", item.get("error", "")),
            })
        calls_used += 4
    else:
        report["stages"]["discussion"] = {"status": "skipped", "reason": "Use max_calls=10 for peer discussion"}

    critique = {"status": "skipped"}
    if calls_used < max_calls and successes:
        try:
            critique = {"status": "ok", **run_critic(client, task, drafts, discussion, models["judge"], max_tokens)}
        except Exception as exc:
            critique = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        calls_used += 1
    report["stages"]["critic"] = critique
    if critique.get("status") in ("ok", "error"):
        report["conversation"].append({
            "round": 3, "from": "critic", "to": "team", "status": critique.get("status"),
            "text": critique.get("text", critique.get("error", "")),
        })

    final = {"status": "skipped", "reason": "Call cap reached or no specialist succeeded"}
    if calls_used < max_calls and successes:
        try:
            final = {"status": "ok", **run_judge(client, task, drafts, discussion, critique, models["judge"], max_tokens)}
        except Exception as exc:
            final = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        calls_used += 1
    report["stages"]["final"] = final
    if final.get("status") in ("ok", "error"):
        report["conversation"].append({
            "round": 4, "from": "judge", "to": "user", "status": final.get("status"),
            "text": final.get("text", final.get("error", "")),
        })

    report["calls_attempted"] = calls_used
    report["duration_seconds"] = round(time.perf_counter() - started, 3)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    os.makedirs("runs", exist_ok=True)
    filename = "runs/arena-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    report["report_file"] = filename
    with open(filename, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    return report
