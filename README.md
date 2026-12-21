# NVIDIA Agent Arena

A GitHub-hosted experiment harness for a real multi-agent workflow using NVIDIA-hosted NIM chat-completions models.

## Run it from GitHub (one secret only)
1. Open **Settings → Secrets and variables → Actions** in this repository.
2. Create a repository secret named `NVIDIA_API_KEY` and paste your NVIDIA API key there. Never put the key in a file or chat.
3. Open **Actions → NVIDIA Agent Arena → Run workflow**.
4. Enter a task and choose the call/token limits. The workflow discovers an available model automatically, runs the agents, and uploads a JSON report as a workflow artifact.

No model IDs or other secrets are required for the GitHub workflow. Automatic model selection is a best-effort choice from the models visible to the key; availability and compatibility are ultimately controlled by NVIDIA.

## Workflow
1. Researcher, Solver, Skeptic and Verifier run as four concurrent specialist calls.
2. Critic reviews their outputs for contradictions, unsupported claims and missing tests.
3. Judge synthesizes a final answer and records uncertainty.

The default run uses 6 calls: 4 specialists + 1 critic + 1 judge. The call cap can be reduced to 4 or 5. The same automatically selected model is used for all roles; role prompts differ, but they are not independent models.

## Local use
- Python 3.10+
- NVIDIA API key from https://build.nvidia.com/
- Network access

```bash
python -m pip install -r requirements.txt
cp .env.example .env
```

Set `NVIDIA_API_KEY` in `.env`. For local automatic selection:
```bash
python -m arena.cli selftest
python -m arena.cli models
python -m arena.cli run "Design a robust method to detect fabricated historical citations." --auto-model
```

For different models per role, set the five `AGENT_MODEL_*` variables in `.env` and omit `--auto-model`.

## Limits and safety
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- NVIDIA hosted model availability, rate limits and trial quotas vary; this is not unlimited inference.
- GitHub Actions runs only when manually triggered for live inference. Ordinary pushes/PRs run offline self-tests only.
- The workflow stores the experiment JSON as a downloadable artifact for 7 days.
- Never print, commit, or share the API key. GitHub masks configured secrets in logs, but the code also avoids printing it.

## Current limitations
- Agents do not browse the web or execute arbitrary tools.
- The judge is not a truth oracle.
- No persistent memory or autonomous background loop.
- Automatic model selection is heuristic; some listed models may not support chat completions.
