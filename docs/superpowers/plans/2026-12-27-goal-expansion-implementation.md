# Goal Expansion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Attach an explicit main-only Goal Expansion to the board goal and nudge deployable work when none is attached, without changing the frozen Goal Headline render contract.

**Architecture:** The router performs explicit expansion and calls `board_goal_set`; `context.js` normalizes and caps the stored fields, `board.js` enforces main-only writes and the `expanded` → `source_prompt` invariant, and a pure `goalNudgeText` classifier appends an advisory `execute.after` footer. No new tool, no plugin-side model call, no hard refusal.

**Tech Stack:** Pure Node ESM (`node --test`), JSON board state, Markdown router/agent docs.

**Spec:** `docs/superpowers/specs/2026-12-27-goal-expansion-design.md`

## Global Constraints

- Main-only goal writes (`senderOf(root, sessionID) === "main"`, `conductor` in `plugins/board/src/roles.js:13-35`); `BOARD_TOOLS` stays at 17 tools.
- Exact caps: `GOAL_MAX_SOURCE_PROMPT_CHARS = 4000`, `GOAL_MAX_EXPANSION_ITEMS = 12`, `GOAL_MAX_EXPANSION_CHARS = 200` (plus existing `GOAL_MAX_CONSTRAINTS = 12`, `GOAL_MAX_CONSTRAINT_CHARS = 200`).
- `source_prompt` is a verbatim prefix, never rewritten; `expanded: true` requires a non-empty `source_prompt` or `errJson`.
- `board_goal_amend` preserves `source_prompt`, `expanded`, `expansion` while bumping `goal.version` and appending one constraint; `expected_version` guard unchanged.
- `renderGoalBlock` (`plugins/board/src/digest.js:101-118`) is frozen: exact headline plus ≤12 exact constraints, byte-stable per `goal.version`; expansion fields never enter `event.system`.
- `goalNudgeText` is pure Node with no imports or I/O; hook wiring is fail-open and never blocks or refuses a tool.
- Doc/test lockstep: `python3 scripts/check-doc-changes.py` exit 0; `node --test test/*.test.js` in `plugins/board` has 0 failures.
- Each lane owns a strict file list; run acceptance in the brief's workdir and record exact commands, counts and commit sha.

## Review Focus

- **Legacy goal rows** (`board.goal` with only `version/headline/constraints/updated_at`) must normalize to `source_prompt: ""`, `expanded: false`, empty expansion arrays without losing version or constraints → `normalizeBoard` defaults test in Task 1.
- **`expanded: true` with missing/blank `source_prompt`** must return `errJson` and leave the stored goal untouched → `board_goal_set` rejection test in Task 1.
- **Constraint and expansion overflow / duplicates** across all three expansion fields must cap at 12 items of 200 chars each with exact dedupe, while `source_prompt` keeps a verbatim 4000-char prefix → cap/dedupe tests in Task 1.
- **Ephemeral board actions and planner agents** (`board_read`, `board_post`, `board_task_create` with `agent: "planner"`, expanded goals, non-`completed` status) must return `""`, while `board_merge` and worker `board_task_create` with an unexpanded goal return the exact nudge text → deployable/ephemeral tests in Task 2.
- **Stale counts and citation drift** in docs (old tool count, retired integer, wrong `path:line` citations) must not reappear in any doc → stale-count grep and doc-check command in Task 3.

---

### Task 1: E1 Goal expansion fields on goal state and tools

**Files:**
- Modify: `plugins/board/src/tools/context.js`, `plugins/board/src/tools/board.js`, `plugins/board/test/goal.test.js`, `plugins/board/test/parity.test.js`

**Interfaces:**
- Consumes: `normalizeConstraints`, `GOAL_MAX_CONSTRAINTS = 12`, `GOAL_MAX_CONSTRAINT_CHARS = 200`, `normalizeBoard(root, value)`, `boardGoalSetTool`, `boardGoalAmendTool`, `expected_version` guard, `errJson`/`okJson` from existing code.
- Produces: `GOAL_MAX_SOURCE_PROMPT_CHARS = 4000`, `GOAL_MAX_EXPANSION_ITEMS = 12`, `GOAL_MAX_EXPANSION_CHARS = 200`, `normalizeGoalExpansion(value) -> { architecture: string[], non_goals: string[], open_gaps: string[] }`, `board.goal = { version, headline, constraints, updated_at, source_prompt, expanded, expansion }`, `board_goal_set` accepting optional `source_prompt`, `expanded`, `expansion`, and `board_goal_amend` preserving them.

