import time
from openai import OpenAI

class NvidiaClient:
    def __init__(self, api_key: str, base_url: str):
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=90, max_retries=1)

    def chat(self, model: str, system: str, user: str, max_tokens: int = 700, temperature: float = 0.2):
        started = time.perf_counter()
        response = self.client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        usage = getattr(response, "usage", None)
        return {
            "text": response.choices[0].message.content or "",
            "latency_seconds": round(time.perf_counter() - started, 3),
            "model": model,
            "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
            "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
        }
