// board_task_metrics tool.
import path from "node:path";
import { ctxBoard } from "./context.js";
import {
  errJson,
  fallbackBoardMetrics,
  metricsApi,
  okJson,
  renderTable,
} from "./render.js";

function numberOr(value, fallback = 0) {
  const n = Number(value);
  return Number.isFinite(n) ? n : fallback;
}

// Live per-session usage is persisted by liveness under <root>.metrics/<taskId>.json.
function mergeLiveMetrics(deps, root, id, m) {
  if (!deps.store || typeof deps.store.metricsDir !== "function" || typeof deps.store.readJson !== "function") {
    return m || {};
  }
  const dir = deps.store.metricsDir(root);
  if (!dir) return m || {};
  const live = deps.store.readJson(path.join(dir, `${id}.json`), null);
  if (!live || typeof live !== "object") return m || {};
  const out = { ...(m || {}) };
  const lt = live.tokens && typeof live.tokens === "object" ? live.tokens : null;
  if (lt) {
    const cache = lt.cache && typeof lt.cache === "object" ? lt.cache : {};
    out.tokens = {
      ...(out.tokens && typeof out.tokens === "object" ? out.tokens : {}),
      input: numberOr(lt.input),
      output: numberOr(lt.output),
      cache_read: numberOr(cache.read),
      cache_write: numberOr(cache.write),
    };
    if (lt.reasoning != null) out.tokens.reasoning = numberOr(lt.reasoning);
  }
  if (live.cost != null) out.cost = numberOr(live.cost);
  if (live.steps != null) out.steps = numberOr(live.steps);
  if (live.tool_calls != null) out.tool_calls = numberOr(live.tool_calls);
  if (live.stall_age_ms != null) out.stall_age_ms = numberOr(live.stall_age_ms);
  if (live.stall_kind != null) out.stall_kind = live.stall_kind;
  return out;
}

export function taskMetricsTool(deps, config) {
  return {
    name: "board_task_metrics",
    description: "Counters, tokens, cost and stall state for one task or the whole board.",
    input: {
      type: "object",
      properties: {
        task_id: { type: "string", description: "Optional single task id" },
        format: { type: "string", enum: ["table", "json"], description: "Output format (default json)" },
      },
      additionalProperties: false,
    },
    async execute(args, context) {
      const { root } = await ctxBoard(deps, context);
      if (args && args.task_id) {
        const id = String(args.task_id);
        const task = deps.tasks.get(root, id);
        if (!task) return { content: errJson("Unknown task '" + id + "'.") };
        const m = typeof deps.tasks.metrics === "function" ? deps.tasks.metrics(root, id) : metricsApi(deps).taskMetrics(task);
        const merged = mergeLiveMetrics(deps, root, id, m);
        if ((args.format || "json") === "table") return { content: renderTable([merged]) };
        return { content: okJson({ task_id: id, metrics: merged }) };
      }
      const list = deps.tasks.list(root, {});
      const board = metricsApi(deps).boardMetrics ? metricsApi(deps).boardMetrics(list) : fallbackBoardMetrics(list, config);
      const perTask = list.map((t) => ({
        id: t.id,
        status: t.status,
        agent: t.agent,
        attempts: t.attempts || 0,
        ...(typeof deps.tasks.metrics === "function"
          ? { metrics: mergeLiveMetrics(deps, root, t.id, deps.tasks.metrics(root, t.id)) }
          : {}),
      }));
      if ((args && args.format) === "table")
        return { content: renderTable(perTask, ["id", "status", "agent", "attempts"]) };
      return { content: okJson({ root, board, tasks: perTask }) };
    },
  };
}
