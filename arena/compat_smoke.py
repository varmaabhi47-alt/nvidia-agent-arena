"""One-inference NVIDIA API compatibility smoke test for both transports."""
import argparse
import json
import os
import sys


def select_model(client, requested_model):
    if requested_model:
        return requested_model
    models = list(client.models.list().data)
    excluded = ("embed", "rerank", "guard", "moderation", "reward", "safety")
    candidates = [m.id for m in models if not any(x in m.id.lower() for x in excluded)]
    if not candidates:
        raise RuntimeError("No chat-capable model returned by the model-list endpoint.")
    preferred = ("instruct", "llama", "qwen", "deepseek", "mixtral", "nemotron")
    candidates.sort(key=lambda m: (not any(x in m.lower() for x in preferred), m.lower()))
    return candidates[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=("openai", "pydantic_ai"), default="openai")
    args = parser.parse_args()
    key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not key:
        print("FAIL: NVIDIA_API_KEY is not configured.")
        return 2
    base_url = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
    requested_model = os.getenv("NVIDIA_TEST_MODEL", "").strip()

    try:
        from openai import OpenAI
        metadata_client = OpenAI(api_key=key, base_url=base_url, timeout=90, max_retries=0)
        model = select_model(metadata_client, requested_model)
        if args.backend == "pydantic_ai":
            from arena.pydantic_client import NvidiaPydanticClient
            client = NvidiaPydanticClient(key, base_url)
        else:
            from arena.client import NvidiaClient
            client = NvidiaClient(key, base_url)

        result = client.chat(
            model,
            "You are a compatibility test. Follow the user's exact instruction.",
            "Reply with exactly this token and nothing else: NVIDIA_COMPAT_OK",
            max_tokens=700,
            temperature=0,
            reasoning_budget=128,
        )
        content = result.get("text", "")
        output = {
            "status": "pass" if content else "fail",
            "backend": args.backend,
            "model": model,
            "latency_seconds": result.get("latency_seconds"),
            "finish_reason": result.get("finish_reason"),
            "has_content": bool(content),
            "content": content[:300],
            "prompt_tokens": result.get("prompt_tokens"),
            "completion_tokens": result.get("completion_tokens"),
            "inference_calls": 1,
            "retry_count": result.get("retry_count", 0),
        }
        print(json.dumps(output, indent=2))
        if not content:
            print("FAIL: NVIDIA returned no usable text. No retry was attempted.")
            return 1
        if "NVIDIA_COMPAT_OK" not in content:
            print("WARN: response contained text but did not match the requested sentinel.")
        print(f"PASS: one live NVIDIA inference completed through {args.backend}.")
        return 0
    except Exception as exc:
        print(f"FAIL: {type(exc).__name__}: {str(exc)[:500]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
