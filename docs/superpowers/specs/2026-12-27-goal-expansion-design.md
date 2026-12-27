# Goal Expansion design (2026-12-27)

## Intent and why

The board already has a versioned Goal Headline (`board_goal_set`, `board_goal_amend`, `goal_version` stamps, `goal_stale` flags, frozen `event.system` block). It has no record of what the user actually asked for, why the router chose the architecture it did, what is explicitly out of scope, or what remains unresolved. Workers receive the frozen headline and their brief, so variance across lanes is bounded only by prose in individual briefs.

Goal Expansion attaches a structured, versioned expansion to `board.goal` without changing the frozen headline render contract. It also gives deployable work a non-blocking nudge when no expanded goal is attached, so a swarm cannot silently drift into multi-worker work with an empty or unexpanded goal.

## Goals

- Store the raw user prompt verbatim in `board.goal.source_prompt` (prefix capped at 4000 chars) as the provenance anchor for every decision in the swarm.
- Store `board.goal.expanded` (boolean, default `false`) and `board.goal.expansion = {architecture, non_goals, open_gaps}` with trim/cap/dedupe (12 items, 200 chars per field).
- Let main expand once via `board_goal_set` with `expanded: true`, and preserve all expansion fields across `board_goal_amend`.
- Emit an advisory `[board] GOAL SUGGESTED` footer for deployable board actions when no expanded goal is attached, never refusing a tool.
- Keep the frozen Goal Headline byte-stable per `goal.version` so prompt caching survives goal writes and footers.
- Document the router's decision rule: deployable swarm work (3+ steps, worker lanes, merges) uses the board with an expanded goal; ephemeral one-shot prompts such as "clean up my disk" stay off the board.

## Non-goals

- No new board tool; the surface stays at 17 tools with `BOARD_TOOLS` unchanged.
- No change to `renderGoalBlock` output: exact headline plus at most 12 exact constraints only, no expansion text in `event.system`.
- No rewrite, summarization, translation or sanitization of `source_prompt` beyond the 4000-char verbatim prefix.
- No hard admission refusal on unexpanded deployable work; E1/E2/E3 are additive and backwards compatible with legacy goals.
- No planner/worker authority to write the goal; writes stay main-only.
- No expansion of the liveness, review or status gate state machines.

## Anti-goals

- Making the plugin call a model to synthesize the goal. That hides the decision from the router, adds latency and cost on every goal write, and makes the expansion non-reproducible.
- Deriving meaning from repo files alone. A deterministic repo enrichment can list files but cannot know the user's intent, architectural tradeoffs or open questions.
- Turning the nudge into a gate. A hard refusal on `board_task_create`/`board_merge` would break existing swarms, legacy boards and recovery paths while offering no way to retry a refused deployable call cleanly.
- Rendering `source_prompt` or `expansion` into the cached headline block. That would inject unbounded user text into every subagent's system prefix and invalidate the cache on unrelated renders.

## Constraints

- Main-only goal writes: `senderOf(root, sessionID) === "main"`, `conductor` role in `plugins/board/src/roles.js:13-35`; `expected_version` guards concurrent writes.
- Exact caps: `GOAL_MAX_SOURCE_PROMPT_CHARS = 4000`, `GOAL_MAX_EXPANSION_ITEMS = 12`, `GOAL_MAX_EXPANSION_CHARS = 200`, `GOAL_MAX_CONSTRAINTS = 12`, `GOAL_MAX_CONSTRAINT_CHARS = 200`.
- `expanded: true` requires a non-empty `source_prompt`, enforced in `board_goal_set` with `errJson`.
- `board_goal_amend` bumps `goal.version` and appends one constraint, leaving `source_prompt`, `expanded`, `expansion` untouched.
- `renderGoalBlock` in `plugins/board/src/digest.js:101-118` is frozen; `frozenGoalText` caches per `(root, goal.version)` in `plugins/board/src/hooks.js:328-347`.
- `goalNudgeText` is pure Node with no imports or I/O; hook wiring follows the existing try/catch fail-open `bufferFooter` pattern in `execute.after`.
- Doc/test lockstep: `python3 scripts/check-doc-changes.py` exit 0; `node --test test/*.test.js` in `plugins/board` must have 0 failures.

## Approaches considered

