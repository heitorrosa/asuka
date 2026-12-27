// Board goal version stamping and stale flags on active tasks only.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { BoardStore } from "../src/store.js";
import { TaskService } from "../src/tasks/index.js";
import { STATUSES, goalStale } from "../src/tasks/rules.js";
import { registerTools } from "../src/tools/index.js";
import { briefTask, treeRows } from "../src/tools/tasks.js";
import { normalizeBoard } from "../src/tools/context.js";

const ROOT = "ses_goal_main";
const ACTIVE = ["queued", "ready", "dispatching", "running", "review"];

function harness(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-goal-stale-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const store = new BoardStore({ dir, lock_lease_ms: 30_000 });
  store.writeBind({ [ROOT]: ROOT });
  store.writeBoard(ROOT, normalizeBoard(ROOT, { messages: [], next_seq: 1, participants: [], dedupe: {} }));
  const tasks = new TaskService({ store, config: { max_workers: 8 } });
  const tools = new Map();
  registerTools(
    { add: (def) => tools.set(def.name, def) },
    { ctx: { session: { get: async () => ({}) } }, store, tasks, config: { max_workers: 8 } },
  );
  return { store, tasks, tools, ctx: { sessionID: ROOT } };
}

function parse(res) {
  return JSON.parse(res.content);
}

test("goalStale only flags active statuses stamped under an older goal version", () => {
  assert.equal(STATUSES.length, 13);
  const state = { goal: { version: 2 } };
  for (const status of STATUSES) {
    const stale = goalStale({ status, goal_version: 1 }, state);
    assert.equal(stale, ACTIVE.includes(status), status);
  }
  assert.equal(goalStale({ status: "ready", goal_version: 2 }, state), false);
  assert.equal(goalStale({ status: "ready", goal_version: 3 }, state), false);
  assert.equal(goalStale({ status: "ready" }, state), true, "legacy tasks without goal_version are stale");
  assert.equal(goalStale({ status: "ready", goal_version: 0 }, {}), false);
  assert.equal(goalStale(null, state), false);
});

test("create stamps goal_version from the board and board_goal_set bumps it", async (t) => {
  const h = harness(t);
  await h.tools.get("board_goal_set").execute({ headline: "Ship v1" }, h.ctx);
  const old = await h.tasks.create(ROOT, { title: "old" });
  assert.equal(old.goal_version, 1);

  const set = parse(await h.tools.get("board_goal_set").execute({ headline: "Ship v2" }, h.ctx));
  assert.equal(set.goal.version, 2);
  const fresh = await h.tasks.create(ROOT, { title: "fresh" });
  assert.equal(fresh.goal_version, 2);

  assert.equal(goalStale(old, h.store.readBoard(ROOT)), true);
  assert.equal(goalStale(fresh, h.store.readBoard(ROOT)), false);
  assert.equal(h.store.readTasks(ROOT).next_seq, 3);
});

test("briefTask, treeRows, board_task_list and board_digest flag only stale active tasks", async (t) => {
  const h = harness(t);
  await h.tools.get("board_goal_set").execute({ headline: "v1" }, h.ctx);
  const active = await h.tasks.create(ROOT, { title: "active" });
  const terminal = await h.tasks.create(ROOT, { title: "terminal" });
  await h.tasks.transition(ROOT, terminal.id, "done");

  await h.tools.get("board_goal_set").execute({ headline: "v2" }, h.ctx);
  const current = await h.tasks.create(ROOT, { title: "current" });
  const board = h.store.readBoard(ROOT);
  const all = h.tasks.list(ROOT, {});
  const terminalRow = all.find((t) => t.id === terminal.id);

  assert.equal(briefTask(active, board).goal_stale, true);
  assert.equal("goal_stale" in briefTask(terminalRow, board), false);
  assert.equal("goal_stale" in briefTask(current, board), false);
  assert.equal(treeRows(all, board).find((r) => r.id === active.id).goal_stale, true);
  assert.equal("goal_stale" in treeRows(all, board).find((r) => r.id === terminal.id), false);

  const listTool = h.tools.get("board_task_list");
  const plain = (await listTool.execute({}, h.ctx)).content;
  const tree = (await listTool.execute({ tree: true }, h.ctx)).content;
  assert.match(plain, /id\s+status\s+agent/);
  assert.match(tree, /active/);

  const digest = await h.tools.get("board_digest").execute({}, h.ctx);
  assert.deepEqual(digest.goal_stale, [{ task_id: active.id, goal_stale: true }]);
  assert.deepEqual(digest.stalls, []);
  assert.match(digest.content, /BOARD ROOT: /);
});

test("stale flag appears on every active status and disappears when the task is no longer active", async (t) => {
  const h = harness(t);
  await h.tools.get("board_goal_set").execute({ headline: "v1" }, h.ctx);
  await h.tools.get("board_goal_set").execute({ headline: "v2" }, h.ctx);
  const board = h.store.readBoard(ROOT);
  for (const status of STATUSES) {
    const row = briefTask({ id: "t-" + status, status, goal_version: 1 }, board);
    assert.equal(Boolean(row.goal_stale), ACTIVE.includes(status), status);
  }

  const task = await h.tasks.create(ROOT, { title: "running" });
  await h.tools.get("board_goal_set").execute({ headline: "v2" }, h.ctx);
  const digestTool = h.tools.get("board_digest");
  assert.equal((await digestTool.execute({}, h.ctx)).goal_stale.length, 1);
  await h.tasks.transition(ROOT, task.id, "done");
  assert.deepEqual((await digestTool.execute({}, h.ctx)).goal_stale, []);
});
