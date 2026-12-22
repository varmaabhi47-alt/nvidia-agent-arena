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

Repeat for all 13 roles. Never commit this JSON, paste tokens into issues, or send tokens in ChatGPT. Keep the existing `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_INTERNAL_SECRET`, `ARENA_GITHUB_TOKEN`, and D1 binding `DB`. Set `ARENA_RUNNER_REF=integration/pr6-pr7-arena` while testing PR #8. After the integration is merged to `main`, change it to `main`.

## D1 migration and webhook registration

Apply `worker/agent-comms-schema.sql` to the same D1 database bound as `DB`. Deploy the Worker, then run the existing Telegram workflow with `register_webhook=true` or POST `/internal/agents/register` with the internal bearer secret. Registration reports which bot webhooks were actually accepted.

Each bot uses `https://<worker-host>/telegram/agent/<role-slug>`. The endpoint checks the per-bot Telegram secret header and the existing user allowlist. Agent jobs are serialized using the existing queue; they do not add another always-on server.

## User experience and collaboration

- DM any of the 13 bots for a private one-to-one conversation with that specialist. Each bot has its own role prompt and separate conversation history.
- Normal messages use one NVIDIA inference request with a 500-token output cap; they do not start the full swarm.
- Use `/mission <task>` to start an autonomous 13-agent Arena mission. The orchestrator routes specialist turns through the shared transcript and the Worker mirrors agent contributions to Telegram.
- Use `/status` to inspect all 13 agents' reported presence. Presence older than 15 minutes is shown as stale.
- Use `/clear` to erase the private conversation history for the bot you are currently messaging.
- Private chat history is stored in D1 and bounded to the latest 100 messages per agent/user/chat. The bot checks the Telegram user allowlist before saving or processing messages.
- The final answer for a mission is delivered by the bot the user messaged to start it.
- The 13 roles include the final-only Integration Synthesizer. It is available as a distinct identity but is not automatically selected as an initial worker.

## Cost and runtime

No new paid service is introduced. The design uses the existing Cloudflare Worker/D1 and GitHub Actions. It is not an always-on agent process: GitHub Actions wakes for a queued message and exits after the mission. NVIDIA usage remains bounded by the existing workflow call cap.
