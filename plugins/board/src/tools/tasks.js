// Task tools: create, claim, attach, list, resume, cancel, verdict.
import fs from "node:fs";
import path from "node:path";
import { parseHeader } from "../ids.js";
import { toolName } from "../roles.js";
import { goalStale, worktreeIdOf } from "../tasks/rules.js";
import { attachReviewerSession, canonicalBasis, autoAttachSession } from "../host/binding.js";
import {
  ctxBoard,
  headerFor,
  log,
  resolveRoot,
  sanitizeRoot,
  TAG,
} from "./context.js";
import { errJson, okJson, renderTaskTable, taskPayload } from "./render.js";
// Live binding: markLoaded() in the plugin setup updates it after this import.
import { loadedAt } from "../load-state.js";

export { taskPayload } from "./render.js";

export const HOOKS_STALE_WARNING =
  "board hooks.js changed after this module loaded; restart OpenCode before dispatching, or the task will not attach";

// Internal permission identity for board_task_dispatch; keeps the caller's subagent permission denied.
const DISPATCH_PERMISSION_AGENT = "board-dispatcher";

// True when hooks.js on disk is newer than the module instance that loaded it.
export function hooksStale(mtimeMs, loaded) {
  return Number.isFinite(mtimeMs) && mtimeMs > Number(loaded || 0) + 1000;
}

function taskBrief(task) {
  return task && task.brief ? String(task.brief) : null;
}

function absoluteBrief(task) {
  const brief = taskBrief(task);
  if (!brief) return null;
  if (path.isAbsolute(brief)) return brief;
  const base = task && task.worktree && task.worktree.path ? task.worktree.path : process.cwd();
  return path.resolve(base, brief);
}

export function normalizeList(v) {
  if (v == null || v === "") return [];
  if (Array.isArray(v)) return v.map((x) => String(x).trim()).filter(Boolean);
  return String(v)
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);
}

export function briefTask(task, state = null) {
  if (!task) return {};
  return {
    id: task.id,
    status: task.status,
    agent: task.agent,
    title: task.title,
    deps: task.deps || [],
    attempts: task.attempts || 0,
    session_id: task.session_id || null,
    worktree: task.worktree ? task.worktree.path || task.worktree.id : null,
    parent_task_id: task.parent_task_id == null ? null : String(task.parent_task_id),
    review_mode: task.review_mode || "none",
    review_state: task.review_state || "none",
    reviewer_session_id: task.reviewer_session_id == null ? null : String(task.reviewer_session_id),
    reviewer_session_ids: Array.isArray(task.reviewer_session_ids) ? [...task.reviewer_session_ids] : [],
    review_round: Number.isFinite(Number(task.review_round)) ? Number(task.review_round) : 0,
    review_requested_at: task.review_requested_at ?? null,
    review_started_at: task.review_started_at ?? null,
    review_deadline_at: task.review_deadline_at ?? null,
    ...(goalStale(task, state) ? { goal_stale: true } : {}),
  };
}

export function treeRows(tasks, state = null) {
  const rows = (tasks || []).map((t) => briefTask(t, state));
  const byId = new Map(rows.map((r) => [r.id, r]));
  const children = new Map();
  const roots = [];
  for (const r of rows) {
    const parent = r.parent_task_id && byId.has(r.parent_task_id) ? r.parent_task_id : null;
    if (parent) {
      if (!children.has(parent)) children.set(parent, []);
      children.get(parent).push(r);
    } else {
      roots.push(r);
    }
  }
  const out = [];
  const seen = new Set();
  const walk = (row, depth) => {
    if (seen.has(row.id)) return;
    seen.add(row.id);
    out.push({ ...row, title: "  ".repeat(depth) + row.title });
    for (const child of children.get(row.id) || []) walk(child, depth + 1);
  };
  for (const r of roots) walk(r, 0);
  for (const r of rows) if (!seen.has(r.id)) walk(r, 0); // cycles / orphans
  return out;
}

