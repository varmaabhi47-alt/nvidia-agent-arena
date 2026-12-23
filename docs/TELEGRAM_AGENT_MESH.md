# Telegram Agent Mesh setup

The mesh supports 13 Arena roles and can register Telegram bots before their specialist identities are assigned. Use neutral IDs `bot_01` through `bot_13` for initial registration; assign roles later with a separate mapping. Agent-to-agent coordination remains internal to the Arena run: the Python orchestrator selects recipients and places their contributions in the shared transcript; the Worker stores each directed message in D1. Telegram is the user-facing mirror, not the agent transport.

## Dedicated bots and the existing NVIDIA LLM bot

Create only the nine dedicated bots you intend to use with @BotFather. The remaining four specialist roles can share the existing NVIDIA LLM bot: its existing private-chat topics provide a separate conversation thread for each role. Leave those four roles out of `AGENT_BOT_ASSIGNMENTS_JSON`; do not reuse one Telegram token across multiple dedicated role assignments. Users must open each dedicated bot and press **Start** once before it can send them private messages.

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

Set `AGENT_BOTS_JSON` as a Worker secret. It may be keyed by neutral IDs (`bot_01` through `bot_13`) before roles are assigned, or by role slugs for the legacy direct mapping. Each value contains a bot token and a unique webhook secret (32-256 characters, letters/numbers/underscore/hyphen). Do not commit real tokens or webhook secrets:

```json
{
  "mission_commander": {"token":"BOT_TOKEN","webhook_secret":"LONG_RANDOM_SECRET"},
  "chief_engineer": {"token":"BOT_TOKEN","webhook_secret":"LONG_RANDOM_SECRET"}
}
```

Configure the nine dedicated bots under neutral IDs. A neutral bot can provide private general chat immediately; `/mission` is enabled only after that bot receives a specialist identity. Roles without a dedicated bot use `TELEGRAM_BOT_TOKEN` for outbound delivery, routed to the matching role topic in the existing NVIDIA LLM bot when `/setup_topics` has created those topics. If the role has not been assigned a dedicated bot, keep it out of the assignment map. Never commit this JSON, paste tokens into issues, or send tokens in ChatGPT. For later identity assignment, add a separate Worker secret named `AGENT_BOT_ASSIGNMENTS_JSON`, mapping role slugs to neutral bot IDs, for example `{\"mission_commander\":\"bot_01\",\"chief_engineer\":\"bot_02\"}`. Leave unassigned roles out of the mapping. Keep the existing `TELEGRAM_ALLOWED_USER_IDS`, `TELEGRAM_INTERNAL_SECRET`, `ARENA_GITHUB_TOKEN`, and D1 binding `DB`. Set `ARENA_RUNNER_REF=integration/pr6-pr7-arena` while testing PR #8. After the integration is merged to `main`, change it to `main`.

## D1 migration and webhook registration

Apply `worker/agent-comms-schema.sql` to the same D1 database bound as `DB`. Deploy the Worker, then run the existing Telegram workflow with `register_webhook=true` or POST `/internal/agents/register` with the internal bearer secret. Registration reports which bot webhooks were actually accepted.

Each bot uses `https://<worker-host>/telegram/agent/<bot-id>` (or the legacy role slug). The endpoint checks the per-bot Telegram secret header and the existing user allowlist. Agent jobs are serialized using the existing queue; they do not add another always-on server.

## User experience and collaboration

- DM a dedicated bot for its assigned specialist. The four roles without dedicated bots use their corresponding private topic in the existing NVIDIA LLM bot. Replies for those roles are sent into the matching topic when `/setup_topics` has been run.
- Normal messages use one NVIDIA inference request with a 500-token output cap; they do not start the full swarm.
- Use `/mission <task>` to start an autonomous 13-agent Arena mission. The orchestrator routes specialist turns through the shared transcript and the Worker mirrors agent contributions to Telegram.
- Use `/status` to inspect all 13 agents' reported presence. Presence older than 15 minutes is shown as stale.
- Use `/clear` to erase the private conversation history for the bot you are currently messaging.
- Private chat history is stored in D1 and bounded to the latest 100 messages per agent/user/chat. The bot checks the Telegram user allowlist before saving or processing messages.
- The final answer for a mission is delivered by the bot the user messaged to start it.
- The 13 roles include the final-only Integration Synthesizer. It is available as a distinct identity but is not automatically selected as an initial worker.

## Cost and runtime

No new paid service is introduced. The design uses the existing Cloudflare Worker/D1 and GitHub Actions. It is not an always-on agent process: GitHub Actions wakes for a queued message and exits after the mission. NVIDIA usage remains bounded by the existing workflow call cap.
