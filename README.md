# NVIDIA Agent Arena

A $0-first, GitHub-hosted multi-agent research team using NVIDIA-hosted NIM chat-completions models. No paid-provider fallback or automatic billing.

## Fast chat (live streaming)

A lightweight Cloudflare Worker provides a direct, streaming chat interface. It avoids starting a GitHub Actions runner for every ordinary message.

- **Chat:** https://nvidia-agent-arena-chat.varmaabhi47.workers.dev/
- **Health check:** https://nvidia-agent-arena-chat.varmaabhi47.workers.dev/health
- Fast chat uses one NVIDIA inference and streams tokens as they arrive. The default model is `nvidia/nemotron-3.5-lightning-30b-a3b`.
- Conversation history is stored in the browser's local storage; it is not written to the repository.
- The separate GitHub issue workflow remains the full 13-agent research mode.

**One-time setup required:** the Worker is deployed, but its NVIDIA credential is not copied from GitHub (GitHub secrets cannot be read back). In Cloudflare Dashboard → **Workers & Pages** → **nvidia-agent-arena-chat** → **Settings** → **Variables and Secrets**, add these as *Secrets*:
1. `NVIDIA_API_KEY` — your NVIDIA API key. You can use the same key as the GitHub Actions secret if you still have it, or create a replacement in NVIDIA Build.
2. `ARENA_ACCESS_CODE` — choose a long private passphrase. Enter this in the chat when prompted. Do not commit or share it.

No key is embedded in the browser or repository. Keep the access code private because it protects your NVIDIA quota from other users.

## Talk to the team in GitHub
1. Open the repository's **Issues** tab and create an issue titled something like **Research chat**.
2. Add a comment beginning with `@arena`, for example: `@arena Investigate whether X could solve Y. Start with the strongest research leads.`
3. The workflow reads the issue discussion, runs the research agents, and posts their conversation and coordinator summary as a reply.
4. Continue the conversation by replying with another `@arena ...` comment. You can address an agent by name (for example, `@literature_scout`, `@red_team`, or `@team`).

**Privacy:** GitHub Issues on this repository are public. Do not put private, personal, confidential, or sensitive information in an issue. The NVIDIA API key remains a GitHub Actions secret and is never posted in comments. If you need private chat, this public-issue interface is not suitable.

## The research team
There are 13 specialist roles, all independently prompted:
- **Lead Researcher** — frames the problem and coordinates inquiry.
- **Literature Scout** — identifies relevant research areas, paper leads, and search terms; never fabricates citations.
- **Domain Mapper** — decomposes the problem across disciplines.
- **Mechanism Hunter** — explores causal mechanisms and explanatory analogies.
- **Methods Scout** — finds candidate algorithms, instruments, methods, and datasets.
- **Cross-Field Analyst** — investigates technically plausible knowledge transfer between fields.
- **Data Analyst** — identifies measurable variables, datasets, statistics, and limitations.
- **Hypothesis Builder** — creates falsifiable hypotheses.
- **Experimental Designer** — proposes controls, metrics, and minimal tests.
- **Red-Team Researcher** — tries to break proposed explanations.
- **Skeptic** — challenges unsupported claims and premature consensus.
- **Evidence Verifier** — separates evidence from inference.
- **Research Synthesizer** — connects useful contributions while preserving disagreement.

The agents share a transcript. They choose whom to address, can speak again when routed a message, and can stop when they have nothing useful to add. This is a sequence of model API calls, not continuously thinking minds. The agents do not currently browse the web or independently retrieve papers; Literature Scout produces leads and search strategies, not verified bibliographies.

## Run manually
1. Store your NVIDIA key as the repository secret `NVIDIA_API_KEY`.
2. Open **Actions → NVIDIA Agent Arena → Run workflow**.
3. Enter a research task and choose a call budget.
4. Download the `nvidia-agent-arena-transcript` artifact for the complete JSON record.

## Call limits
- **50 calls (default):** at most 49 agent messages plus coordinator summary.
- **100 / 200 / 500 calls:** larger hard ceilings.
- **16 / 12 / 10 / 6 calls:** compact runs.
- The configured number is a ceiling, not a target. The discussion can stop earlier. NVIDIA quotas and rate limits vary by model and account; this does not increase NVIDIA's quota or guarantee full use of the ceiling.

## Safety and limitations
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- 500 is a hard application ceiling, not a promise of unlimited/free NVIDIA capacity.
- Agents must not invent papers, citations, datasets, experiments, or results.
- Treat outputs as research hypotheses and leads, not validated discoveries.
- Reports are retained as Actions artifacts for 7 days.
- Never print, commit, or share the API key.

## Local use
Python 3.10+ and a NVIDIA API key are required.

```bash
python -m pip install -r requirements.txt
cp .env.example .env
python -m arena.cli selftest
python -m arena.cli run "Your research task" --auto-model --max-calls 50
```