export function taskCreateTool(deps, config) {
  return {
    name: "board_task_create",
    description:
      "Create a board task and return its stable header. The worktree id is derived, not created." +
      " Use as: create task, then board_task_dispatch(task_id, prompt) (or subagent(agent=worker, prompt='[task;wt-task]\\n...')." +
      " brief_text is persisted by the board; a brief path alone writes nothing.",
    input: {
      type: "object",
      properties: {
        title: { type: "string", description: "One-line task title" },
        deps: {
          anyOf: [{ type: "array", items: { type: "string" } }, { type: "string" }],
          description: "Task ids that must be done first (array or comma-separated)",
        },
        brief: { type: "string", description: "Brief path, usually .opencode/swarm/briefs/<swarm>/<task>.md" },
        brief_text: { type: "string", maxLength: 16384, description: "Brief markdown written by the board into the canonical checkout" },
        agent: { type: "string", description: "Worker agent name (default worker)" },
        max_attempts: { type: "number", description: "Retry budget (default from config)" },
        files_touched: {
          anyOf: [{ type: "array", items: { type: "string" } }, { type: "string" }],
          description: "Declared write scope globs",
        },
        workspace: {
          type: "string",
          enum: ["git", "read", "direct", "shadow"],
          description: "Workspace mode: git (default), read, direct, or shadow",
        },
        shell: { type: "boolean", description: "Allow shell in direct mode (default false)" },
        parent_task_id: { type: "string", description: "Optional parent task id (metadata only)" },
        review_mode: { type: "string", enum: ["self", "subagent"], description: "Who reviews: self or subagent" },
        worktree_key: {
          type: "string",
          description: "Shared worktree key (problem slug): tasks with one key share one worktree path and branch",
        },
        role: {
          type: "string",
          description: "Recorded metadata (worker, reviewer, ...): permissions come from the session's bound role, never from this field",
        },
        priority: {
          type: "integer",
          minimum: 0,
          maximum: 2,
          description: "Task priority 0 (highest) to 2 (lowest), default 1",
        },
      },
      required: ["title"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const title = String((args && args.title) || "").trim();
      if (!title) return { content: errJson("`title` is required.") };
      const { root } = await ctxBoard(deps, context);
      const depsList = normalizeList(args && args.deps);
      const files = normalizeList(args && args.files_touched);
      const maxAttempts = Number(args && args.max_attempts);
      const parentTaskId = args && args.parent_task_id ? String(args.parent_task_id) : null;
      const task = await deps.tasks.create(root, {
        title,
        deps: depsList,
        brief: String((args && args.brief) || ""),
        agent: String((args && args.agent) || config.worker_agent || "worker"),
        max_attempts: Number.isFinite(maxAttempts) && maxAttempts > 0 ? Math.floor(maxAttempts) : config.max_attempts,
        files_touched: files,
        workspace: String((args && args.workspace) || "git"),
        shell: (args && args.shell) === true,
        parent_task_id: parentTaskId,
        review_mode: args && args.review_mode ? String(args.review_mode) : null,
        worktree_key: args && args.worktree_key ? String(args.worktree_key) : null,
        role: args && args.role ? String(args.role) : null,
        priority: args && args.priority !== undefined ? args.priority : 1,
        created_by: (context && context.sessionID) || null,
      });
      if (!task) return { content: errJson("Task creation failed.") };
      const briefText = String((args && args.brief_text) || "").trim();
      if (briefText) {
        // Briefs live in board state, not the watched config checkout.
        const abs = path.join(deps.store.dir, "briefs", sanitizeRoot(root), task.id + ".md");
        fs.mkdirSync(path.dirname(abs), { recursive: true });
        fs.writeFileSync(abs, briefText, "utf8");
        await deps.tasks.setBrief(root, task.id, abs);
        task.brief = abs;
      }
      const wtId = worktreeIdOf(task);
      const payload = {
        task_id: task.id,
        worktree_id: wtId,
        header: task.header || headerFor(task.id, wtId),
        status: task.status,
        brief: task.brief || null,
        workspace: task.workspace || "git",
      };
      try {
        const { mtimeMs } = fs.statSync(new URL("../hooks.js", import.meta.url));
        if (hooksStale(mtimeMs, loadedAt)) {
          payload.hooks_stale = true;
          payload.warning = HOOKS_STALE_WARNING;
          log("hooks.js is newer than the loaded board module; restart required", String(mtimeMs));
        }
      } catch {
        /* freshness check must never block creation */
      }
      return { content: okJson(payload) };
    },
  };
}

export function taskClaimTool(deps) {
  return {
    name: "board_task_claim",
    description:
      "Pre-create the worktree for a task (idempotent) and return the same stable header." +
      " Optional: admission_mode=auto creates it during the subagent hook instead.",
    input: {
      type: "object",
      properties: { task_id: { type: "string", description: "Task id from board_task_create" } },
      required: ["task_id"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const id = String((args && args.task_id) || "").trim();
      if (!id) return { content: errJson("`task_id` is required.") };
      const { root } = await ctxBoard(deps, context);
      const task = deps.tasks.get(root, id);
      if (!task) return { content: errJson("Unknown task '" + id + "'.") };
      let baseDir;
      try {
        baseDir = await canonicalBasis(deps, context && context.sessionID);
      } catch (e) {
        return { content: errJson("No canonical directory: " + String((e && e.message) || e)) };
      }
      const claimed = await deps.tasks.claim(root, id, { baseDir });
      return { content: okJson(taskPayload(claimed)) };
    },
  };
}

export function taskAttachTool(deps) {
  return {
    name: "board_task_attach",
    description:
      "Fallback for a missing auto-attach, not the first action. The board attaches a" +
      " dispatched child automatically; call this only when a tool returns NOT ATTACHED." +
      " Binds the board, moves this session into the task worktree, grants worktree-scoped" +
      " writes, marks the task attached/running, and posts the ACK once." +
      " Call with the header from the BOARD BLOCK.",
    input: {
      type: "object",
      properties: {
        header: { type: "string", description: "[<task-id>;<worktree-id>] from the prompt" },
        role: {
          type: "string",
          enum: ["worker", "reviewer"],
          description: "reviewer takes the review seat; it never touches session_id, attach, or worktree",
        },
      },
      required: ["header"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const sessionID = (context && context.sessionID) || "";
      if (!sessionID) return { content: errJson("board_task_attach needs a session id.") };
      const parsed = parseHeader((args && args.header) || "");
      if (!parsed.ok)
        return { content: errJson("`header` must be exactly [<task-id>;<worktree-id>] on the first line.") };
      const root = await resolveRoot(deps.ctx, sessionID, deps.store);
      if (args && args.role === "reviewer") {
        if (!root || root === "default") return { content: errJson("No board root for this session.") };
        const current = deps.tasks.get(root, parsed.taskId);
        if (!current) return { content: errJson("Unknown task '" + parsed.taskId + "'.") };
        if (String(current.status) !== "review")
          return { content: errJson("reviewer seat requires status review (got " + current.status + ")") };
        const res = await attachReviewerSession(deps, {
          root,
          taskId: parsed.taskId,
          sessionID,
          header: (args && args.header) || "",
        });
        if (!res.ok) return { content: errJson(res.error) };
        const task = res.task || {};
        return {
          content: okJson({
            ok: true,
            role: "reviewer",
            task_id: parsed.taskId,
            worktree_id: worktreeIdOf(task, parsed.taskId),
            worktree: res.worktree || (task.worktree && task.worktree.path) || null,
            workspace: task.workspace || "git",
            brief: absoluteBrief(task),
            status: "review",
            review_state: task.review_state || "active",
            review_deadline_at: task.review_deadline_at || null,
            protocol: "Attached as reviewer. Verdict with board_verdict; a RESULT from this seat never transitions the task.",
          }),
        };
      }
      const result = await autoAttachSession(deps, {
        root,
        taskId: parsed.taskId,
        sessionID,
        header: (args && args.header) || "",
        postAck: true,
      });
      if (!result.ok) return { content: errJson(result.error) };
      const task = deps.tasks.get(root, parsed.taskId) || result.task;
      const brief = absoluteBrief(result.task || task);
      return {
        content: okJson({
          ok: true,
          ...(result.already ? { already: true } : {}),
          task_id: parsed.taskId,
          worktree_id: worktreeIdOf(result.task, parsed.taskId),
          worktree: result.worktree || (result.task && result.task.worktree && result.task.worktree.path) || null,
          workspace: task.workspace || "git",
          brief,
          status: result.task ? result.task.status : "running",
          protocol: "ACK is posted by the board; do not duplicate it. STATUS every 8 counted calls (gate blocks mutating tools at 16 calls). ASK on the first blocker. RESULT to ALL.",
        }),
      };
    },
  };
}

// Built-in subagent tool from the host's live tool registry, by last name segment.
async function findSubagentTool(deps) {
  const api = deps && deps.ctx && deps.ctx.tool;
  if (!api || typeof api.list !== "function") return null;
  let list;
  try {
    list = await api.list();
  } catch {
    return null;
  }
  if (list && !Array.isArray(list) && Array.isArray(list.data)) list = list.data;
  if (!Array.isArray(list)) return null;
  return list.find((t) => t && toolName(t.name || t.id) === "subagent") || null;
}

async function releaseTask(deps, root, id) {
  if (deps && deps.tasks && typeof deps.tasks.release === "function") {
    try {
      await deps.tasks.release(root, id);
    } catch {
      /* the reservation will stall; nothing better to do from here */
    }
  }
}

export function taskDispatchTool(deps, config = {}) {
  return {
    name: "board_task_dispatch",
    description:
      "Deterministically dispatch a ready board task: validate it, create the child session, attach it" +
      " to the task worktree before any prompt, then start the built-in subagent tool on that existing" +
      " session. Use this instead of calling subagent directly for a board task; return its JSON result.",
    input: {
      type: "object",
      properties: {
        task_id: { type: "string", description: "Ready task id from board_task_create" },
        prompt: { type: "string", description: "Prompt for the child session (first line is the task header)" },
        agent: { type: "string", description: "Override task.agent / config.worker_agent" },
        model: {
          anyOf: [
            {
              type: "object",
              properties: {
                providerID: { type: "string" },
                id: { type: "string" },
              },
              required: ["providerID", "id"],
            },
            { type: "string" },
          ],
          description: "Optional model, passed through to session.create",
        },
        description: { type: "string", description: "Subagent job description (defaults to task.title)" },
      },
      required: ["task_id", "prompt"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const input = args && typeof args === "object" ? args : {};
      const id = String(input.task_id || "").trim();
      const prompt = String(input.prompt || "");
      if (!id) return { content: errJson("`task_id` is required.") };
      if (!prompt.trim()) return { content: errJson("`prompt` is required.") };
      const sessionID = (context && context.sessionID) || "";
      if (!sessionID) return { content: errJson("board_task_dispatch needs a calling session id.") };
      const { root } = await ctxBoard(deps, context);
      const task = deps.tasks.get(root, id);
      if (!task) return { content: errJson("Unknown task '" + id + "'.") };
      if (String(task.status) !== "ready")
        return { content: errJson(`Dispatch refused for task '${id}': task not ready (${task.status})`) };
      if (task.session_id != null && task.session_id !== "")
        return {
          content: errJson(
            `Task '${id}' is already bound to session ${task.session_id}; reuse that session instead of dispatching again.`,
          ),
        };

      const subagent = await findSubagentTool(deps);
      if (!subagent) return { content: errJson("Built-in `subagent` tool is unavailable; cannot dispatch.") };

      const header = task.header || headerFor(task.id, worktreeIdOf(task));
      const admitted = await deps.tasks.admit(root, header, sessionID);
      if (!admitted || !admitted.ok)
        return { content: errJson("Dispatch refused for task '" + id + "': " + ((admitted && admitted.reason) || "not admitted")) };
      const reserved = admitted.task || task;
      const agent = String(input.agent || reserved.agent || config.worker_agent || "worker");
      const description = String(input.description || reserved.title || id);
      const model =
        input.model && typeof input.model === "object" ? input.model : input.model ? String(input.model) : null;

      const sessionApi = deps.ctx && deps.ctx.session;
      let childID;
      try {
        if (!sessionApi || typeof sessionApi.create !== "function")
          throw new Error("session.create is unavailable in this host.");
        const created = await sessionApi.create({
          parentID: sessionID,
          agent,
          title: description,
          ...(model ? { model } : {}),
        });
        childID = created && (created.id || (created.data && created.data.id));
        if (!childID) throw new Error("session.create returned no session id.");
      } catch (e) {
        await releaseTask(deps, root, id);
        return {
          content: errJson("Could not create child session for task '" + id + "': " + String((e && e.message) || e)),
        };
      }
      childID = String(childID);

      let attached;
      try {
        attached = await autoAttachSession(deps, { root, taskId: id, sessionID: childID, postAck: true });
      } catch (e) {
        attached = { ok: false, error: String((e && e.message) || e) };
      }
      if (!attached || !attached.ok) {
        await releaseTask(deps, root, id);
        return {
          content: JSON.stringify(
            {
              error: "Conflict",
              message: `Attach failed for task '${id}': ${(attached && attached.error) || "unknown error"}`,
              task_id: id,
              sessionID: childID,
            },
            null,
            2,
          ),
          isError: true,
        };
      }
      const attachedTask = attached.task || deps.tasks.get(root, id) || reserved;
      const wtId = worktreeIdOf(attachedTask, id);
      const progress = async (event) => {
        try {
          if (deps.liveness && typeof deps.liveness.note === "function") deps.liveness.note(childID, event);
          else if (deps.liveness && typeof deps.liveness.ingest === "function" && event) {
            deps.liveness.ingest({
              ...(event && typeof event === "object" ? event : { data: event }),
              sessionID: childID,
              type: (event && typeof event === "object" && (event.type || event.event)) || "subagent.progress",
            });
          }
        } catch {
          /* progress bookkeeping is best-effort */
        }
      };

      let result;
      try {
        result = await subagent.execute(
          { agent, description, prompt, sessionID: childID },
          { ...(context || {}), sessionID, agent: DISPATCH_PERMISSION_AGENT, progress },
        );
      } catch (e) {
        await releaseTask(deps, root, id);
        return {
          content: JSON.stringify(
            {
              error: "Conflict",
              message: `Subagent start failed for task '${id}': ${String((e && e.message) || e)}`,
              task_id: id,
              sessionID: childID,
            },
            null,
            2,
          ),
          isError: true,
        };
      }
      const status = (result && result.metadata && result.metadata.status) || attachedTask.status || "running";
      return {
        content: okJson({
          ok: true,
          task_id: id,
          worktree_id: wtId,
          header: attachedTask.header || headerFor(id, wtId),
          worktree: attached.worktree || (attachedTask.worktree && attachedTask.worktree.path) || null,
          workspace: attachedTask.workspace || "git",
          brief: absoluteBrief(attachedTask),
          sessionID: childID,
          agent,
          status,
          ...(model ? { model } : {}),
        }),
      };
    },
  };
}

export function taskListTool(deps) {
  return {
    name: "board_task_list",
    description: "Compact table of board tasks. Optional filter by status, agent, or task ids.",
    input: {
      type: "object",
      properties: {
        status: { type: "string", description: "Filter by task status" },
        agent: { type: "string", description: "Filter by agent" },
        task_id: { type: "string", description: "One task id" },
        tree: { type: "boolean", description: "Group children under parent_task_id and indent (metadata only)" },
      },
      additionalProperties: false,
    },
    async execute(args, context) {
      const { root } = await ctxBoard(deps, context);
      const filter = {};
      if (args && args.status) filter.status = String(args.status);
      if (args && args.agent) filter.agent = String(args.agent);
      if (args && args.task_id) filter.id = String(args.task_id);
      const list = deps.tasks.list(root, filter);
      const board = deps.store.readBoard(root);
      if (args && args.tree === true) return { content: renderTaskTable(treeRows(list, board), deps) };
      const rows = list.map((t) => briefTask(t, board));
      return { content: renderTaskTable(rows, deps) };
    },
  };
}

async function interruptSession(deps, sessionID, reason) {
  if (!sessionID) return;
  try {
    const api = deps.ctx && deps.ctx.session;
    if (api && typeof api.interrupt === "function")
      await api.interrupt({ sessionID, resume: false });
  } catch (e) {
    log("interrupt on " + reason + " failed", String((e && e.message) || e));
  }
}

export function taskResumeTool(deps) {
  return {
    name: "board_task_resume",
    description: "Main only: move a stalled/failed/waiting/blocked/review/cancelled task back to ready for a new attempt.",
    input: {
      type: "object",
      properties: {
        task_id: { type: "string", description: "Task id" },
        note: { type: "string", description: "Optional note for the new attempt" },
      },
      required: ["task_id"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const sessionID = (context && context.sessionID) || "";
      const root = await resolveRoot(deps.ctx, sessionID, deps.store);
      if (!deps.store.isCallerAuthorized(root, sessionID))
        return { content: errJson("Only the root ('main') session can resume tasks. Call board_read first.") };
      const id = String((args && args.task_id) || "").trim();
      if (!id) return { content: errJson("`task_id` is required.") };
      const task = deps.tasks.get(root, id);
      if (!task) return { content: errJson("Unknown task '" + id + "'.") };
      if (!["stalled", "failed", "waiting", "blocked", "review", "cancelled"].includes(task.status))
        return { content: errJson("Task '" + id + "' is " + task.status + "; resume only applies to stalled/failed/waiting/blocked/review/cancelled.") };
      await interruptSession(deps, task.session_id, "resume");
      const note = String((args && args.note) || "");
      const patch = { session_id: null, attempts: (task.attempts || 0) + 1, fresh_seq: true };
      if (note) patch.resume_note = note;
      const next = await deps.tasks.transition(root, id, "ready", patch);
      return { content: okJson(taskPayload(next)) };
    },
  };
}

export function taskCancelTool(deps) {
  return {
    name: "board_task_cancel",
    description: "Main only: stop a task and its session. Keeps the worktree unless you call board_worktree_remove.",
    input: {
      type: "object",
      properties: {
        task_id: { type: "string", description: "Task id" },
        reason: { type: "string", description: "Why the task is being cancelled" },
      },
      required: ["task_id", "reason"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const sessionID = (context && context.sessionID) || "";
      const root = await resolveRoot(deps.ctx, sessionID, deps.store);
      if (!deps.store.isCallerAuthorized(root, sessionID))
        return { content: errJson("Only the root ('main') session can cancel tasks. Call board_read first.") };
      const id = String((args && args.task_id) || "").trim();
      const reason = String((args && args.reason) || "").trim();
      if (!id || !reason) return { content: errJson("`task_id` and `reason` are required.") };
      const task = deps.tasks.get(root, id);
      if (!task) return { content: errJson("Unknown task '" + id + "'.") };
      await interruptSession(deps, task.session_id, "cancel");
      const next = await deps.tasks.transition(root, id, "cancelled", {
        cancel_reason: reason,
        ended_at: Date.now(),
      });
      return { content: okJson(taskPayload(next)) };
    },
  };
}

// "Main" for a root: the root itself, a top-level session bound to it, or its
// recorded owner. Falls back to equality-only (then refusal) without a lookup.
async function callerIsMain(deps, root, caller) {
  if (!caller) return false;
  if (typeof deps.store.isCallerMain !== "function") return caller === String(root);
  const getSession = async (sessionID) => {
    const api = deps.ctx && deps.ctx.session;
    if (!api || typeof api.get !== "function") return null;
    return api.get({ sessionID });
  };
  return deps.store.isCallerMain(root, caller, getSession);
}

export function taskVerdictTool(deps) {
  return {
    name: "board_verdict",
    description: "Main or the task's seated reviewer on review_state (main fallback when no reviewer is seated) may mark a reviewed task done or send it back for rework, with evidence.",
    input: {
      type: "object",
      properties: {
        task_id: { type: "string", description: "Task id" },
        verdict: { type: "string", enum: ["done", "rework"], description: "Verdict" },
        evidence: { type: "string", description: "Integration/test evidence or rework instructions" },
      },
      required: ["task_id", "verdict", "evidence"],
      additionalProperties: false,
    },
    async execute(args, context) {
      const sessionID = (context && context.sessionID) || "";
      const root = await resolveRoot(deps.ctx, sessionID, deps.store);
      const id = String((args && args.task_id) || "").trim();
      const verdict = String((args && args.verdict) || "");
      const evidence = String((args && args.evidence) || "").trim();
      if (!id || !evidence) return { content: errJson("`task_id` and `evidence` are required."), isError: true };
      if (verdict !== "done" && verdict !== "rework")
        return { content: errJson("`verdict` must be 'done' or 'rework'."), isError: true };
      const task = deps.tasks.get(root, id);
      if (!task) return { content: errJson("Unknown task '" + id + "'."), isError: true };
      const caller = String(sessionID || "");
      const isRoot = caller !== "" && caller === String(root);
      const isWorker = task.session_id != null && String(task.session_id) === caller;
      const isMain = !isWorker && (await callerIsMain(deps, root, caller));
      const isMainAuthority = isRoot || isMain;
      const seats = [];
      if (task.reviewer_session_id != null) seats.push(String(task.reviewer_session_id));
      if (Array.isArray(task.reviewer_session_ids))
        for (const seat of task.reviewer_session_ids) seats.push(String(seat));
      const isSeated = !isWorker && seats.includes(caller);
      // A participant bound to the root may not act as main; only a seat on
      // this task lets it verdict.
      const isBound =
        typeof deps.store.isSessionBoundToRoot === "function" &&
        deps.store.isSessionBoundToRoot(root, caller);
      // Main fills the seat only when no reviewer is seated and review is requested.
      const isMainFallback =
        !isRoot &&
        !isWorker &&
        !isSeated &&
        !isBound &&
        task.reviewer_session_id == null &&
        String(task.review_state || "none") === "requested" &&
        typeof deps.store.isCallerAuthorized === "function" &&
        deps.store.isCallerAuthorized(root, caller);
      if (!isMainAuthority && !isSeated && !isMainFallback)
        return {
          content: errJson(
            "Only the assigned reviewer, or the root ('main') session, can issue a verdict; a task's own worker cannot verdict itself.",
          ),
          isError: true,
        };
      if (task.status !== "review")
        return { content: errJson("Task '" + id + "' is " + task.status + ", not review."), isError: true };
      const state = String(task.review_state || "none");
      if (!isMainAuthority && state !== "active" && !(state === "requested" && (task.review_mode === "self" || isMainFallback)))
        return { content: errJson("Task '" + id + "' review is " + state + "; no verdict is due."), isError: true };
      const now = Date.now();
      let next;
      if (verdict === "done") {
        next = await deps.tasks.transition(root, id, "done", {
          evidence,
          ended_at: now,
          last_verdict: "done",
          review_state: "none",
          reviewer_session_id: null,
          review_deadline_at: null,
        });
        try {
          if (typeof deps.tasks.promoteReady === "function") await deps.tasks.promoteReady(root);
        } catch {
          /* best effort */
        }
      } else {
        await interruptSession(deps, task.session_id, "rework");
        next = await deps.tasks.transition(root, id, "ready", {
          evidence,
          last_verdict: "rework",
          review_state: "rework",
          reviewer_session_id: null,
          review_deadline_at: null,
          review_round: (Number(task.review_round) || 0) + 1,
          session_id: null,
        });
      }
      return { content: okJson(taskPayload(next)) };
    },
  };
}
