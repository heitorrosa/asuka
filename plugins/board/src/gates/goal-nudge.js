// Deterministic, non-blocking goal nudge. Pure Node: no imports, no I/O.
// Only deployable board actions suggest expanding a goal; nothing is refused.

export const GOAL_NUDGE_TEXT =
  "\n\n[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.";

export function goalNudgeText({ goal, tool, input, status } = {}) {
  if (status != null && status !== "completed") return "";
  if (typeof tool !== "string" || !tool.startsWith("board_")) return "";

  const agent = String((input && input.agent) || "worker").toLowerCase();
  const deployable = tool === "board_merge" || (tool === "board_task_create" && agent === "worker");
  if (!deployable) return "";
  if (goal && goal.expanded === true && Number(goal.version) > 0) return "";
  return GOAL_NUDGE_TEXT;
}
