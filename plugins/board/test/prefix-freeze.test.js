// Context system bytes must be identical across consecutive renders with
// unchanged state, including after notice/footer paths fire.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { registerHooks } from "../src/hooks.js";

const savedLogEnv = {
  BOARD_HOOK_TRACE_LOG: process.env.BOARD_HOOK_TRACE_LOG,
  BOARD_ADMISSION_LOG: process.env.BOARD_ADMISSION_LOG,
};
let logDir;
beforeEach(() => {
  delete globalThis.__BOARD_HOOKS_REGISTRY__;
  delete globalThis.__BOARD_HOOKS_LIVE__;
  logDir = fs.mkdtempSync(path.join(os.tmpdir(), "prefix-freeze-"));
  process.env.BOARD_HOOK_TRACE_LOG = path.join(logDir, "hook-trace.log");
  process.env.BOARD_ADMISSION_LOG = path.join(logDir, "admission.log");
});
afterEach(() => {
  delete globalThis.__BOARD_HOOKS_REGISTRY__;
  delete globalThis.__BOARD_HOOKS_LIVE__;
  for (const [key, value] of Object.entries(savedLogEnv)) {
    if (value === undefined) delete process.env[key];
    else process.env[key] = value;
  }
  fs.rmSync(logDir, { recursive: true, force: true });
});

function harness({ tasks = [], statusNudge = false, board = null } = {}) {
  const hookFns = {};
  const registration = () => ({ dispose: async () => {} });
  const ctx = {
    tool: { hook: async (name, fn) => { hookFns[name] = fn; return registration(); } },
    session: { hook: async (name, fn) => { hookFns[name] = fn; return registration(); } },
    event: { subscribe: async function* () {} },
  };
  const deps = {
    config: { root: "root1" },
    store: { readBoard: () => board },
    tasks: { list: () => tasks, get: () => null },
    liveness: { ingest() {}, seed() {}, snapshot: () => null, onSessionIdle: async () => {} },
    admission: { beforeTool: async () => undefined, afterTool: async () => undefined },
    reviewGate: { beforeTool: () => undefined, afterTool() {} },
    statusGate: { beforeTool: () => undefined, afterTool: () => statusNudge, dispose() {} },
    wake: async () => {},
    rootsFromStore: () => [],
    resolveRootSync: () => "root1",
    importAdmission: async () => ({ createAdmission: () => ({ beforeTool: async () => undefined, afterTool: async () => undefined }) }),
    log: () => {},
  };
  return { ctx, deps, hookFns };
}

const render = (hookFns, sessionID = "ses_1") => {
  const event = { sessionID, system: [] };
  hookFns.context(event);
  return event.system;
};

// Append-once footers: a repeated notice is deduped, and every notice's trigger
// must actually fire. The status nudge requires a session-bound task, and the
// goal nudge only fires on a deployable board action (board_merge).
test("prefix-freeze: footer and notice paths emit byte-identical system across renders", async () => {
  const old = Date.now() - 120_000;
  const { ctx, deps, hookFns } = harness({
    tasks: [{ id: "t1", status: "ready", updated_at: old, session_id: "ses_1" }],
    statusNudge: true,
  });
  await registerHooks(ctx, deps);

  const result = { content: "ok" };
  await hookFns["execute.after"]({
    tool: "board_merge", sessionID: "ses_1", status: "completed", result,
  });
  assert.equal(result.content, "ok");

  const first = render(hookFns);
  const second = render(hookFns);
  assert.equal(JSON.stringify(first), JSON.stringify(second));

  const text = first.map((p) => p.text).join("\n");
  assert.match(text, /board activity detected on your session's board/);
  assert.match(text, /1 pending task\(s\)/);
  assert.match(text, /STATUS due: post STATUS now/);
  assert.match(text, /GOAL SUGGESTED/);

  // Repeating the same notice must not change the bytes.
  await hookFns["execute.after"]({
    tool: "board_merge", sessionID: "ses_1", status: "completed", result,
  });
  assert.equal(JSON.stringify(render(hookFns)), JSON.stringify(second));
});

// A fixed-size trailing slot keeps injected bytes constant across unread
// updates; the latest unread notice replaces the previous one in place.
test("prefix-freeze: unread notices replace in place with constant byte length", async () => {
  const board = {
    messages: [{ seq: 1, from: "main", to: "ses_1", type: "INFO", body: "hello" }],
  };
  const { ctx, deps, hookFns } = harness({ board });
  await registerHooks(ctx, deps);
  await hookFns["execute.after"]({
    tool: "board_post", sessionID: "ses_1", status: "completed", result: { content: "{}" },
  });
  const first = render(hookFns);
  assert.match(first.map((p) => p.text).join("\n"), /1 unread message\(s\)/);
  assert.equal(JSON.stringify(first), JSON.stringify(render(hookFns)));

  await hookFns["execute.after"]({
    tool: "board_task_list", sessionID: "ses_1", status: "completed", result: { content: "ok" },
  });
  assert.equal(JSON.stringify(render(hookFns)), JSON.stringify(first));

  board.messages.push({ seq: 2, from: "main", to: "ses_1", type: "INFO", body: "second" });
  await hookFns["execute.after"]({
    tool: "board_post", sessionID: "ses_1", status: "completed", result: { content: "{}" },
  });
  const withNotice = render(hookFns);
  assert.equal(JSON.stringify(withNotice), JSON.stringify(render(hookFns)));
  assert.equal(
    Buffer.byteLength(withNotice.map((p) => p.text).join("\n")),
    Buffer.byteLength(first.map((p) => p.text).join("\n")),
    "the trailing notice slot keeps total injected bytes constant",
  );
  assert.doesNotMatch(withNotice.map((p) => p.text).join("\n"), /1 unread message\(s\)/);
  assert.match(withNotice.map((p) => p.text).join("\n"), /2 unread message\(s\)/);
  assert.match(withNotice.map((p) => p.text).join("\n"), /board activity detected/);

  await hookFns["execute.after"]({
    tool: "board_post", sessionID: "ses_1", status: "completed", result: { content: "{}" },
  });
  assert.equal(JSON.stringify(render(hookFns)), JSON.stringify(withNotice));
});

// Post-board_task_create swarm nudge uses the same append-once footer slot.
test("prefix-freeze: board_task_create emits a byte-stable swarm nudge footer", async () => {
  const { ctx, deps, hookFns } = harness();
  await registerHooks(ctx, deps);

  const event = {
    tool: "board_task_create", sessionID: "ses_1", status: "completed",
    result: { content: "ok" },
  };
  await hookFns["execute.after"](event);

  const first = render(hookFns);
  const text = first.map((p) => p.text).join("\n");
  assert.match(text, /SWARM SUGGESTED/);
  assert.equal(Buffer.byteLength(text), 2560);
  assert.equal(JSON.stringify(first), JSON.stringify(render(hookFns)));

  await hookFns["execute.after"]({ ...event });
  assert.equal(JSON.stringify(render(hookFns)), JSON.stringify(first));
});
