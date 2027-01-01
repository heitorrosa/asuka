// board_task_dispatch: deterministic validation, child session creation,
// pre-prompt attach, and subagent start on the existing session.
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { BoardStore } from "../src/store.js";
import { TaskService } from "../src/tasks/index.js";
import { taskDispatchTool } from "../src/tools/tasks.js";
import { BOARD_TOOLS, can, ROLE_TOOLS } from "../src/roles.js";
import { sanitize } from "../src/ids.js";
import { isDispatch } from "../src/hooks.js";
import { createAdmission } from "../src/admission/index.js";

const ROOT = "swarm-dispatch";
const CHILD = "ses-child-1";

function fixture(t, { maxWorkers = 2, createResult, updateThrows = false, tools = null } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "board-dispatch-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const canonical = path.join(dir, "canonical");
  const wtBase = path.join(dir, "wt");
  fs.mkdirSync(canonical, { recursive: true });

  const store = new BoardStore({ dir });
  const config = {
    max_workers: maxWorkers,
    canonical_dir: canonical,
    worktree_base: wtBase,
    worker_agent: "worker",
    max_attempts: 3,
  };
  const worktrees = {
    create: async (wid) => {
      const directory = path.join(wtBase, wid);
      fs.mkdirSync(directory, { recursive: true });
      return { directory, branch: "swarm/" + wid };
    },
  };
  const tasks = new TaskService({ store, config, worktrees });

  const calls = [];
  let seq = 0;
  const ctx = {
    session: {
      get: async () => ({ data: { id: ROOT, parentID: null } }),
      create: async (input) => {
        calls.push(["create", input]);
        if (createResult !== undefined) return createResult;
        seq += 1;
        return { data: { id: seq === 1 ? CHILD : CHILD + "-" + seq } };
      },
      move: async (input) => {
        calls.push(["move", input]);
      },
      update: async (input) => {
        calls.push(["update", input]);
        if (updateThrows) throw new Error("update boom");
      },
    },
    tool: {
      list: async () =>
        tools || [
          { name: "board_post", execute: async () => ({}) },
          {
            name: "subagent",
            execute: async (input, context) => {
              calls.push(["subagent", input, context]);
              return { metadata: { status: "running" }, content: "started" };
            },
          },
        ],
    },
  };
  const liveness = {
    seed: () => {},
    ingest: (event) => calls.push(["liveness", event]),
  };
  const deps = { ctx, store, tasks, config, liveness, metrics: {}, digest: {}, admission: {} };
  const tool = taskDispatchTool(deps, config);
  return { dir, canonical, wtBase, store, tasks, config, ctx, calls, deps, tool };
}

function parse(res) {
  return JSON.parse(res.content);
}

async function createReady(f, opts = {}) {
  const created = await f.tasks.create(ROOT, {
    title: opts.title || "dispatch task",
    max_attempts: 3,
    workspace: "git",
    ...opts,
  });
  return created;
}

test("happy path: create child, move, attach, ACK, then subagent on that session", async (t) => {
  const f = fixture(t);
  const task = await createReady(f, { title: "happy work", files_touched: ["src/**"] });
  const prompt = `[${task.id};wt-${task.id}]\ndo the work`;
  const res = await f.tool.execute({ task_id: task.id, prompt }, { sessionID: ROOT });
  const body = parse(res);
  assert.equal(body.ok, true);
  assert.equal(body.task_id, task.id);
  assert.equal(body.worktree_id, "wt-" + task.id);
  assert.equal(body.header, task.header);
  assert.equal(body.sessionID, CHILD);
  assert.equal(body.status, "running");
  assert.equal(body.workspace, "git");
  assert.equal(body.agent, "worker");
  assert.ok(body.worktree.endsWith(path.join("wt", "wt-" + task.id)));
  assert.ok(typeof body.brief === "string" && body.brief.length > 0);

  const kinds = f.calls.map((c) => c[0]);
  assert.deepEqual(kinds, ["create", "move", "update", "subagent"]);
  const createInput = f.calls[0][1];
  assert.equal(createInput.parentID, ROOT);
  assert.equal(createInput.agent, "worker");
  assert.equal(createInput.title, "happy work");
  assert.equal(f.calls[1][1].sessionID, CHILD);
  assert.equal(f.calls[1][1].directory, body.worktree);
  assert.equal(f.calls[2][1].sessionID, CHILD);
  assert.ok(Array.isArray(f.calls[2][1].permissions), "permissions applied");
  const subInput = f.calls[3][1];
  assert.deepEqual(subInput, {
    agent: "worker",
    description: "happy work",
    prompt,
    sessionID: CHILD,
  });
  assert.equal(f.calls[3][2].sessionID, ROOT);
  assert.equal(typeof f.calls[3][2].progress, "function");

  const stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "running");
  assert.equal(stored.session_id, CHILD);
  assert.equal(stored.attached, true);
  const bind = f.store.readBind();
  assert.equal(bind[sanitize(CHILD)], ROOT);
  const board = f.store.readBoard(ROOT);
  assert.equal(board.messages.length, 1);
  assert.equal(board.messages[0].type, "INFO");
  assert.equal(board.messages[0].to, "ALL");
  assert.equal(board.messages[0].from, CHILD);
  assert.equal(board.messages[0].body, `${task.header} ACK: brief received`);
  assert.equal(board.dedupe[`${CHILD}|auto-ack|${task.id}`], board.messages[0].id);
});

