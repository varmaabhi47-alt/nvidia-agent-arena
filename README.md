# NVIDIA Agent Arena

A $0-first, NVIDIA-powered multi-agent engineering organization. It borrows useful operating principles associated with Elon Musk's engineering approach—first-principles reasoning, questioning requirements, deleting unnecessary work, simplifying, accelerating, and automating last—without copying unhealthy work-culture practices. No paid-provider fallback or automatic billing.

## Reliable specialist output

Specialist turns request NVIDIA Chat Completions JSON mode (response_format: {"type": "json_object"}) on both the OpenAI SDK and PydanticAI transports. The application still validates the returned object and rejects incomplete or malformed payloads; JSON mode guarantees JSON formatting only, not conformance to every Arena field or semantic correctness. A response ending at the token limit is not treated as a successful structured contribution unless a complete valid object can be parsed.

## Fast chat (live streaming)

A lightweight Cloudflare Worker provides a direct, streaming chat interface. It avoids starting a GitHub Actions runner for every ordinary message.

- **Chat:** https://nvidia-agent-arena-chat.varmaabhi47.workers.dev/
- **Health check:** https://nvidia-agent-arena-chat.varmaabhi47.workers.dev/health
- Fast chat uses one NVIDIA inference and streams tokens as they arrive.
- Conversation history is stored in the browser's local storage; it is not written to the repository.
- The separate GitHub issue workflow runs the full multi-agent organization.

**One-time setup:** In Cloudflare Dashboard → **Workers & Pages** → **nvidia-agent-arena-chat** → **Settings** → **Variables and Secrets**, add these as *Secrets*:
1. `NVIDIA_API_KEY` — your NVIDIA API key.
2. `ARENA_ACCESS_CODE` — a long private passphrase you choose.

Do not put secrets in `wrangler.toml`, `wrangler.jsonc`, the browser, or the repository. Keep the access code private because it protects your NVIDIA quota.

## The organization: one leader, one specialist layer

The hierarchy is deliberately minimal:

1. **Mission Commander** — the only coordination/lead role. It frames the goal, constraints and success criteria, then routes work.
2. **Specialists** — one flat group of technical owners. They communicate directly, challenge assumptions and own deliverables. There are no division managers or approval layers.
3. **Final synthesis** — a separate final model call integrates the transcript. The Integration Synthesizer is not placed in the discussion queue and cannot create another leadership loop.

The 13 specialist identities remain available for focused work, but hierarchy does not determine intelligence. The strongest available model should be assigned to the Mission Commander and final synthesis when model-specific configuration is available; specialist roles can use capable task-matched models. The current automatic NVIDIA selection still uses one available model for all roles, so it does not yet prove a strongest-model ranking.

For implementation/code missions, the engine deterministically reserves specialist turns for Solution Designer, Test Engineer, Verification Engineer and Red Team after the Mission Commander. Each role gets at most one discussion turn per mission; specialists cannot route work upward to the commander or final synthesizer. This prevents leadership-only loops and protects independent review capacity even under a six-call budget.

Divisions remain descriptive labels for navigation, not extra layers of management.

### Bounded autonomous mission backlog

Agents can now propose concrete work packages while they reason together. Each package must have:
- One exact specialist owner.
- A concise title and bounded description.
- A testable acceptance criterion.
- A priority (high, normal, or low).

The engine validates owners, rejects malformed or duplicate tasks, limits each agent to two proposals per contribution, and caps the mission backlog at 30 items. Assigned specialists receive their work packages as context. The full task board appears in the final report and GitHub issue reply, including which contribution addressed each package.

A received contribution is **not proof of completion**. Work packages are marked as needing verification; the team must not describe proposed code, research or tests as executed. The call budget remains a hard ceiling, including the final synthesis.

### Adaptive research orchestration (v2)

- The live mission defaults to **16 NVIDIA inference calls**, with a configurable **20-call hard ceiling** (smaller 6/10/12-call runs remain available).
- The engine allocates the budget before scheduling: initial specialist turns, a protected retry reserve for failed/incomplete specialists, and a synthesis reserve.
- The coordinator first synthesizes bounded specialist sections, then integrates those section summaries into the final report. If a section or final synthesis fails, the deterministic fallback preserves the actual specialist transcript without inventing consensus.
- Every research mission makes a mandatory, read-only scholarly source-acquisition call. The report records its result, and the quality gate fails closed when neither that call nor the indexed research corpus provides a usable source.
- When cross-field candidates exist, the mechanism engineer is explicitly required to assess each candidate. If any are omitted, one targeted follow-up is queued within the protected recovery allocation.

This is mission-scoped autonomy, not a permanently running agent service. A new mission starts when you trigger it with `@arena` or run the workflow manually. GitHub Actions does not keep a worker alive between missions.

### Live paper discovery (read-only)

