// Real board reporting: subtree slots, persisted live token/cost, bounded board_read.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { BoardStore } from "../src/store.js";
import { TaskService } from "../src/tasks/index.js";
import { registerTools } from "../src/tools.js";

function setup(config) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-report-"));
  const store = new BoardStore({ dir });
  const tasks = new TaskService({ store, config: config || {} });
  const tools = new Map();
  registerTools(
    { add: (def) => tools.set(def.name, def) },
    {
      ctx: { session: { get: async () => ({}) } },
      store,
      tasks,
      config: config || {},
    },
  );
  return { dir, store, tasks, tools, root: "root1" };
}

test("board_digest mine and free slots match runningCountTree across a nested dispatch subtree", async () => {
  const { store, tasks, tools, root } = setup({ max_workers: 5 });
  store.writeBind({ ses_a: root });

  const outer = await tasks.create(root, { title: "outer" });
  assert.equal((await tasks.admit(root, outer.header, "ses_a")).ok, true);
  await tasks.bindSession(root, outer.id, "ses_child");

  const inner = await tasks.create(root, { title: "inner" });
  assert.equal((await tasks.admit(root, inner.header, "ses_child")).ok, true);

  const state = store.readTasks(root);
  const expected = tasks.runningCountTree(state, "ses_a");
  assert.equal(expected, 2, "subtree includes the grandchild dispatched by ses_child");

  const digest = await tools.get("board_digest").execute({}, { sessionID: "ses_a" });
  assert.match(digest.content, /mine: 2\/5 \(caller ses_a\)/);
  assert.match(digest.content, /free slots: 3\/5 \(caller ses_a\)/);

  // Admission and digest must agree on remaining budget.
  const extra = await tasks.create(root, { title: "extra" });
  assert.equal((await tasks.admit(root, extra.header, "ses_child")).ok, true);
  const after = await tools.get("board_digest").execute({}, { sessionID: "ses_a" });
  assert.equal(tasks.runningCountTree(store.readTasks(root), "ses_a"), 3);
  assert.match(after.content, /mine: 3\/5 \(caller ses_a\)/);
  assert.match(after.content, /free slots: 2\/5 \(caller ses_a\)/);
});

test("board_task_metrics reports persisted live tokens, cost and liveness without changing boardMetrics shape", async () => {
  const { store, tasks, tools, root } = setup();
  const a = await tasks.create(root, { title: "with-live" });
  const b = await tasks.create(root, { title: "without-live" });

  const live = {
    task_id: a.id,
    steps: 33,
    tool_calls: 32,
    tokens: {
      input: 352705,
      output: 14813,
      reasoning: 6171,
      cache: { read: 3156224, write: 42 },
    },
    cost: 0.0123,
    stall_age_ms: 1234,
    stall_kind: "NO_TOOL",
  };
  store.writeJsonAtomic(path.join(store.metricsDir(root), `${a.id}.json`), live);

  const one = JSON.parse(
    (await tools.get("board_task_metrics").execute({ task_id: a.id }, { sessionID: root })).content,
  );
  assert.equal(one.error, undefined);
  assert.deepEqual(one.metrics.tokens, {
    input: 352705,
    output: 14813,
    cache_read: 3156224,
    cache_write: 42,
    reasoning: 6171,
  });
  assert.equal(one.metrics.cost, 0.0123);
  assert.equal(one.metrics.steps, 33);
  assert.equal(one.metrics.tool_calls, 32);
  assert.equal(one.metrics.stall_age_ms, 1234);
  assert.equal(one.metrics.stall_kind, "NO_TOOL");
  assert.ok(one.metrics.attempt_log, "existing metrics fields are preserved");
  assert.equal(typeof one.metrics.msgs.INFO, "number");

  const all = JSON.parse(
    (await tools.get("board_task_metrics").execute({}, { sessionID: root })).content,
  );
  assert.deepEqual(Object.keys(all.board).sort(), [
    "counts", "free_slots", "queue", "ready", "running", "stalled",
  ]);
  const rowA = all.tasks.find((t) => t.id === a.id);
  const rowB = all.tasks.find((t) => t.id === b.id);
  assert.equal(rowA.metrics.tokens.input, 352705);
  assert.equal(rowA.metrics.tokens.cache_read, 3156224);
  assert.equal(rowA.metrics.cost, 0.0123);
  assert.equal(rowB.metrics.tokens.input, 0, "missing live file keeps existing tokens");
});

test("board_read bounds participants and tasks while keeping 20k message bodies intact", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-read-bound-"));
  const body = "x".repeat(20000);
  const board = {
    root: "root1",
    messages: [{ id: "m1", seq: 1, from: "main", to: "ALL", type: "INFO", body, ts: 1 }],
    next_seq: 2,
    participants: ["main", ...Array.from({ length: 59 }, (_, i) => "ses_" + i)],
    dedupe: {},
  };
  const store = {
    dir,
    readBoard: () => board,
    writeBoard() {},
    withLock: (_root, fn) => fn(),
    readJson: () => ({}),
    boardPath: (name) => path.join(dir, "board", `${name}.json`),
  };
  const tasks = {
    list: () => Array.from({ length: 60 }, (_, i) => ({ id: "t" + i, status: "done", agent: "worker" })),
  };
  const tools = new Map();
  registerTools(
    { add: (def) => tools.set(def.name, def) },
    { ctx: { session: { get: async () => ({}) } }, store, tasks, config: {} },
  );

  const got = JSON.parse((await tools.get("board_read").execute({}, { sessionID: "root1" })).content);
  assert.equal(got.messages.length, 1);
  assert.equal(got.messages[0].body, body);
  assert.equal(got.participants.length, 50);
  assert.equal(got.participant_count, 60);
  assert.equal(got.participants_truncated, true);
  assert.equal(got.tasks.length, 50);
  assert.equal(got.task_count, 60);
  assert.equal(got.tasks_truncated, true);
});