test("dispatch passes hidden board-dispatcher agent and caller session to subagent.execute", async (t) => {
  const f = fixture(t);
  const task = await createReady(f, { title: "identity check" });
  const res = await f.tool.execute(
    { task_id: task.id, prompt: `[${task.id};wt-${task.id}]\ndo work` },
    { sessionID: ROOT },
  );
  assert.equal(parse(res).ok, true);
  const ctx = f.calls.find((c) => c[0] === "subagent")[2];
  assert.equal(ctx.agent, "board-dispatcher");
  assert.equal(ctx.sessionID, ROOT);
  assert.equal(typeof ctx.progress, "function");
});

test("missing and unknown task are refused before any session or subagent call", async (t) => {
  const f = fixture(t);
  const missing = parse(await f.tool.execute({ task_id: "", prompt: "x" }, { sessionID: ROOT }));
  assert.equal(missing.error, "Conflict");
  assert.match(missing.message, /task_id/);
  const unknown = parse(await f.tool.execute({ task_id: "t-nope", prompt: "x" }, { sessionID: ROOT }));
  assert.match(unknown.message, /Unknown task/);
  const blank = parse(await f.tool.execute({ task_id: "t-nope", prompt: "   " }, { sessionID: ROOT }));
  assert.match(blank.message, /prompt/);
  assert.deepEqual(f.calls, []);
});

test("not ready task is refused", async (t) => {
  const f = fixture(t);
  const dep = await createReady(f, { title: "dep" });
  const queued = await createReady(f, { title: "queued", deps: [dep.id] });
  assert.equal(queued.status, "queued");
  const out = parse(await f.tool.execute({ task_id: queued.id, prompt: "x" }, { sessionID: ROOT }));
  assert.equal(out.error, "Conflict");
  assert.match(out.message, /task not ready \(queued\)/);
  assert.deepEqual(f.calls, []);
});

test("ready task with undone deps is refused with deps message", async (t) => {
  const f = fixture(t);
  const dep = await createReady(f, { title: "dep" });
  const child = await createReady(f, { title: "child", deps: [dep.id] });
  const state = f.store.readTasks(ROOT);
  state.tasks[child.id].status = "ready";
  f.store.writeTasks(ROOT, state);
  const out = parse(await f.tool.execute({ task_id: child.id, prompt: "x" }, { sessionID: ROOT }));
  assert.match(out.message, /deps not done/);
  assert.deepEqual(f.calls, []);
});

test("caller worker slot capacity is enforced", async (t) => {
  const f = fixture(t, { maxWorkers: 1 });
  const running = await createReady(f, { title: "running" });
  await f.tasks.admit(ROOT, running.header, ROOT);
  await f.tasks.bindSession(ROOT, running.id, "ses-existing");
  const next = await createReady(f, { title: "next" });
  const out = parse(await f.tool.execute({ task_id: next.id, prompt: "x" }, { sessionID: ROOT }));
  assert.match(out.message, /worker slots are full/);
  assert.deepEqual(f.calls, []);
  assert.equal(f.tasks.get(ROOT, next.id).status, "ready");
});

