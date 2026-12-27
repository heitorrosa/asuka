// Priority band ordering, lazy-deletion heap, retry seq, and 60s aging.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { BoardStore } from "../src/store.js";
import { TaskService, promoteReadyFromState } from "../src/tasks/index.js";
import { effectivePriority } from "../src/tasks/rules.js";
import { registerTools } from "../src/tools/index.js";
import { normalizeBoard } from "../src/tools/context.js";

const ROOT = "ses-priority";
const MAIN = "ses-priority-main";

function harness(t, initialAt = 1_000_000) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-priority-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  let at = initialAt;
  const store = new BoardStore({ dir, lock_lease_ms: 30_000 });
  store.writeBind({ [MAIN]: ROOT });
  store.writeBoard(ROOT, normalizeBoard(ROOT, { messages: [], next_seq: 1, participants: [], dedupe: {} }));
  const tasks = new TaskService({ store, config: { max_workers: 8 }, now: () => at });
  const tools = new Map();
  registerTools(
    { add: (def) => tools.set(def.name, def) },
    { ctx: { session: { get: async () => ({}) } }, store, tasks, config: { max_workers: 8 } },
  );
  return { store, tasks, tools, setNow: (v) => (at = v), now: () => at, ctx: { sessionID: MAIN } };
}

function parse(res) {
  return JSON.parse(res.content);
}

test("create stamps priority, seq and created_at from the monotonic task counter", async (t) => {
  const h = harness(t);
  const a = await h.tasks.create(ROOT, { title: "default" });
  const b = await h.tasks.create(ROOT, { title: "high", priority: 0 });
  const c = await h.tasks.create(ROOT, { title: "low", priority: 2 });
  const d = await h.tasks.create(ROOT, { title: "invalid", priority: 9 });
  assert.equal(a.priority, 1);
  assert.equal(b.priority, 0);
  assert.equal(c.priority, 2);
  assert.equal(d.priority, 1);
  assert.deepEqual([a.seq, b.seq, c.seq, d.seq], [1, 2, 3, 4]);
  assert.equal(a.created_at, h.now());
  assert.equal(h.store.readTasks(ROOT).next_seq, 5);
});

test("board_task_create schema exposes priority 0..2 and passes it through", async (t) => {
  const h = harness(t);
  const def = h.tools.get("board_task_create");
  assert.equal(def.input.additionalProperties, false);
  assert.deepEqual(def.input.properties.priority, {
    type: "integer",
    minimum: 0,
    maximum: 2,
    description: "Task priority 0 (highest) to 2 (lowest), default 1",
  });
  const created = parse(await def.execute({ title: "urgent", priority: 0 }, h.ctx));
  assert.equal(h.tasks.get(ROOT, created.task_id).priority, 0);
  const defaulted = parse(await def.execute({ title: "normal" }, h.ctx));
  assert.equal(h.tasks.get(ROOT, defaulted.task_id).priority, 1);
});

test("promoteReady orders by priority then FIFO seq, preserving FIFO when equal", async (t) => {
  const h = harness(t);
  const blocker = await h.tasks.create(ROOT, { title: "blocker" });
  const order = [
    ["p2a", 2],
    ["p0a", 0],
    ["p1a", 1],
    ["p0b", 0],
    ["p2b", 2],
    ["p1b", 1],
  ];
  const queued = [];
  for (const [title, priority] of order) {
    queued.push(await h.tasks.create(ROOT, { title, priority, deps: [blocker.id] }));
  }
  await h.tasks.transition(ROOT, blocker.id, "done");
  const promoted = await h.tasks.promoteReady(ROOT);
  assert.deepEqual(
    promoted,
    ["p0a", "p0b", "p1a", "p1b", "p2a", "p2b"].map((title) => queued.find((q) => q.title === title).id),
  );
  for (const id of promoted) assert.equal(h.tasks.get(ROOT, id).status, "ready");
  assert.deepEqual(await h.tasks.promoteReady(ROOT), []);
});