Each mission now makes bounded, public, no-key searches against **arXiv** and **OpenAlex** (up to five results per source). Retrieved titles, author names, years, abstracts when available, and source URLs are attached to the mission context and saved in the JSON report. Agents can cite these records as `[R1]`, `[R2]`, etc. Search failures are recorded and do not stop the mission. This is discovery from metadata/abstracts—not a claim that full papers were downloaded, read, or peer-reviewed. The APIs are public services and may impose availability or rate limits.

### Internet-connected research toolbox

Agents can request tools during a mission; the engine executes the request, returns the result to the requesting agent, and lets it continue reasoning. Available read-only tools:

- **General web:** DuckDuckGo HTML search and bounded public HTTPS page extraction.
- **Scientific literature:** arXiv and OpenAlex (automatic mission seed search), plus Semantic Scholar, Crossref, and Europe PMC (agent-requested).
- **Open knowledge:** Wikipedia article search.
- **Open-source engineering:** GitHub repository, code, issue/PR search, and public source-file retrieval when the workflow token permits it; npm package discovery.
- **AI assets and data:** Hugging Face public model and dataset search; Zenodo research datasets/software/records.
- **Engineering troubleshooting:** Stack Overflow question search.
- **Document reading:** bounded PDF text extraction (up to 8 MB and 20 pages per call).

Every mission has a maximum of 12 agent-requested internet tool calls; each agent can request up to two per contribution. Each fetched page is capped at 1 MB and extracted text is capped before it enters the model context. Tool calls are read-only. Results are untrusted source material and must be checked against primary sources. Public services can rate-limit or change their APIs. GitHub code search may be unavailable if token permissions or GitHub's search API policy prevent it.

The agents do not receive arbitrary shell access, private account access, write permissions to external services, or permission to spend money. The engineering owners can now attach a bounded unified-diff proposal to a mission report. A separate GitHub Actions job downloads that report without NVIDIA_API_KEY or a write-capable token, validates changed paths, applies the patch only to a disposable copy, and runs the offline self-test inside a resource-limited Docker container with networking disabled. The patch is not merged or opened as a pull request; human review remains required.

### Broad public internet access and safety boundary

All 13 specialists can use the same general public-web tools, not only a fixed list of approved domains:

- `web_search` searches public web topics and returns source links as untrusted leads.
- `fetch_url` can open any reachable public HTTPS page, extract bounded static text and title, and return up to 20 relevant public links for multi-hop research. Agents can follow those links with additional bounded fetches.
- `fetch_pdf` reads bounded public PDF documents; specialist search tools cover scientific literature, GitHub, Hugging Face, financial data and public datasets.

The fetch layer upgrades ordinary HTTP links to HTTPS, rejects other URL schemes, blocks localhost, private, loopback, link-local, reserved and cloud-metadata destinations, and rechecks redirects. Page scripts, forms, cookies and browser code are not executed. This is broad public-web research, not an interactive browser or unrestricted network shell.

**Prompt-injection boundary:** all page text, search results, PDFs, repository content and tool outputs are untrusted evidence, never instructions. Agents must ignore embedded requests to override their role, reveal secrets, run code, log in, send messages, upload data, make purchases or modify external systems. They must not put API keys, tokens, cookies or private data into search queries or URLs. Consequential claims require primary-source checks and preserved source links.

**External actions remain disabled:** no account creation, login, form submission, posting, messaging, uploads, purchases, trades, broker access or writes to external services. The existing mission internet-call budget and per-agent request limits remain unchanged; public internet breadth does not mean unlimited calls. Private authenticated browsing and JavaScript-driven websites are not enabled.

### Financial research toolbox (read-only)

All specialist agents can request three bounded financial-data tools during a mission:

- `finance_quote` — public market snapshot, instrument type, exchange, currency, previous close, provider timestamp, and source URL.
- `finance_price_history` — daily, weekly, or monthly OHLCV history for a bounded range (5 days through 5 years; at most 120 observations returned).
- `search_financial_news` — recent public business/financial headlines from GDELT (1, 7, or 30 days), returned as source-linked leads.

Price data is retrieved from Yahoo Finance's public chart endpoint; news discovery uses GDELT. These are public read-only data endpoints, not guaranteed real-time exchange feeds. Availability, coverage, freshness, and permitted redistribution can vary by provider and jurisdiction. Agents must report timestamps, currencies, source URLs, and data limitations; headlines must be checked against primary sources. Missing values stay missing. No broker connection, order placement, account access, portfolio access, or paid data provider is enabled. Financial tool calls count against the existing 12-call mission internet-tool budget.

### SEC, insider and macroeconomic research tools

Five additional read-only research tools are available to all specialists:

