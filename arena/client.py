import time
from openai import OpenAI


class NvidiaClient:
    def __init__(self, api_key: str, base_url: str):
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=90, max_retries=1)

    def chat(self, model: str, system: str, user: str, max_tokens: int = 700, temperature: float = 0.2):
        """Make one bounded recovery attempt for empty or truncated completions."""
        started = time.perf_counter()
        attempts = []
        response = None
        for attempt in range(2):
            requested_tokens = max_tokens if attempt == 0 else min(max(max_tokens + 200, int(max_tokens * 1.5)), 1600)
            retry_note = "" if attempt == 0 else (
                "\n\nRECOVERY: Your previous completion was empty or truncated. "
                "Return a complete, concise response now."
            )
            response = self.client.chat.completions.create(
                model=model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user + retry_note}],
                max_tokens=requested_tokens,
                temperature=temperature,
            )
            choice = response.choices[0] if getattr(response, "choices", None) else None
            message = getattr(choice, "message", None) if choice else None
            content = getattr(message, "content", None) if message else None
            text = content.strip() if isinstance(content, str) else ""
            finish_reason = getattr(choice, "finish_reason", None) if choice else None
            usage = getattr(response, "usage", None)
            attempts.append({
                "attempt": attempt + 1, "requested_tokens": requested_tokens,
                "finish_reason": finish_reason, "has_content": bool(text),
                "refusal": getattr(message, "refusal", None) if message else None,
                "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
                "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
            })
            if text and finish_reason != "length":
                break
        usage = getattr(response, "usage", None) if response else None
        choice = response.choices[0] if response and getattr(response, "choices", None) else None
        message = getattr(choice, "message", None) if choice else None
        content = getattr(message, "content", None) if message else None
        return {
            "text": content.strip() if isinstance(content, str) else "",
            "latency_seconds": round(time.perf_counter() - started, 3),
            "model": model,
            "finish_reason": getattr(choice, "finish_reason", None) if choice else None,
            "refusal": getattr(message, "refusal", None) if message else None,
            "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
            "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
            "attempts": attempts,
            "retry_count": max(0, len(attempts) - 1),
        }
