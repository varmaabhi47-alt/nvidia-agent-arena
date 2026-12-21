import argparse
import json
import os
import sys
from .config import load_config
from .agents import ROLES

def choose_model(client):
    models = list(client.client.models.list().data)
    if not models:
        raise RuntimeError("NVIDIA returned no models for this API key.")
    excluded = ("embed", "rerank", "guard", "moderation", "reward", "safety")
    candidates = [m.id for m in models if not any(term in m.id.lower() for term in excluded)]
    if not candidates:
        raise RuntimeError("No chat-capable model candidate was found in the NVIDIA model list.")
    preferred = ("instruct", "llama", "qwen", "deepseek", "mixtral", "nemotron")
    candidates.sort(key=lambda model: (not any(term in model.lower() for term in preferred), model.lower()))
    return candidates[0]

def main():
    parser = argparse.ArgumentParser(prog="nvidia-agent-arena")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    commands.add_parser("models")
    run = commands.add_parser("run")
    run.add_argument("task")
    run.add_argument("--max-calls", type=int, choices=(6, 10, 12, 16), default=12)
    run.add_argument("--max-tokens", type=int, choices=(250, 500, 700), default=500)
    run.add_argument("--auto-model", action="store_true", help="Choose an available chat model automatically")
    run.add_argument("--resume-checkpoint", help="Path to a D1-restored mission checkpoint JSON file")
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

    from .engine import execute
    resume_state = None
    if args.resume_checkpoint:
        with open(args.resume_checkpoint, encoding="utf-8") as handle:
            resume_state = json.load(handle)
    lease = None
    checkpoint_callback = None
    job_id = os.getenv("ARENA_JOB_ID")
    lease_token = os.getenv("ARENA_LEASE_TOKEN")
    worker_url = os.getenv("ARENA_WORKER_URL")
    internal_secret = os.getenv("TELEGRAM_INTERNAL_SECRET")
    if job_id and lease_token and worker_url and internal_secret:
        from .durable import DurableMissionLease
        lease = DurableMissionLease(worker_url, internal_secret, job_id, lease_token)
        lease.start()
        checkpoint_callback = lease.checkpoint
    try:
        report = execute(client, args.task, cfg.models, args.max_calls, args.max_tokens,
                         resume_state=resume_state, checkpoint_callback=checkpoint_callback)
        if lease:
            lease.assert_owned()
    finally:
        if lease:
            lease.stop()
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
    print("Full transcript/report:", report["report_file"])

if __name__ == "__main__":
    main()