test("task already bound to another session is refused", async (t) => {
  const f = fixture(t);
  const task = await createReady(f);
  const state = f.store.readTasks(ROOT);
  state.tasks[task.id].session_id = "ses-other";
  f.store.writeTasks(ROOT, state);
  const out = parse(await f.tool.execute({ task_id: task.id, prompt: "x" }, { sessionID: ROOT }));
  assert.match(out.message, /already bound to session ses-other/);
  assert.deepEqual(f.calls, []);
});

test("missing subagent tool is refused before session.create", async (t) => {
  const f = fixture(t, { tools: [{ name: "board_post", execute: async () => ({}) }] });
  const task = await createReady(f);
  const out = parse(await f.tool.execute({ task_id: task.id, prompt: "x" }, { sessionID: ROOT }));
  assert.match(out.message, /subagent.*unavailable/);
  assert.deepEqual(f.calls, []);
  assert.equal(f.tasks.get(ROOT, task.id).status, "ready");
});

test("namespace tool name resolves to subagent; string model passes through", async (t) => {
  const f = fixture(t);
  f.ctx.tool.list = async () => [
    {
      name: "mcp__host__subagent",
      execute: async (input, context) => {
        f.calls.push(["subagent", input, context]);
        return { metadata: { status: "running" } };
      },
    },
  ];
  const task = await createReady(f, { title: "model task", agent: "researcher" });
  const res = await f.tool.execute(
    { task_id: task.id, prompt: "go", model: "mock/spike" },
    { sessionID: ROOT },
  );
  assert.equal(parse(res).ok, true);
  const createInput = f.calls.find((c) => c[0] === "create")[1];
  assert.equal(createInput.agent, "researcher", "task.agent wins over config.worker_agent");
  assert.equal(createInput.model, "mock/spike");
  const sub = f.calls.find((c) => c[0] === "subagent")[1];
  assert.equal(sub.agent, "researcher");
});

test("agent, model object and description are forwarded to session.create and subagent", async (t) => {
  const f = fixture(t, { createResult: { id: "ses-plain-id" } });
  const task = await createReady(f, { title: "task title" });
  const res = await f.tool.execute(
    {
      task_id: task.id,
      prompt: "go",
      agent: "general",
      description: "custom description",
      model: { providerID: "mock", id: "spike" },
    },
    { sessionID: ROOT },
  );
  const body = parse(res);
  assert.equal(body.sessionID, "ses-plain-id", "bare { id } create result is accepted");
  const createInput = f.calls.find((c) => c[0] === "create")[1];
  assert.deepEqual(createInput.model, { providerID: "mock", id: "spike" });
  assert.equal(createInput.agent, "general");
  assert.equal(createInput.title, "custom description");
  const sub = f.calls.find((c) => c[0] === "subagent")[1];
  assert.equal(sub.description, "custom description");
  assert.equal(sub.agent, "general");
  assert.equal(sub.sessionID, "ses-plain-id");
  assert.equal(f.tasks.get(ROOT, task.id).session_id, "ses-plain-id");
});

test("session.create returning no id fails and releases the task", async (t) => {
  const f = fixture(t, { createResult: {} });
  const task = await createReady(f);
  const out = parse(await f.tool.execute({ task_id: task.id, prompt: "x" }, { sessionID: ROOT }));
  assert.match(out.message, /no session id/);
  assert.equal(f.calls.filter((c) => c[0] === "subagent").length, 0);
  const stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "ready");
  assert.equal(stored.session_id, null);
});

test("attach failure returns child session id and never calls subagent", async (t) => {
  const f = fixture(t, { updateThrows: true });
  const task = await createReady(f);
  const res = await f.tool.execute({ task_id: task.id, prompt: "x" }, { sessionID: ROOT });
  assert.equal(res.isError, true);
  const body = parse(res);
  assert.equal(body.error, "Conflict");
  assert.match(body.message, /Attach failed for task/);
  assert.match(body.message, /update boom/);
  assert.equal(body.task_id, task.id);
  assert.equal(body.sessionID, CHILD);
  assert.equal(f.calls.filter((c) => c[0] === "subagent").length, 0);
  const stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "ready");
  assert.equal(stored.session_id, null);
});

