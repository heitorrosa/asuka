// Tool surface entry point: registration order and the per-sender post bucket.
import {
  boardAttachTool,
  boardGoalAmendTool,
  boardGoalSetTool,
  boardPostTool,
  boardReadTool,
  boardResetTool,
} from "./board.js";
import {
  taskAttachTool,
  taskCancelTool,
  taskClaimTool,
  taskCreateTool,
  taskDispatchTool,
  taskListTool,
  taskResumeTool,
  taskVerdictTool,
} from "./tasks.js";
import { taskMetricsTool } from "./metrics.js";
import { boardMergeTool, worktreeRemoveTool } from "./worktrees.js";
import { boardDigestTool } from "./digest.js";

/**
 * Register every board tool on the supplied editor.
 * deps = { ctx, store, tasks, config, admission, liveness, metrics, digest }
 */
export function registerTools(editor, deps) {
  if (!editor || typeof editor.add !== "function")
    throw new Error("registerTools: editor.add is required");
  if (!deps || !deps.store || !deps.tasks) throw new Error("registerTools: store and tasks are required");
  const config = deps.config || {};

  // ── legacy four ───────────────────────────────────────────────────────────
  editor.add(boardAttachTool(deps));
  editor.add(boardPostTool(deps));
  editor.add(boardReadTool(deps));
  editor.add(boardResetTool(deps));

  // ── goal tools (main only) ────────────────────────────────────────────────
  editor.add(boardGoalSetTool(deps));
  editor.add(boardGoalAmendTool(deps));

  // ── task tools ────────────────────────────────────────────────────────────
  editor.add(taskCreateTool(deps, config));
  editor.add(taskClaimTool(deps));
  editor.add(taskAttachTool(deps));
  editor.add(taskDispatchTool(deps, config));
  editor.add(taskListTool(deps));
  editor.add(taskMetricsTool(deps, config));
  editor.add(taskResumeTool(deps));
  editor.add(taskCancelTool(deps));
  editor.add(worktreeRemoveTool(deps));
  editor.add(boardMergeTool(deps));
  editor.add(taskVerdictTool(deps));
  editor.add(boardDigestTool(deps, config));
}
