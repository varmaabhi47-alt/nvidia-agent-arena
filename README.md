# NVIDIA Agent Arena

A GitHub-hosted multi-agent experiment using NVIDIA-hosted NIM chat-completions models.

## Run from GitHub
1. Store your NVIDIA key as the repository secret `NVIDIA_API_KEY`.
2. Open **Actions → NVIDIA Agent Arena → Run workflow**.
3. Enter the task. Keep **10 calls** for the full team discussion, or choose 6 for the basic panel.
4. Open the run logs to watch every reply, or download the JSON artifact **nvidia-agent-arena-transcript** for the complete conversation.

## Full discussion workflow (10 calls)
1. Researcher, Solver, Skeptic and Verifier independently respond in parallel (4 calls).
2. Each specialist reads the other three first-round replies and writes a second-round response (4 calls).
3. Critic audits the first and second rounds (1 call).
4. Judge synthesizes the discussion and unresolved disagreements (1 call).

The JSON report preserves every full response in chronological conversation entries, including sender, recipient, round and status. The workflow also prints the full transcript in the Actions logs.

The same automatically selected model is used for all roles; the role prompts differ, but these are not separate independent models.

## Call limits
- **10 calls:** full peer discussion, critic and judge.
- **6 calls:** first-round panel, critic and judge; no peer reply round.
- Token limit applies per call. NVIDIA rate limits and free-tier quotas vary.

## Safety and limitations
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- Agents do not browse the web or execute arbitrary tools.
- The Judge is not a truth oracle; treat outputs as hypotheses requiring verification.
- Reports are retained as GitHub Actions artifacts for 7 days.
- Never print, commit, or share the API key.

## Local use
Python 3.10+ and a NVIDIA API key are required.

```bash
python -m pip install -r requirements.txt
cp .env.example .env
python -m arena.cli selftest
python -m arena.cli run "Your research task" --auto-model --max-calls 10
```
