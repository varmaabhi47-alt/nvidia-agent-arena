# NVIDIA Agent Arena

A small experiment harness for comparing real multi-agent workflows using NVIDIA-hosted NIM chat-completions models.

## Workflow
1. Researcher, Solver, Skeptic and Verifier run as four concurrent specialist calls.
2. Critic reviews their outputs for contradictions, unsupported claims and missing tests.
3. Judge synthesizes a final answer and records uncertainty.

These are separate model calls with role-specific instructions. If all roles use the same model ID, they are not independent models. Configure different model IDs to compare model diversity.

## Requirements
- Python 3.10+
- An NVIDIA API key from https://build.nvidia.com/
- Network access for live API calls

NVIDIA NIM exposes an OpenAI-compatible API. Default base URL:
`https://integrate.api.nvidia.com/v1`

Hosted model availability, rate limits and trial quotas vary. This project does not assume unlimited inference or make paid-provider fallbacks.

## Install
```bash
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env`, then add your API key and model IDs. Never commit `.env`.

```env
NVIDIA_API_KEY=nvapi-your-key
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
AGENT_MODEL_RESEARCHER=your-current-model-id
AGENT_MODEL_SOLVER=your-current-model-id
AGENT_MODEL_SKEPTIC=your-current-model-id
AGENT_MODEL_VERIFIER=your-current-model-id
AGENT_MODEL_JUDGE=your-current-model-id
```

Use the current NVIDIA API catalog for valid model IDs. Model IDs and access can change.

## Commands
Offline self-test (no API calls):
```bash
python -m arena.cli selftest
```

List models accessible to your API key:
```bash
python -m arena.cli models
```

Run an experiment:
```bash
python -m arena.cli run "Design a robust method to detect fabricated historical citations."
```

Bound calls and output size:
```bash
python -m arena.cli run "Evaluate this hypothesis" --max-calls 6 --max-tokens 500
```

Default run: 4 parallel specialist calls + 1 critic + 1 judge = 6 calls. The local call cap is not a provider quota guarantee. Runs are saved under `runs/`.

## Cost and safety
- No paid fallback providers.
- No automatic billing or purchases.
- No background jobs; calls happen only when you run a command.
- Use a small `--max-tokens` value and respect your NVIDIA account's limits.
- Keep API keys in local `.env` only.

## Current limitations
- Agents do not browse the web or execute arbitrary tools.
- The judge is not a truth oracle.
- No persistent memory or autonomous background loop.
- Quality benchmarking requires human-labelled test cases.
