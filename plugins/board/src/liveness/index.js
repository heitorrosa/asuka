// Liveness: fan-in of session.* events into one in-memory map, state-driven
// stall rules and synthetic nudges. No @opencode/plugin import, no direct
// ctx.session calls: the only outbound channel is the injected `wake`.

import { ingest, seed } from "./events.js";
import { isLive, snapshot } from "./flags.js";
import { onSessionIdle, tick } from "./tick.js";

const DEFAULTS = {
  root: null,
  max_nudges: 3,
  loop_threshold: 5,
  no_progress_steps: 3,
};

export function createLiveness({ store, tasks, config = {}, wake, now = Date.now, resolveRoot } = {}) {
  const cfg = { ...DEFAULTS, ...config };
  const sessions = new Map();
  const state = { ticking: false, stopped: false };
  const wakeSeen = new Set();

  // config.root is the explicit override; otherwise the root resolved from the
  // session bind at ingest time. Never invent a root.
  function rootFor(sessionId) {
    if (cfg.root) return cfg.root;
    if (typeof resolveRoot === "function") {
      try {
        return resolveRoot(sessionId) || null;
      } catch {
        return null;
      }
    }
    return null;
  }

  function rootOf(record) {
    return (record && record.root) || cfg.root || null;
  }

  const ctx = { cfg, sessions, tasks, store, wake, now, log: undefined, state, rootFor, rootOf, wakeSeen };

  return {
    ingest: (event) => ingest(ctx, event),
    tick: () => tick(ctx),
    onSessionIdle: (sessionId) => onSessionIdle(ctx, sessionId),
    snapshot: (sessionId) => snapshot(ctx, sessionId),
    seed: (sessionId, patch = {}) => seed(ctx, sessionId, patch),
    stop() {
      state.stopped = true;
    },
    isLive: (root) => isLive(ctx, root),
  };
}

export { DEFAULTS as LIVENESS_DEFAULTS };