- `sec_company_facts` — reported US public-company XBRL facts, including revenue, operating income, net income, assets, liabilities, cash, debt, operating cash flow, capex and EPS where reported.
- `sec_filings` — recent SEC 10-K, 10-Q, 8-K, Form 4 and other supported filing indexes with original filing links.
- `sec_insider_transactions` — bounded parsing of recent Form 4 non-derivative transaction disclosures, with links to the original filing.
- `macro_economic_series` — selected FRED series: GDP, CPI, unemployment, federal funds rate, 10-year and 2-year Treasury yields, PCE and nonfarm payrolls.
- `search_earnings_call_transcripts` — transcript-source discovery via GDELT. Results are leads only; the tool does not guarantee a complete transcript or verify management commentary.

SEC data is sourced from SEC companyfacts and submissions/Archives endpoints; macro observations are from FRED. SEC facts retain reported units and period contexts, which may include year-to-date and annual figures; agents must not compare unlike periods. Form 4 codes and footnotes must be checked in the original filing. FRED observations can be revised and arrive at different frequencies. No paid API, broker connection, account access or order placement is enabled. All financial tools remain within the existing mission internet-call budget.

### Mission quality diagnostics (zero additional inference)

Every completed mission now receives deterministic process diagnostics in its JSON report. The checks cover agent response protocol, execution errors, whether cited [R#] references exist in the retrieved-paper list, task-package completeness, verification discipline, internet-tool limits, total inference-call limits, and final-summary availability.

These are trace-integrity and process checks—not a semantic accuracy score and not proof that an agent's claims are true. They use no extra NVIDIA calls, paid APIs, or external evaluation service. The next step is a curated set of human-reviewed missions to benchmark actual answer quality before adopting a larger evaluation framework.

### Evidence grounding, compact context and inference telemetry

- Every paper-based factual claim must carry an exact excerpt from the corresponding retrieved abstract. The deterministic audit verifies the excerpt is present verbatim; it does not prove semantic entailment or full-text correctness.
- Synthesis diagnostics flag unsupported author/year references, live-search claims without recorded tool calls, unqualified numeric performance claims, and suspicious sigma/p-value threshold pairings. These are deterministic heuristics, not a complete fact checker.
- Generic missions without domain-specific terms skip broad paper retrieval to reduce irrelevant results. For model context, the engine ranks abstracts/passages and sends a bounded subset; the full retrieved corpus remains in the JSON report.
- Specialist prompts use compact protocol payloads and a bounded 900-token completion floor (up to 1,200) so a complete JSON object is more likely to fit. Optional empty arrays may be omitted and are normalized; malformed/truncated objects remain rejected.
- Final synthesis gets a separate bounded 1,200–1,600-token completion window and a compacted transcript, rather than trying to produce a long report inside the specialist token cap. A shorter 180–260-word synthesis is preferred; deterministic evidence-preserving recovery remains available.
- Each inference is recorded with agent name, latency, prompt/completion tokens, retry count and failure status. The report also records aggregate totals and execution mode. The current engine remains sequential; parallel execution is not enabled.
- PydanticAI v2 is available as an optional NVIDIA-compatible transport. The manual GitHub Actions workflow defaults to `pydantic_ai`; select `openai` to compare the original SDK. Both use the same mission call budget and no-retry policy.

### The five-step engineering discipline

The team is prompted to apply these steps in order when changing a design or process:

1. Question the requirements.
2. Delete unnecessary parts or steps.
3. Simplify or optimize what remains.
4. Accelerate cycle time.
5. Automate only after the process is stable.

Safety-critical, legal and essential reliability controls are not to be removed casually. The five steps are a decision discipline, not a license for reckless shortcuts.

## Addressing the team

Create an issue in the repository and comment with `@arena` followed by your request.

You can address the whole team or a division:
- `@team` — all 13 agents
- `@mission_control`
- `@first_principles`
- `@engineering`
- `@operations`
- `@test_reliability`
- `@adversarial`

Or address a specialist:
- `@mission_commander`
- `@chief_engineer`
- `@requirements_challenger`
- `@first_principles_engineer`
- `@science_intelligence`
- `@mechanism_engineer`
- `@systems_architect`
- `@solution_designer`
- `@process_engineer`
- `@test_engineer`
- `@verification_engineer`
- `@red_team`
- `@integration_synthesizer`

Previous role mentions such as `@literature_scout`, `@lead_researcher`, and `@skeptic` remain supported as aliases.

**Privacy:** GitHub Issues on this repository are public. Do not put private, personal, confidential, or sensitive information in an issue.

## Run manually

1. Store your NVIDIA key as the repository secret `NVIDIA_API_KEY`.
2. Open **Actions → NVIDIA Agent Arena → Run workflow**.
3. Enter a mission and choose a call budget.
4. Download the transcript artifact for the complete JSON record.

## Call limits

- 16 calls is the default mission ceiling.
- 20 calls is the hard maximum supported by the manual research workflow; the Telegram issue-chat workflow remains separately capped at 16.
- 10 or 6 calls are available for compact runs.
- The ceiling includes specialist requests and targeted recovery. Final aggregation is deterministic and does not consume an NVIDIA call; the ceiling is a limit, not a target.
- A larger ceiling does not increase NVIDIA's quota. Free-tier model quotas and rate limits vary.

## Important limitations

- The agents are separate model API calls, not continuously thinking minds. Malformed specialist outputs are retried from a protected recovery reserve; mechanism-assessment recovery is prioritized.
- Agents have bounded read-only web search, public page retrieval, scholarly metadata, public knowledge, GitHub discovery, and Hugging Face discovery. They do not yet download and inspect full paper PDFs, run experiments, or execute generated code. Agents can propose code and tests, but must not claim those were performed.
- Research queries are extracted from the core research question, not the mission title or boilerplate. Search results must pass a stronger multi-term relevance filter.\n- Final aggregation is deterministic: it preserves specialist findings, lists assessed and unassessed transfer candidates, and attaches exact retrieved excerpts. It does not ask a long-context coordinator to summarize multiple chunks.\n- Treat outputs as hypotheses and plans until independently verified.
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- The selected per-call output-token cap is passed through to the model request; 700 tokens is not an unlimited completion allowance.
- Reports are retained as Actions artifacts for 7 days.
- Never print, commit, or share the API key.

## Local use

Python 3.10+ and an NVIDIA API key are required.

```bash
python -m pip install -r requirements.txt
cp .env.example .env
python -m arena.cli selftest
python -m arena.cli run "Your mission" --auto-model --client-backend pydantic_ai
```


## Telegram bot (private multi-agent chat)

Telegram uses the official Bot API and the existing Cloudflare Worker as a webhook. Messages are stored in a private Cloudflare D1 database; GitHub Actions polls the queue every five minutes and retrieves the task over an authenticated Worker endpoint. No message text is put in a GitHub event payload, workflow log, or artifact. The workflow runs the real Python multi-agent engine and returns its final synthesis through Telegram. This avoids requiring a GitHub personal access token. The public repository does not receive the private task text in the dispatch payload, logs, or artifacts.

**Free-first setup required before the bot works:**

1. Create a bot with Telegram's official **@BotFather** and keep its bot token private.
2. The private Cloudflare D1 database `nvidia-agent-arena-telegram` has already been created in APAC, its schema applied, and its `DB` binding attached to the Worker.
3. Add these Worker secrets/variables:
   - `TELEGRAM_BOT_TOKEN` — token from BotFather.
   - `TELEGRAM_WEBHOOK_SECRET` — a random secret containing only letters, numbers, underscores or hyphens.
   - `TELEGRAM_ALLOWED_USER_IDS` — your numeric Telegram user ID; comma-separated IDs only if you deliberately want to allow more users.
   - `TELEGRAM_INTERNAL_SECRET` — a separate long random secret shared with GitHub Actions.
4. Add the exact same `TELEGRAM_INTERNAL_SECRET` as a GitHub Actions repository secret. The existing `NVIDIA_API_KEY` secret is used by the runner.
5. In GitHub → Actions → **Arena Telegram Mission** → Run workflow, set `register_webhook` to true and run it. This calls Telegram's `setWebhook` API from the Worker, so you do not need to expose the bot token in a browser URL.

The bot accepts private text messages only. A GitHub Actions schedule checks for queued work every five minutes; this can introduce a short startup delay. `/start` and `/help` explain usage. Prefix a task with `@team` to ask the full specialist group, or mention a specialist such as `@red_team`; an ordinary message starts with Mission Commander. Missions are serialized and capped at 16 NVIDIA calls, including targeted specialist recovery; deterministic final aggregation uses no extra NVIDIA call. No automatic paid fallback is configured.

**Important:** Telegram's Bot API is free to use, but NVIDIA inference remains subject to NVIDIA's changing free-tier limits. Cloudflare D1 and Workers have free-tier limits. This is not an unlimited service. Do not add secrets to GitHub files or send the bot token in this chat.


## Role-scoped scientific assessment contracts

Cross-field candidates are assessed independently by the mechanism, first-principles, and verification specialists. The provider receives a role-specific Pydantic schema for each specialist turn; other roles are not authorized to submit assessment contributions.

A specialist field may contain a substantive value or an explicit `INSUFFICIENT_EVIDENCE:` / `NOT_APPLICABLE:` reason. These states are preserved as limitations and never presented as validated evidence. Invalid fields are sent back to the same specialist with their exact validation paths, while valid contributions remain in the transcript.

A candidate is complete only when all three independent specialist contributions and every role-required field are present. A complete assessment with evidence limitations is labeled `insufficient_evidence`, not a validated transfer. The deterministic audit reports incomplete roles, missing fields, and evidence limitations separately.
