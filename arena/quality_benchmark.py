"""Offline regression benchmark for the deterministic Arena quality evaluator.

This validates the evaluator's detection logic. It does not claim semantic model
accuracy and deliberately makes zero NVIDIA/API calls.
"""
import json
from pathlib import Path
from .evaluation import evaluate_report


def run():
    path = Path(__file__).resolve().parent.parent / "eval" / "agent_quality_cases.jsonl"
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not cases:
        raise SystemExit("No quality benchmark cases found")
    failures = []
    for case in cases:
        actual = set(evaluate_report(case["report"])["failed_checks"])
        expected = set(case["expected_failed_checks"])
        if actual != expected:
            failures.append({"id": case["id"], "expected": sorted(expected), "actual": sorted(actual)})
    if failures:
        raise SystemExit("Quality benchmark failed: " + json.dumps(failures, indent=2))
    print(f"PASS: {len(cases)} offline quality-evaluator regression cases; 0 NVIDIA calls")


if __name__ == "__main__":
    run()
