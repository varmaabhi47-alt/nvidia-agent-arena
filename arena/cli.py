import argparse
import sys
from .config import load_config

def main():
    parser = argparse.ArgumentParser(prog="nvidia-agent-arena")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("selftest")
    commands.add_parser("models")
    run = commands.add_parser("run")
    run.add_argument("task")
    run.add_argument("--max-calls", type=int, default=6)
    run.add_argument("--max-tokens", type=int, default=700)
    args = parser.parse_args()

    if args.command == "selftest":
        from .selftest import run_tests
        run_tests()
        return

    cfg = load_config()
    if not cfg.api_key:
        sys.exit("NVIDIA_API_KEY is missing. Add it to .env; never paste it into chat.")
    from .client import NvidiaClient
    client = NvidiaClient(cfg.api_key, cfg.base_url)

    if args.command == "models":
        for model in client.client.models.list().data:
            print(model.id)
        return

    if not all(cfg.models.values()):
        sys.exit("Set all five AGENT_MODEL_* values in .env. Use 'models' to inspect accessible model IDs.")
    from .engine import execute
    report = execute(client, args.task, cfg.models, args.max_calls, args.max_tokens)
    final = report["stages"]["final"]
    print("\n=== FINAL ===\n")
    print(final.get("text") or final.get("error") or final.get("reason"))
    print("\nCalls attempted:", report["calls_attempted"])
    print("Duration:", report["duration_seconds"], "seconds")
    print("Report:", report["report_file"])

if __name__ == "__main__":
    main()
