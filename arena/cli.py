import argparse
import json
import os
import sys
from .config import load_config
from .agents import ROLES

def choose_model(client):
    # Avoid a separate NVIDIA model-list request on every mission. The selected
    # model was verified in the live Arena run; allow an explicit override.
    return os.getenv(
        "ARENA_MODEL",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    ).strip()


def main():
    parser = argparse.ArgumentParser(prog="nvidia-agent-arena")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    commands.add_parser("models")
    run = commands.add_parser("run")
    run.add_argument("task", nargs="?", help="Mission text (or use --task-file for large prompts)")
    run.add_argument("--task-file", help="Read mission text from a UTF-8 file to avoid shell argument-size limits")
    run.add_argument("--max-calls", type=int, choices=(6, 10, 12, 16, 20), default=16)
    run.add_argument("--max-tokens", type=int, default=500)
    run.add_argument("--auto-model", action="store_true", help="Use the default NVIDIA model or ARENA_MODEL override without a discovery request")
    run.add_argument("--client-backend", choices=("openai", "pydantic_ai"),
                     default=os.getenv("ARENA_CLIENT_BACKEND", "openai"),
                     help="Inference transport; OpenAI SDK remains the default")
    args = parser.parse_args()

    if args.command == "selftest":
        from .selftest import run_tests
        run_tests()
        return

    cfg = load_config()
    if not cfg.api_key:
        sys.exit("NVIDIA_API_KEY is missing. Add it as a GitHub Actions secret or to local .env; never paste it into chat.")
    if args.command == "models" or args.client_backend == "openai":
        from .client import NvidiaClient
        client = NvidiaClient(cfg.api_key, cfg.base_url)
    else:
        from .pydantic_client import NvidiaPydanticClient
        client = NvidiaPydanticClient(cfg.api_key, cfg.base_url)

    if args.command == "models":
        for model in client.client.models.list().data:
            print(model.id)
        return

    if args.auto_model:
        selected = choose_model(client)
        cfg.models = {role: selected for role in (*ROLES, "judge")}
        print("Automatically selected available model:", selected)
    elif not all(cfg.models.get(role) for role in ROLES) or not cfg.models.get("judge"):
        sys.exit("Set all AGENT_MODEL_* values or use --auto-model.")

    if bool(args.task) == bool(args.task_file):
        parser.error("provide exactly one of TASK or --task-file")
    task = args.task
    if args.task_file:
        with open(args.task_file, "r", encoding="utf-8") as handle:
            task = handle.read()
    from .engine import execute
    report = execute(client, task, cfg.models, args.max_calls, args.max_tokens)
    print("\n=== LIVE RESEARCH TEAM CONVERSATION ===\n")
    for message in report["conversation"]:
        print(f"\n--- MESSAGE {message['sequence']} | {message['from'].upper()} -> {message['to']} [{message['status']}] ---\n")
        print(message["text"])
    print("\n=== COORDINATOR SUMMARY ===\n")
    print(report["final_summary"].get("text", report["final_summary"].get("error", "Not available")))
    print("\n=== AUTONOMOUS MISSION TASK BOARD ===")
    if report["task_board"]:
        for item in report["task_board"]:
            print(f'[{item["id"]}] {item["priority"].upper()} | {item["owner"]} | {item["status"]} | {item["title"]}')
            print("  Acceptance:", item["acceptance_criteria"])
    else:
        print("No additional work packages were proposed.")
    print("\nCalls attempted:", report["calls_attempted"])
    print("Inference metrics:", json.dumps(report.get("inference_metrics", {}), ensure_ascii=False))
    print("Duration:", report["duration_seconds"], "seconds")
    print("Conversation ended:", report["coordination"]["stop_reason"])
    print("Quality diagnostics:", json.dumps(report.get("quality_diagnostics", {}), ensure_ascii=False))
    print("Full transcript/report:", report["report_file"])
    failed = report.get("quality_diagnostics", {}).get("failed_checks", [])
    if failed:
        print("MISSION QUALITY GATE: FAILED — " + ", ".join(failed), file=sys.stderr)
        sys.exit(2)
    print("MISSION QUALITY GATE: PASSED")

if __name__ == "__main__":
    main()
