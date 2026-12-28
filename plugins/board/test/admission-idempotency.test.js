import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { createAdmission, getPending, takePendingForParent } from "../src/admission/index.js";
import { BoardStore } from "../src/store.js";
import { TaskService } from "../src/tasks/index.js";
import { autoAttachSession } from "../src/host/binding.js";

const ROOT = "swarm-idempotency";

function tmp(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-idempotency-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

const dispatch = (prompt, sessionID = "ses_parent") => ({
  tool: "subagent",
  sessionID,
  root: ROOT,
  input: { prompt },
});

test("a repeated follow-up on an active session is refused with that session, no second admit", async () => {
  const task = {
    id: "t1",
    status: "running",
    session_id: "ses_existing",
    worktree: { id: "wt-t1", key: "same-key" },
  };
  let admits = 0;
  const admission = createAdmission({
    config: { root: ROOT },
    tasks: {
      get: async () => task,
      list: () => [task],
      async admit() {
        admits += 1;
        return { ok: true, task };
      },
    },
  });

  const verdict = await admission.beforeTool(dispatch("[t1;wt-t1]\nfollow up"));
  assert.equal(verdict.block, true);
  assert.equal(verdict.session_id, "ses_existing");
  assert.equal(verdict.existing_session, "ses_existing");
  assert.match(verdict.content, /ses_existing/);
  assert.equal(admits, 0, "no second session may be admitted");
});

test("a follow-up keyed by stable worktree key/id resolves the existing session", async () => {
  const active = {
    id: "t1",
    status: "running",
    session_id: "ses_existing",
    worktree: { id: "wt-same-key", key: "same-key" },
  };
  let admits = 0;
  const admission = createAdmission({
    config: { root: ROOT },
    tasks: {
      get: async () => null,
      list: () => [active],
      async admit() {
        admits += 1;
        return { ok: true, task: active };
      },
    },
  });

  const verdict = await admission.beforeTool(dispatch("[t-stale;wt-same-key]\nfollow up"));
  assert.equal(verdict.block, true);
  assert.equal(verdict.session_id, "ses_existing");
  assert.equal(admits, 0);
});

test("create() returns the existing active task for a duplicate title+scope, allows distinct and fresh tasks", async (t) => {
  const tasks = new TaskService({ store: new BoardStore({ dir: tmp(t) }), config: {} });
  const first = await tasks.create(ROOT, { title: "Fix duplicate dispatches" });
  const repeat = await tasks.create(ROOT, { title: "  fix   DUPLICATE dispatches " });
  assert.equal(repeat.id, first.id);
  assert.equal(repeat.header, first.header);

  const distinct = await tasks.create(ROOT, {
    title: "Fix duplicate dispatches",
    deps: [first.id],
  });
  assert.notEqual(distinct.id, first.id, "distinct deps must still create a new task");

  await tasks.transition(ROOT, first.id, "done");
  const retry = await tasks.create(ROOT, { title: "Fix duplicate dispatches" });
  assert.notEqual(retry.id, first.id, "done tasks must not block retries/rework");
});

test("ACK is posted once by dedupe key even after 200+ messages", async (t) => {
  const dir = tmp(t);
  const board = {
    messages: Array.from({ length: 250 }, (_, i) => ({
      id: `msg-${i}`,
      seq: i + 1,
      from: "main",
      to: "ALL",
      type: "STATUS",
      body: "noise",
      ts: Date.now(),
    })),
    next_seq: 251,
    participants: [],
    dedupe: {},
  };
  const task = {
    id: "t1",
    header: "[t1;wt-t1]",
    status: "ready",
    attached: false,
    session_id: null,
    workspace: "direct",
    worktree: { id: "wt-t1", path: dir },
  };
  let current = { ...task };
  const store = {
    dir,
    async withLock(_root, fn) {
      return fn();
    },
    readBoard: () => board,
    writeBoard() {},
    boardPath: (name) => path.join(dir, "board", `${name}.json`),
    readJson: () => ({}),
    writeJsonAtomic() {},
    isCallerAuthorized: () => true,
  };
  const deps = {
    ctx: {
      session: {
        get: async () => ({ directory: dir }),
        move: async () => {},
        update: async () => {},
      },
    },
    store,
    config: { canonical_dir: dir },
    tasks: {
      get: () => current,
      list: () => [current],
      async claim() {
        return current;
      },
      async bindSession(_root, _id, sessionID) {
        current = { ...current, session_id: sessionID };
        return current;
      },
      async attach(_root, _id, sessionID) {
        current = { ...current, session_id: sessionID, attached: true, status: "running" };
        return current;
      },
      addPost: async () => {},
    },
  };

  const first = await autoAttachSession(deps, { root: ROOT, taskId: "t1", sessionID: "ses_a" });
  assert.equal(first.ok, true);
  assert.equal(first.ackPosted, true);
  const acks = board.messages.filter((m) => m.body === "[t1;wt-t1] ACK: brief received");
  assert.equal(acks.length, 1);
  assert.equal(board.dedupe["ses_a|auto-ack|t1"], acks[0].id);

  current = { ...current, attached: false };
  const second = await autoAttachSession(deps, { root: ROOT, taskId: "t1", sessionID: "ses_a" });
  assert.equal(second.ok, true);
  assert.equal(second.ackPosted, false);
  assert.equal(board.messages.filter((m) => m.body === "[t1;wt-t1] ACK: brief received").length, 1);
});

test("concurrent dispatches from one parent keep every pending seat", async (t) => {
  const dir = tmp(t);
  const brief = path.join(dir, "brief.md");
  fs.writeFileSync(brief, "# brief");
  const admitted = (id) => ({
    ok: true,
    task: { id, workspace: "read", brief, worktree: { id: `wt-${id}`, path: dir } },
  });
  const admission = createAdmission({
    config: { admission_mode: "manual", canonical_dir: dir, root: ROOT },
    tasks: {
      admit: async (_root, header) => admitted(header.match(/^\[([^;]+);/)[1]),
      claim: async () => {},
      release: async () => {},
    },
  });

  await admission.beforeTool(dispatch("[t1;wt-t1]\nfirst"));
  await admission.beforeTool(dispatch("[t2;wt-t2]\nsecond"));
  assert.equal(getPending("ses_parent").taskId, "t1");
  assert.equal(takePendingForParent("ses_parent").taskId, "t1");
  assert.equal(takePendingForParent("ses_parent").taskId, "t2");
  assert.equal(takePendingForParent("ses_parent"), null);
});
