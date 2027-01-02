import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { taskResumeTool, taskVerdictTool } from "../src/tools/tasks.js";
import { autoAttachSession } from "../src/host/binding.js";

const ROOT = "resume-detach-test";
process.env.OPENCODE_BOARD_ROOT = ROOT;

function fakeTasks(rows) {
  const tasksById = new Map(rows.map((t) => [t.id, { ...t }]));
  const calls = [];
  return {
    rows: tasksById,
    calls,
    get(_root, id) {
      return tasksById.get(id) || null;
    },
    async transition(_root, id, status, patch = {}) {
      calls.push(["transition", id, status, patch]);
      const task = tasksById.get(id);
      if (!task) return null;
      Object.assign(task, patch, { status });
      return { ...task };
    },
    async promoteReady() {
      calls.push(["promoteReady"]);
    },
    async bindSession() {
      calls.push(["bindSession"]);
    },
    async claim() {
      calls.push(["claim"]);
    },
    async attach() {
      calls.push(["attach"]);
    },
  };
}

function toolDeps(tasks, interruptImpl) {
  const calls = [];
  return {
    calls,
    ctx: {
      session: {
        async interrupt(args) {
          calls.push(["interrupt", args]);
          if (interruptImpl) await interruptImpl(args);
        },
      },
    },
    store: {
      isCallerAuthorized: () => true,
      isSessionBoundToRoot: () => false,
      readJson: () => ({}),
      writeJsonAtomic() {},
    },
    tasks,
    config: {},
  };
}

function stalledTask(extra = {}) {
  return {
    id: "t1",
    header: "[t1;wt-t1]",
    status: "stalled",
    session_id: "ses_stale",
    session_ids: ["ses_stale"],
    attempts: 1,
    ...extra,
  };
}

function reviewTask(extra = {}) {
  return {
    ...stalledTask({
      status: "review",
      review_state: "active",
      reviewer_session_id: "ses_rev",
      review_round: 1,
    }),
    ...extra,
  };
}

function attachDeps(task) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-stale-attach-"));
  const calls = [];
  const current = { ...task };
  const deps = {
    config: { canonical_dir: dir },
    ctx: {
      session: {
        async move(args) {
          calls.push(["move", args.sessionID]);
        },
        async update(args) {
          calls.push(["update", args.sessionID]);
        },
      },
    },
    store: {
      readJson: () => ({}),
      writeJsonAtomic() {},
      readBoard: () => ({ messages: [], next_seq: 1, participants: [], dedupe: {} }),
      writeBoard() {},
      withLock(_root, fn) {
        return fn();
      },
    },
    liveness: {
      seed() {
        calls.push(["seed"]);
      },
    },
    tasks: {
      get() {
        return { ...current };
      },
      async bindSession(_root, _id, sid) {
        calls.push(["bindSession", sid]);
        current.session_id = sid;
      },
      async claim() {
        calls.push(["claim"]);
        return { worktree: { id: "wt-t1", path: dir } };
      },
      async attach(_root, _id, sid) {
        calls.push(["attach", sid]);
        current.session_id = sid;
        current.attached = true;
        return { ...current, worktree: { id: "wt-t1", path: dir } };
      },
    },
  };
  return { deps, calls, dir };
}

test("taskResumeTool interrupts the old session before detaching", async () => {
  const tasks = fakeTasks([stalledTask()]);
  const deps = toolDeps(tasks);
  const order = [];
  tasks.transition = async (root, id, status, patch) => {
    order.push("transition");
    const task = tasks.rows.get(id);
    Object.assign(task, patch, { status });
    return { ...task };
  };
  deps.ctx.session.interrupt = async (args) => {
    order.push("interrupt");
    assert.deepEqual(args, { sessionID: "ses_stale", resume: false });
  };

  const out = await taskResumeTool(deps).execute({ task_id: "t1" }, { sessionID: "ses_main" });

  assert.deepEqual(order, ["interrupt", "transition"]);
  assert.ok(!JSON.parse(out.content).error, out.content);
  const task = tasks.rows.get("t1");
  assert.equal(task.status, "ready");
  assert.equal(task.session_id, null);
  assert.equal(task.attempts, 2);
  assert.equal(task.fresh_seq, true);
});

test("taskResumeTool still resumes when interrupting an already-dead session fails", async () => {
  const tasks = fakeTasks([stalledTask()]);
  const deps = toolDeps(tasks, async () => {
    throw new Error("session not found");
  });

  const out = await taskResumeTool(deps).execute({ task_id: "t1", note: "retry" }, { sessionID: "ses_main" });

  assert.ok(!JSON.parse(out.content).error, out.content);
  assert.deepEqual(deps.calls, [["interrupt", { sessionID: "ses_stale", resume: false }]]);
  assert.equal(tasks.rows.get("t1").status, "ready");
  assert.equal(tasks.rows.get("t1").resume_note, "retry");
});

test("taskResumeTool does not interrupt when no session is bound", async () => {
  const tasks = fakeTasks([stalledTask({ session_id: null })]);
  const deps = toolDeps(tasks);

  const out = await taskResumeTool(deps).execute({ task_id: "t1" }, { sessionID: "ses_main" });

  assert.ok(!JSON.parse(out.content).error, out.content);
  assert.deepEqual(deps.calls, []);
});

