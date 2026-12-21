# LangGraph and PydanticAI integration status

## Included in this branch

- LangGraph lifecycle: input validation -> existing mission engine -> report integrity check.
- The current specialist scheduler, transcript, call limits, NVIDIA client, bounded retries, and final synthesis are unchanged.
- An optional LangGraph checkpointer can be supplied by a future caller. GitHub Actions remains stateless by default.
- Pydantic typed contracts define specialist messages, tool requests, and task proposals.

## PydanticAI compatibility gate

PydanticAI supports custom OpenAI-compatible endpoints, but this repository has not yet demonstrated that NVIDIA's configured endpoint/model supports the exact structured-output protocol required. This branch therefore does not switch live inference to PydanticAI or add its runtime dependency. No additional model calls or provider fallbacks are introduced.

Before enabling a PydanticAI adapter, a dedicated probe must confirm:
1. structured output validates against AgentTurn;
2. refusals, empty completions, truncation, and HTTP errors remain diagnosable;
3. one logical agent turn stays within the inference-call budget;
4. no paid fallback or alternate provider is activated.

## Next validation stage

Run offline tests and CI first. Then trigger a low-call-budget NVIDIA mission and compare graph-wrapped execution with the existing engine. Only after that should PydanticAI become the live output adapter. This is intentionally incremental, not a wholesale rewrite.
