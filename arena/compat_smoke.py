"""One-inference NVIDIA API compatibility smoke test.

Uses the existing OpenAI-compatible NVIDIA endpoint. It intentionally makes
one chat-completion request and never retries. The model-list request is a
metadata GET, not an inference call.
"""
import json
import os
import sys
import time

from openai import OpenAI


def main() -> int:
    key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not key:
        print("FAIL: NVIDIA_API_KEY is not configured.")
        return 2

    base_url = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
    requested_model = os.getenv("NVIDIA_TEST_MODEL", "").strip()
    client = OpenAI(api_key=key, base_url=base_url, timeout=90, max_retries=0)

    try:
        if requested_model:
            model = requested_model
        else:
            models = list(client.models.list().data)
            excluded = ("embed", "rerank", "guard", "moderation", "reward", "safety")
            candidates = [m.id for m in models if not any(x in m.id.lower() for x in excluded)]
            if not candidates:
                raise RuntimeError("No chat-capable model returned by the model-list endpoint.")
            preferred = ("instruct", "llama", "qwen", "deepseek", "mixtral", "nemotron")
            candidates.sort(key=lambda m: (not any(x in m.lower() for x in preferred), m.lower()))
            model = candidates[0]

        started = time.perf_counter()
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are a compatibility test. Follow the user's exact instruction."},
                {"role": "user", "content": "Reply with exactly this token and nothing else: NVIDIA_COMPAT_OK"},
            ],
            max_tokens=700,
            temperature=0,
            extra_body={"reasoning_budget": 128},
        )
        elapsed = round(time.perf_counter() - started, 3)
        choice = response.choices[0] if response.choices else None
        message = choice.message if choice else None
        content = message.content.strip() if message and isinstance(message.content, str) else ""
        usage = response.usage
        result = {
            "status": "pass" if content else "fail",
            "model": model,
            "latency_seconds": elapsed,
            "finish_reason": choice.finish_reason if choice else None,
            "has_content": bool(content),
            "content": content[:300],
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "completion_tokens": usage.completion_tokens if usage else None,
            "inference_calls": 1,
            "retry_count": 0,
        }
        print(json.dumps(result, indent=2))
        if not content:
            print("FAIL: NVIDIA returned no usable text. No retry was attempted.")
            return 1
        if "NVIDIA_COMPAT_OK" not in content:
            print("WARN: response contained text but did not match the requested sentinel.")
        print("PASS: one live NVIDIA inference completed through the current OpenAI-compatible client.")
        return 0
    except Exception as exc:
        # Do not print request headers, environment values, or credentials.
        print(f"FAIL: {type(exc).__name__}: {str(exc)[:500]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
