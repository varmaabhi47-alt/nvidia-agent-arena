# Telegram Agent Mesh setup

The mesh gives each of the 13 existing Arena roles its own Telegram bot identity. Agent-to-agent coordination remains internal to the Arena run: the Python orchestrator selects recipients and places their contributions in the shared transcript; the Worker stores each directed message in D1. Telegram is the user-facing mirror, not the agent transport.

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

Repeat for all 13 roles. Never commit this JSON, paste tokens into issues, or send tokens in ChatGPT. Keep the existing `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_INTERNAL_SECRET`, `ARENA_GITHUB_TOKEN`, and D1 binding `DB`. Set `ARENA_RUNNER_REF=main` after merging this branch; while testing the feature branch, set it to `feature/telegram-agent-mesh`.

## D1 migration and webhook registration

Apply `worker/agent-comms-schema.sql` to the same D1 database bound as `DB`. Deploy the Worker, then run the existing Telegram workflow with `register_webhook=true` or POST `/internal/agents/register` with the internal bearer secret. Registration reports which bot webhooks were actually accepted.

Each bot uses `https://<worker-host>/telegram/agent/<role-slug>`. The endpoint checks the per-bot Telegram secret header and the existing user allowlist. Agent jobs are serialized using the existing queue; they do not add another always-on server.

## User experience and collaboration

The Arena engine remains the source of truth for agent-to-agent reasoning: specialists share the mission transcript, and directed `to` recipients schedule targeted follow-up turns. D1 is the durable communication ledger and Telegram progress mirror. `/internal/agents/inbox` is an inspection endpoint, not a separate model-context transport. Execution remains sequential (concurrency 1); this is not a permanently running service.

- DM any bot after pressing Start. That role becomes the initial specialist for the mission.
- The normal Arena coordinator and specialist routing still run; agents can address one another through the existing `to` protocol.
- Each contribution is persisted in `agent_messages` and mirrored by the sending agent's bot.
- The final answer is delivered by the bot selected for the user's private chat.
- The 13 roles include the final-only Integration Synthesizer. It is available as a distinct identity but is not automatically selected as an initial worker.

## Cost and runtime

No new paid service is introduced. The design uses the existing Cloudflare Worker/D1 and GitHub Actions. It is not an always-on agent process: GitHub Actions wakes for a queued message and exits after the mission. NVIDIA usage remains bounded by the existing workflow call cap.
