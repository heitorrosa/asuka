// State-driven lifecycle: flags come from events/counters, never elapsed time.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createLiveness } from "../src/liveness/index.js";

// A live worker that emits events is not flagged; a terminal execution event
// without a RESULT settles immediately.
{
  const task = { id: "t_live", status: "running", last_post_at: 0 };
  const transitions = [];
  const liveness = createLiveness({
    tasks: {
      get: async () => task,
      heartbeat: async (_root, _id, at) => {
        task.last_post_at = Math.max(Number(task.last_post_at) || 0, at);
        return task;
      },
      transition: async (_root, _id, status, patch = {}) => {
        transitions.push([status, patch.stall_kind]);
        Object.assign(task, { status, ...patch });
      },
    },
    config: { root: "root1" },
    now: () => 2000,
  });
  liveness.seed("ses_live", { taskId: "t_live", root: "root1", attached: true, status: "running" });
  liveness.ingest({ type: "session.step.started", properties: { sessionID: "ses_live" } });
  assert.equal((await liveness.tick()).length, 0, "a live session must not be flagged by age");
  assert.deepEqual(transitions, []);

  liveness.ingest({ type: "session.execution.failed", properties: { sessionID: "ses_live" } });
  await liveness.tick();
  assert.deepEqual(transitions, [["stalled", "no_result"]]);
}

// A session that ended without a RESULT settles once; a stale tasks.get that
// still reports running must not re-settle it.
{
  const transitions = [];
  const task = { id: "t_gone", status: "running", last_post_at: 0 };
  const liveness = createLiveness({
    tasks: {
      get: async () => ({ ...task, status: "running" }),
      transition: async (_root, _id, status, patch = {}) => {
        transitions.push([status, patch.stall_kind, patch.unreported_ms]);
        Object.assign(task, { status, ...patch });
      },
    },
    config: { root: "root1" },
    now: () => 3000,
  });
  liveness.seed("ses_gone", { taskId: "t_gone", root: "root1", attached: true, status: "running" });
  liveness.ingest({ type: "session.execution.failed", properties: { sessionID: "ses_gone" } });
  await liveness.tick();
  await liveness.tick();
  assert.equal(transitions.length, 1, "settlement must happen exactly once");
  assert.deepEqual(transitions[0], ["stalled", "no_result", 0]);
}

// An idle-but-open session without a RESULT is NO_PROGRESS only after the
// step counter crosses the threshold, not after a timeout.
{
  const task = { id: "t_idle_np", status: "running", last_post_at: 0 };
  const liveness = createLiveness({
    tasks: {
      get: async () => task,
      transition: async (_root, _id, status, patch = {}) => Object.assign(task, { status, ...patch }),
    },
    config: { root: "root1", no_progress_steps: 2 },
    now: () => 5000,
  });
  liveness.seed("ses_np", { taskId: "t_idle_np", root: "root1", attached: true, status: "running" });
  assert.equal((await liveness.tick()).length, 0);
  liveness.ingest({ type: "session.step.ended", properties: { sessionID: "ses_np" } });
  liveness.ingest({ type: "session.step.ended", properties: { sessionID: "ses_np" } });
  const nudges = await liveness.tick();
  assert.equal(nudges.length, 1);
  assert.equal(nudges[0].kind, "NO_PROGRESS");
}

// A throwing heartbeat is swallowed: the tick still reconciles the ended lane.
{
  const transitions = [];
  const task = { id: "t_hb_fail", status: "running", last_post_at: 0 };
  const liveness = createLiveness({
    tasks: {
      get: async () => task,
      heartbeat: async () => {
        throw new Error("heartbeat down");
      },
      transition: async (_root, _id, status, patch = {}) => {
        transitions.push([status, patch.stall_kind]);
        Object.assign(task, { status, ...patch });
      },
    },
    config: { root: "root1" },
    now: () => 4000,
  });
  liveness.seed("ses_hb_fail", { taskId: "t_hb_fail", root: "root1", attached: true, status: "running" });
  liveness.ingest({ type: "session.tool.called", properties: { sessionID: "ses_hb_fail", tool: "board_read" } });
  liveness.ingest({ type: "session.execution.succeeded", properties: { sessionID: "ses_hb_fail" } });
  await liveness.tick();
  assert.deepEqual(transitions, [["stalled", "no_result"]]);
}

// A worker that posted RESULT is in review awaiting main's verdict. Repeated
// UNREPORTED nudges must never escalate it to stalled, so board_verdict works.
{
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-liveness-review-"));
  const prevRoot = process.env.OPENCODE_BOARD_ROOT;
  try {
    const root = "liveness-review-guard";
    process.env.OPENCODE_BOARD_ROOT = root;
    const { BoardStore } = await import("../src/store.js");
    const { TaskService } = await import("../src/tasks/index.js");
    const { boardPostTool } = await import("../src/tools/board.js");
    const { taskVerdictTool } = await import("../src/tools/tasks.js");
    const { resetRootCache } = await import("../src/tools/context.js");
    resetRootCache();
    const store = new BoardStore({ dir });
    const tasks = new TaskService({ store, config: {} });
    const created = await tasks.create(root, { title: "review guard" });
    await tasks.admit(root, created.header, root);
    await tasks.bindSession(root, created.id, "ses_worker");
    await tasks.attach(root, created.id, "ses_worker");
    const deps = { ctx: {}, config: {}, store, tasks };

    const post = await boardPostTool(deps).execute(
      { to: "main", type: "RESULT", body: `[${created.id};wt-${created.id}] RESULT: done` },
      { sessionID: "ses_worker", messageID: "m1" },
    );
    assert.ok(!JSON.parse(post.content).error, post.content);
    assert.equal(tasks.get(root, created.id).status, "review");
    assert.equal(tasks.get(root, created.id).review_state, "requested");

    // The host reports the session ended while the lane's record lacks
    // result_seen, so UNREPORTED fires on every tick until max_nudges.
    const liveness = createLiveness({
      store,
      tasks,
      config: { root, max_nudges: 3 },
      now: () => 2000,
    });
    liveness.seed("ses_worker", { taskId: created.id, root, attached: true, status: "review" });
    liveness.ingest({ type: "session.execution.succeeded", properties: { sessionID: "ses_worker" } });
    for (let i = 0; i < 6; i += 1) {
      liveness.ingest({ type: "session.step.ended", properties: { sessionID: "ses_worker" } });
      await liveness.tick();
    }
    const after = tasks.get(root, created.id);
    assert.equal(after.status, "review", "escalation must not stall a review task");
    assert.equal(after.stall_kind, undefined);
    const warns = (store.readBoard(root).messages || []).filter((m) => String(m.body || "").includes("STALL:"));
    assert.equal(warns.length, 0, "a review task must not emit stall warnings");

    const verdict = await taskVerdictTool(deps).execute(
      { task_id: created.id, verdict: "done", evidence: "liveness guard verified" },
      { sessionID: root },
    );
    assert.ok(!JSON.parse(verdict.content).error, verdict.content);
    assert.equal(tasks.get(root, created.id).status, "done");
  } finally {
    if (prevRoot == null) delete process.env.OPENCODE_BOARD_ROOT;
    else process.env.OPENCODE_BOARD_ROOT = prevRoot;
    fs.rmSync(dir, { recursive: true, force: true });
  }
}