test("board_verdict rework interrupts the old session before clearing it", async () => {
  const tasks = fakeTasks([reviewTask()]);
  const deps = toolDeps(tasks);
  const order = [];
  deps.ctx.session.interrupt = async (args) => {
    order.push("interrupt");
    assert.deepEqual(args, { sessionID: "ses_stale", resume: false });
  };
  tasks.transition = async (root, id, status, patch) => {
    order.push("transition");
    const task = tasks.rows.get(id);
    Object.assign(task, patch, { status });
    return { ...task };
  };

  const out = await taskVerdictTool(deps).execute(
    { task_id: "t1", verdict: "rework", evidence: "fix it" },
    { sessionID: ROOT },
  );

  assert.deepEqual(order, ["interrupt", "transition"]);
  assert.ok(!JSON.parse(out.content).error, out.content);
  const task = tasks.rows.get("t1");
  assert.equal(task.status, "ready");
  assert.equal(task.session_id, null);
  assert.equal(task.review_round, 2);
});

test("board_verdict rework still proceeds when interrupting a dead session fails", async () => {
  const tasks = fakeTasks([reviewTask({ reviewer_session_id: "ses_rev" })]);
  const deps = toolDeps(tasks, async () => {
    throw new Error("session not found");
  });

  const out = await taskVerdictTool(deps).execute(
    { task_id: "t1", verdict: "rework", evidence: "fix it" },
    { sessionID: "ses_rev" },
  );

  assert.ok(!JSON.parse(out.content).error, out.content);
  assert.deepEqual(deps.calls, [["interrupt", { sessionID: "ses_stale", resume: false }]]);
  assert.equal(tasks.rows.get("t1").status, "ready");
  assert.equal(tasks.rows.get("t1").session_id, null);
});

test("board_verdict done leaves the worker session uninterrupted", async () => {
  const tasks = fakeTasks([reviewTask()]);
  const deps = toolDeps(tasks);

  const out = await taskVerdictTool(deps).execute(
    { task_id: "t1", verdict: "done", evidence: "tests pass" },
    { sessionID: ROOT },
  );

  assert.ok(!JSON.parse(out.content).error, out.content);
  assert.deepEqual(deps.calls, []);
  assert.equal(tasks.rows.get("t1").status, "done");
});

test("autoAttachSession refuses a remembered stale session when the task is unbound", async () => {
  const { deps, calls } = attachDeps({
    id: "t1",
    header: "[t1;wt-t1]",
    status: "ready",
    attached: false,
    session_id: null,
    session_ids: ["ses_stale"],
    workspace: "direct",
    worktree: { id: "wt-t1", path: "/tmp" },
  });

  const res = await autoAttachSession(deps, {
    root: ROOT,
    taskId: "t1",
    sessionID: "ses_stale",
    header: "[t1;wt-t1]",
  });

  assert.equal(res.ok, false);
  assert.match(res.error, /stale session 'ses_stale'/);
  assert.deepEqual(calls, []);
  assert.equal(deps.tasks.get(ROOT, "t1").session_id, null);
});

test("autoAttachSession refuses a remembered stale session when a newer session is bound", async () => {
  const { deps, calls } = attachDeps({
    id: "t1",
    header: "[t1;wt-t1]",
    status: "running",
    attached: true,
    session_id: "ses_fresh",
    session_ids: ["ses_stale", "ses_fresh"],
    workspace: "direct",
    worktree: { id: "wt-t1", path: "/tmp" },
  });

  const res = await autoAttachSession(deps, {
    root: ROOT,
    taskId: "t1",
    sessionID: "ses_stale",
    header: "[t1;wt-t1]",
  });

  assert.equal(res.ok, false);
  assert.match(res.error, /stale session 'ses_stale'/);
  assert.deepEqual(calls, []);
  assert.equal(deps.tasks.get(ROOT, "t1").session_id, "ses_fresh");
});

test("autoAttachSession still attaches a fresh session not in session_ids", async () => {
  const { deps, calls } = attachDeps({
    id: "t1",
    header: "[t1;wt-t1]",
    status: "ready",
    attached: false,
    session_id: null,
    session_ids: ["ses_stale"],
    workspace: "direct",
    worktree: { id: "wt-t1", path: "/tmp" },
  });

  const res = await autoAttachSession(deps, {
    root: ROOT,
    taskId: "t1",
    sessionID: "ses_fresh",
    header: "[t1;wt-t1]",
    postAck: false,
  });

  assert.equal(res.ok, true);
  assert.equal(res.linked, true);
  assert.equal(deps.tasks.get(ROOT, "t1").session_id, "ses_fresh");
  assert.ok(calls.some((c) => c[0] === "bindSession" && c[1] === "ses_fresh"));
  assert.ok(calls.some((c) => c[0] === "attach" && c[1] === "ses_fresh"));
});

test("autoAttachSession no-ops for the current attached session even when remembered", async () => {
  const { deps, calls } = attachDeps({
    id: "t1",
    header: "[t1;wt-t1]",
    status: "running",
    attached: true,
    session_id: "ses_fresh",
    session_ids: ["ses_stale", "ses_fresh"],
    workspace: "direct",
    worktree: { id: "wt-t1", path: "/tmp" },
  });

  const res = await autoAttachSession(deps, {
    root: ROOT,
    taskId: "t1",
    sessionID: "ses_fresh",
    header: "[t1;wt-t1]",
  });

  assert.equal(res.ok, true);
  assert.equal(res.already, true);
  assert.deepEqual(calls, []);
});
