// Flag and snapshot computation over the shared lane records. Flags come from
// observable state and counters, never from elapsed time.

export const ACTIVE = new Set(["dispatching", "running"]);

export function flagsFor(ctx, record, task) {
  const { cfg } = ctx;
  // Only lanes with a task are stall-flag eligible; the main session has no taskId.
  if (!record.taskId) return [];
  const flags = [];
  const status = (task && task.status) || record.taskStatus || "unknown";
  if (record.same_tool_run >= cfg.loop_threshold) flags.push("LOOP");
  else if (record.stepsWithoutTool >= cfg.no_progress_steps) flags.push("NO_PROGRESS");
  if (status === "running" && record.ended === true && !record.result_seen) flags.push("UNREPORTED");
  if (ACTIVE.has(status) && !record.attached) flags.push("UNATTACHED");
  return [...new Set(flags)];
}

export function snapshot(ctx, sessionId) {
  const record = ctx.sessions.get(sessionId);
  if (!record) return null;
  return {
    sessionID: record.sessionID,
    taskId: record.taskId || null,
    status: record.taskStatus || "unknown",
    attached: Boolean(record.attached),
    worktreeId: record.worktreeId || null,
    root: ctx.rootOf(record),
    lastPostAt: record.lastPostAt || 0,
    unread: record.unread || 0,
    asks: record.asks || 0,
    nudges: record.nudges || 0,
    lastNudgeAt: record.last_nudge_at || 0,
    startedAt: record.started_at || 0,
    lastEventAt: record.last_event_at || 0,
    idleAt: record.idle_at || 0,
  };
}

export function isLive(ctx, root) {
  if (!root) return false;
  for (const record of ctx.sessions.values()) {
    if (ctx.rootOf(record) === root) return true;
  }
  return false;
}
