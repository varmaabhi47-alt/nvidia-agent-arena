import time
from openai import OpenAI


class NvidiaClient:
    def __init__(self, api_key: str, base_url: str):
        # One SDK request must equal one Arena-budgeted NVIDIA call.
        self.client = OpenAI(api_key=api_key, base_url=base_url, timeout=120, max_retries=0)

    def chat(self, model: str, system: str, user: str, max_tokens: int = 1800,
             temperature: float = 0.25, reasoning_budget: int | None = None, output_schema=None):
        """Issue exactly one observable NVIDIA request; orchestration owns retries."""
        started = time.perf_counter()
        if reasoning_budget is None:
            reasoning_budget = min(384, max(128, max_tokens // 4))
        reasoning_budget = max(0, min(int(reasoning_budget), max(0, max_tokens - 256)))
        response = self.client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            max_tokens=max_tokens,
            temperature=temperature,
            response_format=(
                {"type": "json_schema", "json_schema": {
                    "name": getattr(output_schema, "__name__", "agent_message"),
                    "strict": True,
                    "schema": output_schema.model_json_schema(),
                }} if output_schema is not None else
                ({"type": "json_object"} if "Return ONLY compact valid JSON" in system else None)
            ),
            extra_body={"reasoning_budget": reasoning_budget},
        )
        choice = response.choices[0] if getattr(response, "choices", None) else None
        message = getattr(choice, "message", None) if choice else None
        content = getattr(message, "content", None) if message else None
        usage = getattr(response, "usage", None)
        return {
            "text": content.strip() if isinstance(content, str) else "",
            "latency_seconds": round(time.perf_counter() - started, 3),
            "model": model,
            "finish_reason": getattr(choice, "finish_reason", None) if choice else None,
            "refusal": getattr(message, "refusal", None) if message else None,
            "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
            "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
            "attempts": [{
                "attempt": 1,
                "requested_tokens": max_tokens,
                "reasoning_budget": reasoning_budget,
                "finish_reason": getattr(choice, "finish_reason", None) if choice else None,
                "has_content": bool(content.strip()) if isinstance(content, str) else False,
                "refusal": getattr(message, "refusal", None) if message else None,
                "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
                "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
            }],
            "retry_count": 0,
        }
