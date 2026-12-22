"""Optional PydanticAI transport for NVIDIA's OpenAI-compatible Chat Completions API.

This adapter exposes the same synchronous chat contract as NvidiaClient.
Each call creates one Agent.run request, disables retries in PydanticAI and
the underlying OpenAI SDK, and closes its HTTP client.
"""
import asyncio
import time
from openai import OpenAI
from pydantic import BaseModel


class NvidiaPydanticClient:
    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        # Model discovery uses this metadata-only client; inference uses PydanticAI.
        self.client = OpenAI(api_key=api_key, base_url=self.base_url, timeout=90, max_retries=0)

    async def _chat_async(self, model: str, system: str, user: str,
                          max_tokens: int, temperature: float,
                          reasoning_budget: int, output_schema=None):
        from openai import AsyncOpenAI
        from pydantic_ai import Agent
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.profiles.openai import OpenAIModelProfile
        from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

        sdk_client = AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url,
            timeout=120,
            max_retries=0,
        )
        try:
            profile = OpenAIModelProfile(openai_chat_supports_max_completion_tokens=False)
            provider = OpenAICompatibleProvider(
                "nvidia",
                openai_client=sdk_client,
                profile=profile,
            )
            model_instance = OpenAIChatModel(model, provider=provider)
            agent = Agent(model_instance, output_type=output_schema or str, retries=0)
            result = await agent.run(
                user,
                instructions=system,
                model_settings={
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "max_retries": 0,
                    "extra_body": {
                        "reasoning_budget": reasoning_budget,
                        **({"response_format": {"type": "json_object"}}
                           if output_schema is None and "Return ONLY one valid JSON object" in system else {}),
                    },
                },
            )
            usage = result.usage
            response = result.response
            output = result.output
            return {
                "text": (output.model_dump_json() if isinstance(output, BaseModel) else output.strip()) if isinstance(output, (str, BaseModel)) else "",
                "model": model,
                "finish_reason": getattr(response, "finish_reason", None),
                "refusal": None,
                # PydanticAI RunUsage uses input_tokens/output_tokens.
                # Keep legacy aliases as a compatibility fallback.
                "prompt_tokens": getattr(usage, "input_tokens", getattr(usage, "request_tokens", None)),
                "completion_tokens": getattr(usage, "output_tokens", getattr(usage, "response_tokens", None)),
                "retry_count": 0,
            }
        finally:
            await sdk_client.close()

    def chat(self, model: str, system: str, user: str, max_tokens: int = 1800,
             temperature: float = 0.25, reasoning_budget: int | None = None, output_schema=None):
        """Make exactly one PydanticAI run; orchestration owns any retry policy."""
        if reasoning_budget is None:
            reasoning_budget = min(384, max(128, max_tokens // 4))
        reasoning_budget = max(0, min(int(reasoning_budget), max(0, max_tokens - 256)))
        started = time.perf_counter()
        result = asyncio.run(self._chat_async(
            model, system, user, max_tokens, temperature, reasoning_budget, output_schema
        ))
        result["latency_seconds"] = round(time.perf_counter() - started, 3)
        result["attempts"] = [{
            "attempt": 1,
            "requested_tokens": max_tokens,
            "reasoning_budget": reasoning_budget,
            "finish_reason": result["finish_reason"],
            "has_content": bool(result["text"]),
            "refusal": result["refusal"],
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
        }]
        return result