test("lazy-deletion heap skips tombstoned, duplicate, promoted and dep-blocked entries", async (t) => {
  const h = harness(t);
  const blocker = await h.tasks.create(ROOT, { title: "blocker" });
  const pending = await h.tasks.create(ROOT, { title: "pending" });
  const dep = await h.tasks.create(ROOT, { title: "blocked", deps: [pending.id], priority: 0 });
  const a = await h.tasks.create(ROOT, { title: "A", deps: [blocker.id], priority: 2 });
  const b = await h.tasks.create(ROOT, { title: "B", deps: [blocker.id], priority: 1 });
  await h.tasks.transition(ROOT, blocker.id, "done");
  const state = h.store.readTasks(ROOT);

  const entries = [
    { id: "ghost", eff: -1, seq: 0 }, // tombstoned / unknown task
    { id: dep.id, eff: 0, seq: dep.seq }, // dep-blocked
    { id: a.id, eff: 99, seq: a.seq }, // stale key -> tombstoned on pop
    { id: a.id, eff: 2, seq: a.seq }, // valid entry for A
    { id: b.id, eff: 1, seq: b.seq },
    { id: b.id, eff: 1, seq: b.seq }, // duplicate -> skipped after promotion
  ];
  const promoted = promoteReadyFromState(state, h.now(), entries);
  assert.deepEqual(promoted, [b.id, a.id]);
  assert.equal(state.tasks[dep.id].status, "queued");
  assert.equal(state.tasks[a.id].status, "ready");
  assert.equal(state.tasks[b.id].status, "ready");
});

test("60s aging raises effectivePriority and prevents starvation", () => {
  const now = 2_000_000;
  const task = (priority, ageMs) => ({ priority, created_at: now - ageMs });
  assert.equal(effectivePriority(task(0, 0), now), 0);
  assert.equal(effectivePriority(task(2, 59_999), now), 2);
  assert.equal(effectivePriority(task(2, 60_000), now), 1);
  assert.equal(effectivePriority(task(2, 120_000), now), 0);
  assert.equal(effectivePriority(task(2, 600_000), now), -1);
  assert.equal(effectivePriority(task(2, 10_000_000), now), -1);
});

test("aged queued tasks promote ahead of fresh higher-priority tasks", async (t) => {
  const h = harness(t);
  const t0 = h.now();
  const blocker = await h.tasks.create(ROOT, { title: "blocker" });
  const aged = await h.tasks.create(ROOT, { title: "aged", priority: 2, deps: [blocker.id] });
  h.setNow(t0 + 121_000);
  const fresh = await h.tasks.create(ROOT, { title: "fresh", priority: 0, deps: [blocker.id] });
  h.setNow(t0 + 180_000);
  await h.tasks.transition(ROOT, blocker.id, "done");
  assert.deepEqual(await h.tasks.promoteReady(ROOT), [aged.id, fresh.id]);
});

test("resume assigns a fresh seq so retries go to the back of their priority band", async (t) => {
  const h = harness(t);
  const blocker = await h.tasks.create(ROOT, { title: "blocker" });
  const a = await h.tasks.create(ROOT, { title: "A", priority: 0, deps: [blocker.id] });
  const b = await h.tasks.create(ROOT, { title: "B", priority: 0, deps: [blocker.id] });
  const c = await h.tasks.create(ROOT, { title: "C", priority: 0, deps: [blocker.id] });
  await h.tasks.transition(ROOT, a.id, "failed");
  const resumeTool = h.tools.get("board_task_resume");
  const resumed = parse(await resumeTool.execute({ task_id: a.id }, h.ctx));
  assert.equal(resumed.status, "ready");
  assert.equal(h.tasks.get(ROOT, a.id).status, "ready");
  assert.ok(h.tasks.get(ROOT, a.id).seq > c.seq, "retry gets a fresh seq past its peers");

  // Put A back to queued to exercise promotion order among equal priorities.
  await h.tasks.transition(ROOT, a.id, "queued");
  await h.tasks.transition(ROOT, blocker.id, "done");
  assert.deepEqual(await h.tasks.promoteReady(ROOT), [b.id, c.id, a.id]);
});

test("resume from cancelled also assigns a fresh seq", async (t) => {
  const h = harness(t);
  const a = await h.tasks.create(ROOT, { title: "A", priority: 0 });
  await h.tasks.transition(ROOT, a.id, "cancelled");
  await h.tools.get("board_task_resume").execute({ task_id: a.id }, h.ctx);
  assert.equal(h.tasks.get(ROOT, a.id).status, "ready");
  assert.ok(h.tasks.get(ROOT, a.id).seq > a.seq);
});
