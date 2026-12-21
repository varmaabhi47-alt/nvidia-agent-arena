# Telegram Agent Mesh setup

The mesh gives each of the 13 existing Arena roles its own Telegram bot identity. Plain DMs are persistent one-to-one specialist chats stored in D1. `/mission <task>` starts a full multi-agent mission. During missions, agent-to-agent coordination remains in the Python orchestrator's shared transcript; the Worker stores directed-message records in D1 and mirrors contributions to Telegram. Telegram is the user-facing interface, not the agent-to-agent transport.

## Create the 13 bots

Create one bot per role with @BotFather. Use distinct usernames and retain each token privately. Users must open each bot and press **Start** once before that bot can send them private messages.

Required role slugs (exact keys for configuration):

```text
mission_commander
chief_engineer
requirements_challenger
first_principles_engineer
science_intelligence
mechanism_engineer
systems_architect
solution_designer
process_engineer
test_engineer
verification_engineer
red_team
integration_synthesizer
```

## Cloudflare Worker secrets

Set `AGENT_BOTS_JSON` as a Worker secret. It must be a JSON object keyed by the exact role slug. Each value contains the bot token and a unique webhook secret (1-256 characters, letters/numbers/underscore/hyphen):

```json
{
  "mission_commander": {"token":"BOT_TOKEN","webhook_secret":"LONG_RANDOM_SECRET"},
  "chief_engineer": {"token":"BOT_TOKEN","webhook_secret":"LONG_RANDOM_SECRET"}
}
```

Repeat for all 13 roles. Never commit this JSON, paste tokens into issues, or send tokens in ChatGPT.

Worker configuration:
- `NVIDIA_API_KEY` for personal one-to-one replies.
- `TELEGRAM_ALLOWED_USER_IDS` with the Telegram numeric user IDs allowed to use the bots.
- `TELEGRAM_INTERNAL_SECRET` shared with the GitHub Actions secret of the same name.
- `ARENA_GITHUB_TOKEN` with permission to dispatch the `Arena Telegram Mission` workflow (Actions: write).
- D1 binding `DB` pointing to the existing database.
- Optional `CHAT_MODEL`; otherwise the Worker uses its existing default model.
- `ARENA_RUNNER_REF` as a Worker variable. Set it to `feature/telegram-agent-mesh` while validating this branch; change it to the intended production ref only after validation.

## D1 migration and webhook registration

Apply `worker/agent-comms-schema.sql` to the same D1 database bound as `DB`. Then apply `worker/agent-event-idempotency.sql` once; it adds the unique event key to an already-created message table without requiring a database reset. Finally apply `worker/agent-observability.sql` once to create delivery-attempt and per-agent telemetry tables. If the base schema and idempotency migration are already applied, apply only the observability migration. Add `NVIDIA_API_KEY` and `TELEGRAM_INTERNAL_SECRET` as GitHub Actions secrets as well. Deploy the Worker, then run the Telegram workflow with `register_webhook=true` or POST `/internal/agents/register` with the internal bearer secret. Registration reports which bot webhooks were actually accepted.

Each bot uses `https://<worker-host>/telegram/agent/<role-slug>`. The endpoint checks the per-bot Telegram secret header and the existing user allowlist. Registration validates unique bot tokens and webhook secrets, and initializes presence for all 13 roles. Agent jobs are serialized using the existing queue; they do not add another always-on server.

## User experience and collaboration

- DM any bot after pressing Start for a persistent one-to-one chat with that specialist. Plain messages use one NVIDIA response and do not wake the full swarm. Use `/clear` to erase that specialist chat history, `/status` to inspect all 13 agents' presence (entries older than 15 minutes are marked stale), and `/mission your task` to launch the full 13-agent Arena.
- The normal Arena coordinator and specialist routing still run; agents can address one another through the existing `to` protocol.
- Each contribution is persisted in `agent_messages` with a stable per-mission event ID. The Worker rejects duplicate event IDs, and the runner retries transient 429/5xx/network delivery failures with bounded exponential backoff before continuing.
- Progress and final Telegram deliveries use bounded retries and each attempt is recorded in `telegram_delivery_attempts`. A failed final delivery leaves the job running so the GitHub runner can retry the same reply. Telegram does not provide an idempotency key for `sendMessage`, so a network timeout after Telegram accepted a message can still produce a duplicate on retry. Per-agent event counts, error counts, cumulative latency, last model and last event time are stored in `agent_runtime_metrics`; authenticated `/internal/agents/status` includes these fields and `/internal/agents/metrics` returns the aggregate rows. The final answer is delivered by the bot selected for the user's private chat.
- The 13 roles include the final-only Integration Synthesizer. It is available as a distinct identity but is not automatically selected as an initial worker.

## Cost and runtime

The offline `python -m arena.quality_benchmark` suite tests evaluator regressions against canned cases without making NVIDIA calls. These checks validate protocol flags, citation-reference integrity, task-package completeness, execution errors and call budgets; they do not measure semantic correctness of model reasoning. No new paid service is introduced. The design uses the existing Cloudflare Worker/D1 and GitHub Actions. Idle five-minute polling has been removed; incoming `/mission` messages dispatch the runner directly. It is not an always-on agent process: GitHub Actions wakes for a queued message and exits after the mission. A personal one-to-one reply uses one NVIDIA inference request. A `/mission` uses 12 calls by default and can be configured up to 16; no workflow option permits a higher mission cap. Each call defaults to 500 output tokens.