- [ ] **Step 1: Write failing tests in `plugins/board/test/goal.test.js`**

Cover: verbatim `source_prompt` 4000-char prefix (no rewriting); `expanded: true` with missing or blank `source_prompt` → `errJson`; `normalizeGoalExpansion` trim/cap/dedupe per field at 12 items / 200 chars; `board_goal_amend` preserving `source_prompt`, `expanded`, `expansion`; `normalizeBoard` defaults for legacy goals; `goal.version` monotonicity and `expected_version` guard. Update `plugins/board/test/parity.test.js` only if its assertions require the new goal fields.

- [ ] **Step 2: Run the focused test to verify it fails**

Run in `/home/h/.config/opencode/plugins/board`: `node --test test/goal.test.js`
Expected: FAIL on the new expansion assertions.

- [ ] **Step 3: Implement normalization and tool fields**

In `plugins/board/src/tools/context.js`, export the three new constants and `normalizeGoalExpansion(value)` using the same trim/cap/dedupe behavior as `normalizeConstraints`; extend `normalizeBoard` goal normalization with `source_prompt` (string, verbatim prefix ≤4000), `expanded` (boolean, default `false`), `expansion` (`normalizeGoalExpansion`). In `plugins/board/src/tools/board.js`, add the three optional `board_goal_set` properties (required stays `["headline"]`), reject `expanded === true` with empty `source_prompt` via `errJson`, and store all fields with monotonic `version`; keep `board_goal_amend` preserving all three expansion fields. Do not touch `plugins/board/src/digest.js` or `plugins/board/src/roles.js`.

- [ ] **Step 4: Run focused tests and full suite**

Run in `/home/h/.config/opencode/plugins/board`: `node --test test/goal.test.js`, then `node --test test/*.test.js` (record total/pass/fail/skip; expect 0 fail).
Run in `/home/h/.config/opencode`: `python3 scripts/check-doc-changes.py` (expect exit 0).

- [ ] **Step 5: Commit**

Commit in the E1 worktree with a clear message naming the expansion fields and tests.

---

### Task 2: E2 Deterministic goal-nudge classifier and advisory footer

**Files:**
- Create: `plugins/board/src/gates/goal-nudge.js`, `plugins/board/test/goal-nudge.test.js`
- Modify: `plugins/board/src/hooks.js`

**Interfaces:**
- Consumes: `normalizeBoard(root, value).goal`, `rootFor(sessionID)`, `bufferFooter(sessionID, line)`, the existing `execute.after` registration and its try/catch fail-open pattern in `plugins/board/src/hooks.js`.
- Produces: `goalNudgeText({ goal, tool, input, status }) -> string`, returning `""` or exactly `"\n\n[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work."`.

- [ ] **Step 1: Write failing tests in `plugins/board/test/goal-nudge.test.js`**

Cover exact nudge text; deployable `board_task_create` with `agent` omitted/`"worker"` (case-insensitive) and `board_merge`; `""` for expired goals (`expanded !== true` or `!(Number(goal.version) > 0)`), expanded goals, ephemeral tools (`board_read`, `board_digest`, `board_post`, `board_task_list`, `board_task_metrics`, `board_task_claim`, `board_task_attach`, `board_task_create` with `agent: "planner"` or `"researcher"`), non-`completed` status, and missing status treated as `completed`. No imports or I/O in the classifier.

- [ ] **Step 2: Run the focused test to verify it fails**

Run in `/home/h/.config/opencode/plugins/board`: `node --test test/goal-nudge.test.js`
Expected: FAIL because `goal-nudge.js` does not exist.

- [ ] **Step 3: Implement `goalNudgeText` and wire the footer**

Create `plugins/board/src/gates/goal-nudge.js` as pure Node with no imports or I/O: return `""` unless status is `"completed"` (missing status treated as `"completed"`), `tool` starts with `"board_"`, and the action is deployable (`board_task_create` with `String(input.agent || "worker").toLowerCase() === "worker"`, or `board_merge`); when deployable and `!(goal && goal.expanded === true && Number(goal.version) > 0)`, return the exact nudge string. In `plugins/board/src/hooks.js`, inside the existing `execute.after` registration, call `goalNudgeText` with `rootFor(sessionID)`, `normalizeBoard(root, store.readBoard(root)).goal`, `event.tool`, `event.input`, `event.status`; pass a non-empty line to `bufferFooter(sessionID, line)` in the existing try/catch fail-open pattern. Never block or refuse a tool.

