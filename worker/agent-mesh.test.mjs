import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const workerSource = await readFile(new URL("./agent-mesh.js", import.meta.url), "utf8");
const { validateAssignments, sendAgentMessage } = await import("data:text/javascript;base64," + Buffer.from(workerSource).toString("base64"));

const envWith = (assignments, bots = {
  bot_01: { token: "token-one", webhook_secret: "s".repeat(32) },
  bot_02: { token: "token-two", webhook_secret: "t".repeat(32) }
}) => ({
  AGENT_BOTS_JSON: JSON.stringify(bots),
  AGENT_BOT_ASSIGNMENTS_JSON: JSON.stringify(assignments)
});

test("accepts unique assignments to configured neutral bots", () => {
  assert.deepEqual(validateAssignments(envWith({ mission_commander: "bot_01", chief_engineer: "bot_02" })), { ok: true });
});
test("rejects duplicate bot assignments", () => {
  const result = validateAssignments(envWith({ mission_commander: "bot_01", chief_engineer: "bot_01" }));
  assert.equal(result.ok, false);
  assert.equal(result.reason, "duplicate_bot_assignment");
});
test("rejects unknown specialist role keys", () => {
  const result = validateAssignments(envWith({ unknown_role: "bot_01" }));
  assert.equal(result.ok, false);
  assert.equal(result.reason, "unknown_role");
});
test("rejects malformed neutral bot IDs", () => {
  const result = validateAssignments(envWith({ mission_commander: "bot_99" }));
  assert.equal(result.ok, false);
  assert.equal(result.reason, "invalid_bot_id");
});
test("rejects assignments to bots absent from AGENT_BOTS_JSON", () => {
  const result = validateAssignments(envWith({ mission_commander: "bot_03" }));
  assert.equal(result.ok, false);
  assert.equal(result.reason, "bot_not_configured");
});

test("rejects malformed assignment JSON instead of silently treating it as empty", () => {
  const env = envWith({});
  env.AGENT_BOT_ASSIGNMENTS_JSON = "{not-json";
  const result = validateAssignments(env);
  assert.equal(result.ok, false);
  assert.equal(result.reason, "invalid_assignment_map");
});

test("does not fall back to the shared bot when assignment JSON is malformed", async () => {
  const env = envWith({});
  env.AGENT_BOT_ASSIGNMENTS_JSON = "{not-json";
  env.TELEGRAM_BOT_TOKEN = "legacy-token";
  await assert.rejects(
    sendAgentMessage(env, "mission_commander", "123", "hello"),
    /Invalid agent bot assignment configuration/
  );
});
