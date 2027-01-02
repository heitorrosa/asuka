// Wake delivery for the board plugin, kept host-free so tests can drive it.
// Delivery defaults to "steer" so wakes interrupt a busy worker at the next
// model call rather than waiting for idle. session.synthetic starts the agent
// by default (resume defaults true; it does not start a turn only with
// resume:false or a staged revert), so it is the preferred delivery. The
// prompt shapes stay as fallback for older hosts.

// Short tag for the wake metadata: review, stall, debt, admission, pending,
// direct. Derived from the rendered text so callers keep their wake(target,
// text) signature.
export function wakeKind(text) {
  const t = String(text || "");
  if (/REVIEW/i.test(t)) return "review";
  if (/STALL/i.test(t)) return "stall";
  if (/DEBT/i.test(t)) return "debt";
  if (/ADMISSION/i.test(t)) return "admission";
  if (/pending/i.test(t)) return "pending";
  return "direct";
}

// Ordered delivery attempts: synthetic first, then the flat and nested prompt
// shapes.
export function wakeAttempts(api, opts = {}) {
  const { sessionID, text, kind } = opts;
  const body = String(text || "[board] You have a pending board item. Read the board.");
  const metadata = { board: true, kind: kind || wakeKind(body) };
  const meta = opts.meta && typeof opts.meta === "object" ? opts.meta : {};
  for (const key of ["root", "taskId", "seq", "messageId"]) {
    const value = opts[key] != null ? opts[key] : meta[key];
    if (value != null) metadata[key] = value;
  }
  const attempts = [];
  if (api && typeof api.synthetic === "function") {
    attempts.push(() =>
      api.synthetic({
        sessionID,
        text: body,
        delivery: "steer",
        resume: true,
        metadata,
      }),
    );
  }
  if (api && typeof api.prompt === "function") {
    attempts.push(() => api.prompt({ sessionID, text: body, delivery: "steer" }));
    attempts.push(() =>
      api.prompt({ sessionID, prompt: { text: body }, delivery: "steer" }),
    );
  }
  return attempts;
}

// Try each attempt in order; the first that resolves wins.
export async function deliverWake(api, opts, log = () => {}) {
  for (const attempt of wakeAttempts(api, opts)) {
    try {
      await attempt();
      return true;
    } catch (e) {
      log("wake failed", String((e && e.message) || e));
    }
  }
  return false;
}
