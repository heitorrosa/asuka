// State-driven lifecycle: flags come from events/counters, never elapsed time.
import assert from "node:assert/strict";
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
