// Tick loop, stall detection and the idle handler.

import { resolveTask } from "./events.js";
import { flagsFor } from "./flags.js";
import { maybeNudge, persist, postWarn, wakeReview } from "./escalation.js";
import { childrenOf, LIVE_CHILD_STATUSES } from "../tasks/rules.js";
import { resultReviewPlan } from "../tools/board.js";

function reviewPatchFor(task, at, cfg) {
  const plan = resultReviewPlan(task, task && task.session_id, at, cfg);
  if (plan) return plan.patch;
  return {
    review_state: "requested",
    reviewer_session_id: null,
    review_requested_at: at,
    review_started_at: null,
    review_round: (Number(task && task.review_round) || 0) + 1,
    review_deadline_at: null,
  };
}

// Children still in flight keep a parent out of review. Returns [] when the
// task store is unavailable so the caller keeps its previous behaviour.
function liveChildren(ctx, root, taskId) {
  if (!root || !taskId || !ctx.store || typeof ctx.store.readTasks !== "function") return [];
  try {
    return childrenOf(ctx.store.readTasks(root), taskId).filter((child) =>
      LIVE_CHILD_STATUSES.has(child.status),
    );
  } catch {
    return [];
  }
}

function blockedTarget(children) {
  return children.some((child) => child.status === "running") ? "running" : "idle";
}

const MESSAGE_TYPES = new Set(["INFO", "ASK", "RESULT", "HOLD", "VETO"]);
const BODY_RESULT = /(^|[\s:])RESULT\b/;
const BODY_ASK = /(^|[\s:])ASK\b/;

// board_post carries an explicit type; body keywords classify only legacy
// records written before type was required.
function messageKind(message) {
  if (!message) return "INFO";
  const type = message.type;
  if (MESSAGE_TYPES.has(type)) return type;
  if (type != null && type !== "") return "INFO";
  const body = String(message.body || "");
  if (BODY_RESULT.test(body)) return "RESULT";
  if (BODY_ASK.test(body)) return "ASK";
  return "INFO";
}

export async function tick(ctx) {
  const { cfg, sessions, state, tasks, now } = ctx;
  if (state.ticking || state.stopped) return [];
  state.ticking = true;
  const nudges = [];
  try {
    for (const record of sessions.values()) {
      if (state.stopped) break;
      const task = await resolveTask(ctx, record);
      if (task) {
        record.taskStatus = task.status || record.taskStatus;
        record.taskId = task.id || record.taskId;
        record.lastPostAt = Number(task.last_post_at || 0) || record.lastPostAt;
        if (task.worktree && task.worktree.id) record.worktreeId = task.worktree.id;
        if (task.attached === true) record.attached = true;
        // Heartbeat: any event from this task-bound session is proof of life,
        // so stamp the task's seen clock (last_post_at in this schema). A board
        // tool call always counts; other events count only while the session is
        // live, so a silent-but-working worker is not mistaken for a dead one
        // and an ended session stops refreshing its clock.
        const seenAt = Math.max(
          Number(record.last_board_at) || 0,
          record.ended === true ? 0 : Number(record.last_event_at) || 0,
        );
        if (
          record.taskId &&
          seenAt &&
          seenAt > (Number(task.last_post_at) || 0) &&
          typeof tasks.heartbeat === "function"
        ) {
          try {
            const stamped = await tasks.heartbeat(ctx.rootOf(record), record.taskId, seenAt);
            if (stamped) record.lastPostAt = Number(stamped.last_post_at) || record.lastPostAt;
          } catch {
            /* fail-open: a heartbeat failure never breaks the tick */
          }
        }
      }
      const timestamp = now();
      // Settlement from the worker lifecycle: the host said the session ended
      // but no RESULT was posted. That is immediate, not time-based.
      if (task && task.status === "running" && record.ended === true && !record.result_seen) {
        const endedAt = record.ended_at || record.last_event_at || 0;
        if (
          !record.escalated &&
          typeof tasks.transition === "function" &&
          liveChildren(ctx, ctx.rootOf(record), task.id).length === 0
        ) {
          try {
            await tasks.transition(ctx.rootOf(record), task.id, "stalled", {
              stall_kind: "no_result",
              stalled_at: timestamp,
              unreported_ms: endedAt ? Math.max(0, timestamp - endedAt) : 0,
            });
          } catch {
            /* derived state only */
          }
          record.taskStatus = "stalled";
          record.stall_kind = "no_result";
          record.stall_age_ms = endedAt ? Math.max(0, timestamp - endedAt) : 0;
          record.escalated = true;
          await postWarn(ctx, record, "NO_RESULT");
          continue;
        }
      }
      for (const kind of flagsFor(ctx, record, task)) {
        if (record.fired[kind]) continue; // idempotent within an event epoch
        record.fired[kind] = true;
        const payload = await maybeNudge(ctx, record, kind);
        if (payload) nudges.push(payload);
      }
    }
  } finally {
    state.ticking = false;
  }
  return nudges;
}

