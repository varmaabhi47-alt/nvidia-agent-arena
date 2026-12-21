# Agent Arena: productivity and coordination research

Updated: 2026-12-22

## Executive conclusion

The most productive design for this 13-role Arena is not a rigid manager hierarchy and not an unstructured free-for-all. It is a **flat specialist swarm with a lightweight mission commander, a shared compact evidence record, adaptive task routing, and a final-only synthesizer**.

The 12 working specialists should all receive one useful first-pass assignment on ordinary research/engineering missions. The remaining call budget should be spent only on targeted follow-ups that resolve a real dependency, challenge a high-impact claim, verify evidence, or test a design. The thirteenth role (Integration Synthesizer) should not join ordinary discussion; it should integrate the findings once at the end and have one reserved recovery attempt.

## Research findings

### 1. Adaptive task graphs beat fixed pipelines and unstructured chat

The 2026 preprint *Improving the Efficiency of Language Agent Teams with Adaptive Task Graphs* (LATTE) describes a shared evolving coordination graph for task dependencies, assignments and progress. Its reported comparisons found lower token use, wall-clock time, communication and coordination failures while matching or exceeding several fixed and decentralized baselines. This supports using a lightweight task board and dynamically dispatching only ready work, rather than fixed rounds or a manager-mediated chain.

Source: https://arxiv.org/abs/2605.06320

### 2. Parallel, dependency-aware execution reduces idle time

The 2026 DynTaskMAS paper models agent work as a dynamic dependency graph and dispatches ready subtasks asynchronously. It highlights semantic-aware context propagation: send context only to agents whose work depends on it, rather than broadcasting the entire conversation to everyone. Arena already has a task board and direct routing; the next improvement is to keep the first-pass specialist tasks independent and make follow-ups dependency-driven.

Source: https://www.mdpi.com/2079-9292/15/11/2475

### 3. Communication has a measurable cost

A 2025 comparative study reports that its collaborative strategy used materially more tokens than alternatives because of an additional synthesis call; multi-agent configurations also required multiple calls compared with a single-agent baseline. The practical implication is not to eliminate synthesis, but to avoid redundant debate, repeated summaries, broad broadcasts and unnecessary manager turns. Each call should add a distinct deliverable.

Source: https://www.mdpi.com/2079-9292/14/24/4883

### 4. Routing and payload references can improve efficiency

The AWS Bedrock multi-agent collaboration report evaluates parallel coordination, payload referencing and routing. It reports improvements in its handcrafted enterprise scenarios and a latency benefit from selective routing. This supports targeted agent-to-agent replies and compact structured findings rather than forwarding every raw artifact in every prompt. Results are benchmark-specific, not a guarantee for Arena.

Source: https://arxiv.org/abs/2412.05449

### 5. Software agents need explicit isolation and verification

A 2026 empirical study of shared Git workspaces notes the risk of file-level write collisions and investigates coordination through observable actions such as commits, lifecycle changes and test results. A separate 2025/2026 asynchronous software-agent paper describes isolated worktrees, merge-based integration and executable verification. For Arena code tasks, agents should propose bounded patches, while integration and tests—not agent confidence—decide whether a change is accepted.

Sources:
- https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ESEM.2026.18
- https://openreview.net/pdf/da04cdcd4605a33378a12a80ce335bb62583482c.pdf

### 6. NVIDIA reasoning tokens can consume the visible output budget

NVIDIA's model-specific API reference exposes a `reasoning_budget` parameter. NVIDIA documents that reasoning and visible output share the `max_tokens` ceiling for reasoning models; a request can therefore end with `finish_reason=length` before any usable final content appears. The selected Nemotron 3 Nano Omni model supports explicit reasoning-budget control. Arena must allocate a reasoning budget separately from its visible response budget and inspect `finish_reason`.

Sources:
- https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference
- https://huggingface.co/nvidia/Nemotron-3-Nano-Omni-30B-A3B-Reasoning-BF16

## Arena operating protocol

1. **Start the full working team by default.** Explicit @agent or @division routing remains available for narrow tasks. A normal substantial mission activates all 12 working specialists; the final synthesizer remains reserved.
2. **One distinct first-pass deliverable per specialist.** Every role has a unique focus. Avoid asking all agents to produce the same generic answer.
3. **No mandatory rounds.** Agents may route directly to the relevant specialist or stop. No role must wait for a manager's permission to challenge a claim.
4. **At most two follow-up calls by default under a 16-call ceiling.** Follow-ups are for concrete dependencies, conflicting claims, evidence verification, or falsifiable tests—not status updates.
5. **Compact shared context.** Agent prompts receive a bounded recent discussion, not unbounded raw tool output. The synthesizer receives concise specialist findings and research citations.
6. **One final synthesis plus one recovery attempt.** The 16-call ceiling reserves two slots for synthesis. If both model attempts fail, a deterministic evidence-preserving report is generated from completed agent contributions.
7. **Count actual provider requests.** The SDK does not silently retry. Each request is visible to the Arena budget; retries are explicit orchestration decisions.
8. **Quality beats activity.** Agents should state claim, evidence/source, confidence or uncertainty, deliverable, and next action. Empty status updates and duplicate tasks are filtered.

## 16-call budget design

| Stage | Maximum calls | Purpose |
|---|---:|---|
| First-pass specialists | 12 | One call for each working specialist |
| Adaptive follow-ups | 2 | Resolve the highest-value open dependencies |
| Final synthesis | 1 | Integrate evidence, disagreements and next actions |
| Synthesis recovery | 1 | Shorter retry if the first synthesis truncates |
| **Total** | **16** | Hard ceiling on NVIDIA chat requests |

If the user chooses a smaller call ceiling, the scheduler spends the available agent slots first and still reserves synthesis capacity. Specialist calls are one request each; provider retries are disabled in the SDK so the budget is not silently exceeded.

## What to measure

The run report should make these visible:
- Useful specialist completion rate (usable first-pass contributions / specialist calls).
- Unique findings per call (duplicate or near-duplicate claims are waste).
- Evidence coverage (claims with source IDs / externally checkable claims).
- Follow-up yield (whether a follow-up resolves a dependency, disagreement or test).
- Synthesis completeness (all major findings represented, uncertainty retained).
- API efficiency (useful findings per NVIDIA request, prompt/completion tokens, latency).
- Failure recovery rate (missions with completed agent work that still produce a usable final report).

Do not optimize for message count, longest transcript, or maximum agent activity. Optimize for verified progress per API call.

## Limitations

LATTE, DynTaskMAS and related work are research prototypes/preprints or benchmark-specific studies. Their reported gains are not guaranteed to transfer to Arena's model, prompts, API limits or GitHub Actions runtime. The right next step is to benchmark Arena's own mission set with fixed tasks and compare completion quality, source integrity, calls, latency and follow-up yield before making further structural changes.
