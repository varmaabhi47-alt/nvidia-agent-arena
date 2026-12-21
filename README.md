# NVIDIA Agent Arena

A GitHub-hosted multi-agent experiment using NVIDIA-hosted NIM chat-completions models.

## Run from GitHub
1. Store your NVIDIA key as the repository secret `NVIDIA_API_KEY`.
2. Open **Actions → NVIDIA Agent Arena → Run workflow**.
3. Enter the task and choose a call budget. **12 calls** is the default; 16 allows a longer conversation.
4. Open the run logs to watch each agent message, or download **nvidia-agent-arena-transcript** for the complete JSON record.

## How the conversation works
There are no prescribed rounds and no requirement that every agent speaks in every round.

- A single opening agent starts the shared conversation.
- Each agent reads the transcript and chooses what to say and who should receive it.
- Agents can address one peer, several peers, or the whole team; they can question, challenge, agree, add evidence requests, or stop.
- The coordinator routes messages to their recipients. An agent may speak again if another agent addresses it, subject to a per-agent safety cap.
- The conversation ends when no agent has requested another response or the call budget is reached.
- A coordinator then summarizes supported points, disagreements and unresolved questions. It does not impose consensus.

This is an event-driven conversation simulation built from separate model API calls, not continuously running minds. The same automatically selected NVIDIA model is used for all roles; the role prompts differ.

## Call limits
- **12 calls:** up to 11 agent messages plus coordinator summary.
- **16 calls:** up to 15 agent messages plus coordinator summary.
- **10 or 6 calls:** shorter conversations.
- Token limit applies per call. NVIDIA rate limits and free-tier quotas vary.

## Safety and limitations
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- Agents do not browse the web or execute arbitrary tools.
- The transcript records actual model responses and routing decisions.
- The coordinator is not a truth oracle; treat outputs as hypotheses requiring verification.
- Reports are retained as GitHub Actions artifacts for 7 days.
- Never print, commit, or share the API key.

## Local use
Python 3.10+ and a NVIDIA API key are required.

```bash
python -m pip install -r requirements.txt
cp .env.example .env
python -m arena.cli selftest
python -m arena.cli run "Your research task" --auto-model --max-calls 12
```