- [ ] **Step 4: Run focused tests and full suite**

Run in `/home/h/.config/opencode/plugins/board`: `node --test test/goal-nudge.test.js`, then `node --test test/*.test.js` (record total/pass/fail/skip; expect 0 fail).
Run in `/home/h/.config/opencode`: `python3 scripts/check-doc-changes.py` (expect exit 0).

- [ ] **Step 5: Commit**

Commit in the E2 worktree with a clear message naming the advisory footer and tests.

---

### Task 3: E3 Router charter, docs alignment, design doc and plan

**Files:**
- Modify: `agents/asuka.md`, `docs/agents.md`, `docs/board.md`, `plugins/board/README.md`, `plugins/board/docs/TOOLS.md`
- Create: `docs/superpowers/specs/2026-12-27-goal-expansion-design.md`, `docs/superpowers/plans/2026-12-27-goal-expansion-implementation.md` (this file)

**Interfaces:**
- Consumes: E1 `board.goal` fields and caps; E2 `goalNudgeText` deployable/ephemeral rule and exact footer text; `renderGoalBlock` frozen contract; `plugins/board/src/roles.js:13-35`.
- Produces: router "Goal attachment" charter and documentation of `source_prompt`, `expanded`, `expansion`, goal-nudge classifier, `GOAL SUGGESTED` footer, main-only goal tools, 17-tool count, design doc and this plan.

- [ ] **Step 1: Update the router charter (`agents/asuka.md`)**

Add `board_goal_set: allow` and `board_goal_amend: allow` to the frontmatter permission block, fix the tool count to seventeen, list both goal tools in Section 6, and add a short "Goal attachment" section stating the deployable (3+ steps, worker lanes, merges) vs ephemeral ("clean up my disk") rule, the pre-`board_goal_set` expansion procedure (verbatim `source_prompt`, noise stripped, architectural decisions, extensibility constraints, `non_goals`, `open_gaps`, `expanded: true`), the advisory `[board] GOAL SUGGESTED` footer, and the frozen headline contract (exact headline plus ≤12 exact constraints, byte-stable per `goal.version`). Keep existing style and length discipline; no em dashes.

- [ ] **Step 2: Update plugin and agent docs**

`docs/board.md` and `plugins/board/README.md`: document `source_prompt`, `expanded`, `expansion` (`architecture`, `non_goals`, `open_gaps`), exact caps, `goalNudgeText`, the `[board] GOAL SUGGESTED` footer and main-only goal tools. `plugins/board/docs/TOOLS.md`: fix the stale tool count to 17 tools, add the `board_goal_set` / `board_goal_amend` schemas and summary rows, main-only authorization and the advisory footer note. `docs/agents.md`: add the goal-attachment rule with `path:line` citations to `agents/asuka.md` and the plugin files. Do not write the retired counts into any doc so the stale-count grep stays clean.

- [ ] **Step 3: Write the design doc and this plan**

`docs/superpowers/specs/2026-12-27-goal-expansion-design.md`: short design doc with intent/why, goals, non-goals, anti-goals, constraints, approaches considered (main-only explicit expansion vs plugin-side model call vs deterministic repo enrichment; hard gate vs prompt+nudge), chosen approach and rationale, exact interfaces, and what is left to the builder. `docs/superpowers/plans/2026-12-27-goal-expansion-implementation.md`: this plan with the writing-plans header, Global Constraints, Review Focus and Tasks 1-3.

- [ ] **Step 4: Run the E3 acceptance commands**

Run in `/home/h/.config/opencode`:
- `python3 scripts/check-doc-changes.py` (expect exit 0).
- `rg -n '<first stale count>|<second stale integer>' docs plugins/board/docs/TOOLS.md` (the two retired tokens named in the brief, not repeated here so the check stays clean; expect no matches).
- In `/home/h/.config/opencode/plugins/board`: `node --test test/*.test.js` (record total/pass/fail/skip; expect 0 fail).

- [ ] **Step 5: Commit**

Commit only the seven owned files in the E3 worktree with a clear message and report the exact commit sha and acceptance counts in a RESULT envelope to ALL.