1. **Main-only explicit expansion (chosen).** The router calls `board_goal_set` with `source_prompt`, `headline`, `constraints`, `expansion` and `expanded: true`. The plugin only normalizes and stores capped strings.
2. **Plugin-side model call.** The plugin expands on every goal write via a model. Rejected: hidden cost, async failure modes in a synchronous tool, nondeterminism, and an extra trust boundary inside a pure JSON store.
3. **Deterministic repo enrichment.** Auto-populate architecture/non_goals/open_gaps from repo structure. Rejected: cannot represent user intent or explicit non-goals; produces plausible noise.
4. **Hard gate on deployable work.** Refuse `board_task_create` (worker) and `board_merge` without an expanded goal. Rejected: breaks legacy boards and recovery, and couples the nudge classifier to admission.
5. **Prompt + advisory nudge (chosen).** `agents/asuka.md` states the expansion procedure; `goalNudgeText` emits a footer on deployable results. Compliant routers comply; unusual or recovery flows still work.

## Chosen approach and rationale

Approach 1 plus approach 5. The router already owns intent, planner synthesis and briefs, so it is the only actor that can produce a faithful expansion. The plugin enforces caps and the `expanded` -> `source_prompt` invariant, keeping it deterministic and testable. The nudge gives a visible signal on deployable actions without a new failure mode, and the frozen headline stays byte-stable because expansion never enters `renderGoalBlock`. `board_goal_amend` preserving expansion means iterative constraint edits do not erase provenance.

## Exact interfaces

- `plugins/board/src/tools/context.js`: export `GOAL_MAX_SOURCE_PROMPT_CHARS = 4000`, `GOAL_MAX_EXPANSION_ITEMS = 12`, `GOAL_MAX_EXPANSION_CHARS = 200`, `normalizeGoalExpansion(value) -> { architecture: string[], non_goals: string[], open_gaps: string[] }` (trim/cap/dedupe like `normalizeConstraints`). `normalizeBoard(root, value)` normalizes `b.goal` to `{ version, headline, constraints, updated_at, source_prompt, expanded, expansion }` with defaults for legacy goals.
- `plugins/board/src/tools/board.js`: `board_goal_set` input gains optional `source_prompt` (string), `expanded` (boolean), `expansion` (`{architecture, non_goals, open_gaps}` string arrays); `required` stays `["headline"]`; `expanded === true` with empty `source_prompt` returns `errJson`. `board_goal_amend` preserves the three expansion fields while bumping `version` and appending one constraint. Both keep the `expected_version` guard and main-only check.
- `plugins/board/src/gates/goal-nudge.js`: export `goalNudgeText({ goal, tool, input, status })`, pure Node, no imports or I/O. Returns `""` unless status is `"completed"` (missing status treated as `"completed"` for unit tests), `tool` starts with `"board_"`, and the action is deployable: `tool === "board_task_create"` with `String(input.agent || "worker").toLowerCase() === "worker"`, or `tool === "board_merge"`. When deployable and `!(goal && goal.expanded === true && Number(goal.version) > 0)`, return exactly `"\n\n[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work."`. Ephemeral board actions and expanded goals return `""`.
- `plugins/board/src/hooks.js`: inside the existing `execute.after` registration, call `goalNudgeText` with `rootFor(sessionID)`, `normalizeBoard(root, store.readBoard(root)).goal`, `event.tool`, `event.input`, `event.status`; if non-empty call `bufferFooter(sessionID, line)` inside the existing try/catch fail-open pattern. Never block or refuse a tool.
- `agents/asuka.md`: allow `board_goal_set` and `board_goal_amend`, add the "Goal attachment" section with the deployable/ephemeral rule, expansion procedure, advisory footer and frozen headline contract.
- Docs: `docs/board.md`, `docs/agents.md`, `plugins/board/README.md`, `plugins/board/docs/TOOLS.md` (17 tools, goal tool schemas and main-only note).

## What is left to the builder

Implement E1 (context normalization + goal tools + `test/goal.test.js` / `parity.test.js`), E2 (`goal-nudge.js`, `test/goal-nudge.test.js`, `hooks.js` wiring), and E3 (owned docs plus this design doc and the implementation plan). Run the exact acceptance commands in `docs/superpowers/plans/2026-12-27-goal-expansion-implementation.md` and record counts before verdict and merge. No further design decisions are required.
