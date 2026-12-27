import { test } from "node:test";
import assert from "node:assert/strict";

import { goalNudgeText, GOAL_NUDGE_TEXT } from "../src/gates/goal-nudge.js";

const EXPECTED =
  "\n\n[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.";

test("exact nudge text on board_merge with no goal", () => {
  assert.equal(GOAL_NUDGE_TEXT, EXPECTED);
  assert.equal(goalNudgeText({ tool: "board_merge" }), EXPECTED);
});

test("missing status is treated as completed", () => {
  assert.equal(goalNudgeText({ tool: "board_merge" }), EXPECTED);
  assert.equal(goalNudgeText({ tool: "board_merge", status: "completed" }), EXPECTED);
});

test("non-completed status returns empty", () => {
  for (const status of ["failed", "running", "blocked", ""]) {
    assert.equal(goalNudgeText({ tool: "board_merge", status }), "");
  }
});

test("board_task_create nudges for worker (explicit, default, mixed case)", () => {
  assert.equal(
    goalNudgeText({ tool: "board_task_create", input: { agent: "worker" }, status: "completed" }),
    EXPECTED,
  );
  assert.equal(goalNudgeText({ tool: "board_task_create", input: {}, status: "completed" }), EXPECTED);
  assert.equal(goalNudgeText({ tool: "board_task_create", status: "completed" }), EXPECTED);
  assert.equal(
    goalNudgeText({ tool: "board_task_create", input: { agent: "WoRkEr" }, status: "completed" }),
    EXPECTED,
  );
});

test("planner/researcher/reviewer task_create is ephemeral", () => {
  for (const agent of ["planner", "researcher", "reviewer", "main"]) {
    assert.equal(
      goalNudgeText({ tool: "board_task_create", input: { agent }, status: "completed" }),
      "",
    );
  }
});

test("ephemeral board actions and non-board tools return empty", () => {
  for (const tool of [
    "board_read",
    "board_digest",
    "board_post",
    "board_task_list",
    "board_task_metrics",
    "board_task_claim",
    "board_task_attach",
    "board_goal_set",
    "board_goal_amend",
    "shell",
  ]) {
    assert.equal(goalNudgeText({ tool, status: "completed" }), "");
  }
});

test("expanded goal suppresses the nudge", () => {
  const goal = { version: 1, expanded: true, headline: "Ship it", constraints: [] };
  assert.equal(goalNudgeText({ goal, tool: "board_merge", status: "completed" }), "");
  assert.equal(
    goalNudgeText({ goal, tool: "board_task_create", input: { agent: "worker" }, status: "completed" }),
    "",
  );
});

test("unexpanded or version-zero goal still nudges", () => {
  for (const goal of [
    { version: 0, headline: "", constraints: [] },
    { version: 1, expanded: false, headline: "x", constraints: [] },
    { version: 1, headline: "x", constraints: [] },
    { version: 0, expanded: true },
    { version: "abc", expanded: true },
    null,
  ]) {
    assert.equal(goalNudgeText({ goal, tool: "board_merge", status: "completed" }), EXPECTED);
  }
});
