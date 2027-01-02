// Scheduler: one-shot tool/event boundary pump driving queued-task promotion,
// a liveness pass and the pending-task footer. No timers; all I/O stays in
// tasks/liveness/store, wake and log are injected.

// Ready/review tasks become a footer on board_* tool results (hooked in
// hooks.js), never a chat wake. Pure and injectable so the hook and the pump
// share one counting rule. Counts state, never age.
export async function pendingSummary({ tasks, root } = {}) {
  if (!root || !tasks || typeof tasks.list !== "function") return { count: 0, text: "" };
  let all;
  try {
    all = (await tasks.list(root, {})) || [];
  } catch {
    return { count: 0, text: "" };
  }
  const count = all.filter(
    (task) => task && (task.status === "ready" || task.status === "review"),
  ).length;
  return { count, text: count > 0 ? `[board] ${count} pending task(s); post a verdict or resume them.` : "" };
}

export function createScheduler({
  tasks,
  liveness,
  config = {},
  roots,
  log,
  store,
  wake,
  now = Date.now,
} = {}) {
  let running = false;
  const cfg = config && typeof config === "object" ? config : {};

  function warn(what, e) {
    if (typeof log === "function") log(what, String((e && e.message) || e));
  }

  // Exposed for callers (and tests): pending footers never need the pump.
  function summarize(ctx) {
    const root = ctx && typeof ctx === "object" ? ctx.root : ctx;
    return pendingSummary({ tasks, root });
  }

  async function tick() {
    // A slow promote/liveness pass skips the next boundary instead of stacking.
    if (running) return false;
    running = true;
    try {
      const list = typeof roots === "function" ? roots() || [] : [];
      if (tasks && typeof tasks.promoteReady === "function") {
        for (const root of list) {
          try {
            await tasks.promoteReady(root);
          } catch (e) {
            warn("promoteReady failed", e);
          }
        }
      }
      if (liveness && typeof liveness.tick === "function") {
        try {
          await liveness.tick();
        } catch (e) {
          warn("liveness.tick failed", e);
        }
      }
      return true;
    } finally {
      running = false;
    }
  }

  return { tick, pendingSummary: summarize };
}
