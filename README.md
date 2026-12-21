# NVIDIA Agent Arena

A $0-first, NVIDIA-powered multi-agent engineering organization. It borrows useful operating principles associated with Elon Musk's engineering approach—first-principles reasoning, questioning requirements, deleting unnecessary work, simplifying, accelerating, and automating last—without copying unhealthy work-culture practices. No paid-provider fallback or automatic billing.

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

## The organization: six divisions, thirteen owners

The team is not a stack of generic "researcher" agents. Each role owns a specific outcome. The organization is flat: agents can message one another directly, challenge the mission commander, and route work across divisions without waiting for a manager.

| Division | Agents | Ownership |
|---|---|---|
| **Mission Control** | Mission Commander, Chief Engineer, Integration Synthesizer | Mission outcome, architecture coherence, final decisions and integration |
| **First Principles** | Requirements Challenger, First-Principles Engineer, Science & Intelligence Lead, Mechanism Engineer | Challenge assumptions, derive fundamentals, gather knowledge leads, explain mechanisms |
| **Engineering** | Systems Architect, Solution Design Engineer | System boundaries, interfaces, candidate designs and implementation plans |
| **Operations** | Process & Operations Engineer | Bottlenecks, deployment, resources, cost and operational process |
| **Test & Reliability** | Test & Experiment Engineer, Verification & Reliability Engineer | Falsification tests, evidence audits, controls, reliability and failure modes |
| **Adversarial** | Red Team | Independent attack on assumptions, designs and failure cases |

### How work flows

1. **Mission Commander** turns the user's request into a measurable mission and routes ownership.
2. **Requirements Challenger** questions assumptions before the team starts building.
3. **First Principles** derives the problem from fundamentals and finds relevant knowledge.
4. **Engineering** creates the smallest coherent design and identifies implementation work.
5. **Operations** removes process bottlenecks and identifies practical deployment constraints.
6. **Test & Reliability** defines how the design can fail and how claims will be verified.
7. **Red Team** attacks the plan independently.
8. **Integration Synthesizer** combines decisions, evidence, disagreements and next actions.

This is not a mandatory fixed-round sequence. Agents share a transcript, choose recipients, can re-enter the discussion when routed a message, and can stop when they have nothing useful to add.

### Bounded autonomous mission backlog

Agents can now propose concrete work packages while they reason together. Each package must have:
- One exact specialist owner.
- A concise title and bounded description.
- A testable acceptance criterion.
- A priority (high, normal, or low).

The engine validates owners, rejects malformed or duplicate tasks, limits each agent to two proposals per contribution, and caps the mission backlog at 30 items. Assigned specialists receive their work packages as context. The full task board appears in the final report and GitHub issue reply, including which contribution addressed each package.

A received contribution is **not proof of completion**. Work packages are marked as needing verification; the team must not describe proposed code, research or tests as executed. The call budget remains a hard ceiling, including the final synthesis.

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

### Mission quality diagnostics (zero additional inference)

Every completed mission now receives deterministic process diagnostics in its JSON report. The checks cover agent response protocol, execution errors, whether cited [R#] references exist in the retrieved-paper list, task-package completeness, verification discipline, internet-tool limits, total inference-call limits, and final-summary availability.

These are trace-integrity and process checks—not a semantic accuracy score and not proof that an agent's claims are true. They use no extra NVIDIA calls, paid APIs, or external evaluation service. The next step is a curated set of human-reviewed missions to benchmark actual answer quality before adopting a larger evaluation framework.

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

- 50 calls (default): at most 49 agent messages plus final synthesis.
- 100 / 200 / 500: larger hard ceilings.
- 16 / 12 / 10 / 6: compact runs.
- A call ceiling is not a target and does not increase NVIDIA's quota. Free-tier model quotas and rate limits vary.

## Important limitations

- The agents are separate model API calls, not continuously thinking minds.
- Agents have bounded read-only web search, public page retrieval, scholarly metadata, public knowledge, GitHub discovery, and Hugging Face discovery. They do not yet download and inspect full paper PDFs, run experiments, or execute generated code. Agents can propose code and tests, but must not claim those were performed.
- Treat outputs as hypotheses and plans until independently verified.
- No paid-provider fallback, automatic billing, purchases, or background agent loop.
- 500 is an application ceiling, not unlimited free inference.
- Reports are retained as Actions artifacts for 7 days.
- Never print, commit, or share the API key.

## Local use

Python 3.10+ and an NVIDIA API key are required.

```bash
python -m pip install -r requirements.txt
cp .env.example .env
python -m arena.cli selftest
python -m arena.cli run "Your mission" --auto-model --max-calls 50
```