export async function onSessionIdle(ctx, sessionId) {
  const { cfg, sessions, store, tasks, now } = ctx;
  const record = sessions.get(sessionId);
  if (!record || !store || typeof store.readBoard !== "function") return null;
  const root = ctx.rootOf(record);
  if (!root) return null;
  let board;
  try {
    board = await store.readBoard(root);
  } catch {
    return null;
  }
  const messages = (board && board.messages) || [];
  const mine = messages.filter(
    (message) =>
      (record.taskId && message.task_id === record.taskId) ||
      message.from === sessionId ||
      message.session_id === sessionId,
  );
  const last = mine[mine.length - 1];
  const task = await resolveTask(ctx, record);
  const status = (task && task.status) || record.taskStatus;
  const attached = record.attached === true || Boolean(task && task.attached === true);
  const active = status === "dispatching" || status === "running";
  // The host reported the worker session ended (completed, error, cancelled).
  // Without a RESULT that is a settlement, not a review: tick stalls it.
  // A plain session.idle leaves `ended` false.
  const ended = record.ended === true;

  if (!last) {
    // A running lane that went idle with no posts has finished its turn:
    // review immediately, no quiet delay. Live children still block it.
    record.busy = false;
    record.idle_at = now();
    if (!ended && attached && status === "running" && record.taskId && tasks && typeof tasks.transition === "function") {
      const patch = { idle_at: record.idle_at };
      const lastPostAt = Number(task && task.last_post_at) || record.lastPostAt || 0;
      if (lastPostAt) patch.last_post_at = lastPostAt;
      const children = liveChildren(ctx, root, record.taskId);
      try {
        if (children.length) {
          const target = blockedTarget(children);
          await tasks.transition(root, record.taskId, target, patch);
          record.taskStatus = target;
        } else {
          await tasks.transition(root, record.taskId, "review", {
            ...patch,
            ...reviewPatchFor(task, record.idle_at, cfg),
          });
          record.taskStatus = "review";
          await wakeReview(ctx, root, record.taskId);
        }
      } catch {
        /* derived state only */
      }
    }
    await persist(ctx, record);
    return { kind: "IDLE", seq: 0, status: record.taskStatus };
  }

  const lastKind = messageKind(last);
  record.lastPostAt = Number(last.ts || 0) || record.lastPostAt;
  record.busy = false;
  // The RESULT may not be the final post (a STATUS can follow it), so while
  // the task is still active look for any RESULT posted since it started.
  let result = lastKind === "RESULT" ? last : null;
  if (!result && active) {
    result =
      [...mine]
        .reverse()
        .find(
          (message) =>
            Number(message.ts || 0) >= (record.started_at || 0) &&
            messageKind(message) === "RESULT",
        ) || null;
  }
  const isResult = Boolean(result);
  const isAsk = lastKind === "ASK";
  if (isResult) record.result_seen = true;

  if (record.taskId && tasks && typeof tasks.transition === "function") {
    try {
      if (result && active) {
        const patch = {
          last_post_at: Number(result.ts || 0) || record.lastPostAt,
          last_post_seq: result.seq,
        };
        const children = liveChildren(ctx, root, record.taskId);
        if (children.length) {
          const target = blockedTarget(children);
          await tasks.transition(root, record.taskId, target, patch);
          record.taskStatus = target;
        } else {
          await tasks.transition(root, record.taskId, "review", {
            ...patch,
            ...reviewPatchFor(task, patch.last_post_at, cfg),
          });
          record.taskStatus = "review";
          await wakeReview(ctx, root, record.taskId);
        }
      } else if (isAsk) {
        await tasks.transition(root, record.taskId, "waiting", { last_post_at: record.lastPostAt, last_post_seq: last.seq });
        record.taskStatus = "waiting";
      } else if (status === "dispatching" || status === "running") {
        // A running lane that went idle is done for this turn: report it for
        // verdict when attached even without a RESULT; dispatching keeps idle.
        // Live children hold the parent back from review.
        const children = liveChildren(ctx, root, record.taskId);
        if (ended && status === "running" && children.length === 0) {
          // The host ended the worker without a RESULT: leave it running so
          // tick settles it as stalled/no_result immediately.
          record.idle_at = now();
        } else {
          const target = children.length
            ? blockedTarget(children)
            : status === "running" && attached
              ? "review"
              : "idle";
          const patch = { last_post_seq: last.seq, idle_at: now() };
          if (record.lastPostAt) patch.last_post_at = record.lastPostAt;
          if (target === "review") Object.assign(patch, reviewPatchFor(task, now(), cfg));
          await tasks.transition(root, record.taskId, target, patch);
          record.taskStatus = target;
          record.idle_at = now();
          if (target === "review") {
            await wakeReview(ctx, root, record.taskId);
          }
        }
      }
    } catch {
      /* derived state only */
    }
  }
  await persist(ctx, record);
  return { kind: isResult ? "RESULT" : isAsk ? "ASK" : lastKind, seq: last.seq || 0 };
}
