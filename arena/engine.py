import json
import os
import time
from datetime import datetime, timezone
from .agents import run_specialists, run_critic, run_judge

def execute(client, task, models, max_calls=6, max_tokens=700):
    if max_calls < 4:
        raise ValueError("max_calls must be at least 4 for the specialist panel")
    started = time.perf_counter()
    report = {
        "task": task,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "models": models,
        "limits": {"max_calls": max_calls, "max_tokens_per_call": max_tokens},
        "stages": {},
    }
    drafts = run_specialists(client, task, models, max_tokens)
    report["stages"]["specialists"] = drafts
    calls_used = 4
    successes = sum(item.get("status") == "ok" for item in drafts.values())

    critique = {"status": "skipped"}
    if calls_used < max_calls and successes:
        try:
            critique = {"status": "ok", **run_critic(client, task, drafts, models["judge"], max_tokens)}
        except Exception as exc:
            critique = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        calls_used += 1
    report["stages"]["critic"] = critique

    final = {"status": "skipped", "reason": "Call cap reached or no specialist succeeded"}
    if calls_used < max_calls and successes:
        try:
            final = {"status": "ok", **run_judge(client, task, drafts, critique, models["judge"], max_tokens)}
        except Exception as exc:
            final = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        calls_used += 1
    report["stages"]["final"] = final
    report["calls_attempted"] = calls_used
    report["duration_seconds"] = round(time.perf_counter() - started, 3)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()

    os.makedirs("runs", exist_ok=True)
    filename = "runs/arena-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
    with open(filename, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    report["report_file"] = filename
    return report