test("subagent execute failure releases the reservation and reports the error", async (t) => {
  const f = fixture(t);
  f.ctx.tool.list = async () => [
    {
      name: "subagent",
      execute: async () => {
        throw new Error("subagent boom");
      },
    },
  ];
  const task = await createReady(f);
  const res = await f.tool.execute({ task_id: task.id, prompt: "x" }, { sessionID: ROOT });
  assert.equal(res.isError, true);
  const body = parse(res);
  assert.match(body.message, /Subagent start failed.*subagent boom/);
  assert.equal(body.sessionID, CHILD);
  const stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "ready");
});

test("isDispatch ignores board_* tools even when the prompt starts with a header", () => {
  const prompt = "[t-x;wt-t-x]\ndo work";
  assert.equal(isDispatch({ tool: "board_task_dispatch", input: { prompt } }), false);
  assert.equal(isDispatch({ tool: "board.board_task_dispatch", input: { prompt } }), false);
  assert.equal(isDispatch({ tool: "mcp__board__board_task_dispatch", input: { prompt } }), false);
  assert.equal(isDispatch({ tool: "board_task_create", input: { prompt } }), false);
  // Legacy dispatch primitives and header sniffing are unchanged.
  assert.equal(isDispatch({ tool: "subagent", input: { prompt } }), true);
  assert.equal(isDispatch({ tool: "session_prompt", input: { text: prompt } }), true);
  assert.equal(isDispatch({ tool: "bash", input: { prompt } }), true);
  assert.equal(isDispatch({ tool: "bash", input: { prompt: "echo hi" } }), false);
});

test("admission ignores board_task_dispatch events and does not mutate the task", async (t) => {
  const f = fixture(t);
  const task = await createReady(f, { title: "dispatch event" });
  const admission = createAdmission({ config: f.config, tasks: f.tasks });
  const event = {
    tool: "board_task_dispatch",
    sessionID: ROOT,
    root: ROOT,
    input: { prompt: `${task.header}\ndo work` },
  };
  assert.equal(await admission.beforeTool(event), undefined);
  let stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "ready");
  assert.equal(stored.session_id, null);
  assert.equal(stored.attempts, 0);

  const namespaced = await admission.beforeTool({ ...event, tool: "mcp__board__board_task_dispatch" });
  assert.equal(namespaced, undefined);
  stored = f.tasks.get(ROOT, task.id);
  assert.equal(stored.status, "ready");

  // Legacy header sniffing still gates a non-board tool carrying a header.
  let admits = 0;
  const legacyAdmission = createAdmission({
    config: { root: ROOT },
    tasks: {
      async admit() {
        admits += 1;
        return { ok: false, reason: "probe refusal" };
      },
    },
  });
  const legacy = await legacyAdmission.beforeTool({
    tool: "bash",
    sessionID: ROOT,
    root: ROOT,
    input: { prompt: `${task.header}\ndo work` },
  });
  assert.equal(admits, 1);
  assert.ok(legacy && legacy.block);
  assert.match(legacy.content, /probe refusal/);
});

test("schema and fail-closed role matrix", async (t) => {
  const f = fixture(t);
  assert.equal(f.tool.name, "board_task_dispatch");
  assert.deepEqual(f.tool.input.required, ["task_id", "prompt"]);
  assert.equal(f.tool.input.additionalProperties, false);
  assert.equal(f.tool.input.properties.computer, undefined, "no computer field");

  assert.ok(BOARD_TOOLS.includes("board_task_dispatch"));
  assert.ok(ROLE_TOOLS.conductor.includes("board_task_dispatch"));
  assert.equal(can("conductor", "board_task_dispatch"), true);
  assert.equal(can("conductor", "mcp__board__board_task_dispatch"), true);
  assert.equal(can("worker", "board_task_dispatch"), false);
  assert.equal(can("reviewer", "board_task_dispatch"), false);
  assert.equal(can("unbound", "board_task_dispatch"), false);
  assert.equal(can("unknown-role", "board_task_dispatch"), false);
});
