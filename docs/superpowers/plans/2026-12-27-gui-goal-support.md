# GUI goal support implementation plan (2026-12-27)

## Objective

Surface the board goal layer read-only in the V2 GUI board panel and sync the
repository docs with the landed code (`12325ec5849869e82eb230148a64d0a7a56f26dd`,
D1 merged into `/home/h/.config/opencode`). No code is written by the GUI; the
board file layout, goal caps and frozen prompt block stay owned by `plugins/board`.

## Planner synthesis (one line)

P1 (`t-my670jr3-e446`) established board goal caps 12x200 / `source_prompt` 4000 /
expansion `{architecture, non_goals, open_gaps}` 12x200, exact byte-stable
`renderGoalBlock`, `frozenGoalText` version cache and `goalStale` active-status
rule; P2 (`t-my670jr6-16ff`) established snapshot `goal` + `goal_stale` and
frozen header/marker UI; P3 (`t-my670jr8-fc4e`) established the exact doc lines
needing updates.

## Exact files and interfaces

| Layer | Files | Interface |
| --- | --- | --- |
| D1 GUI code (merged) | `plugins/gui/src/rpc.ts`, `plugins/gui/src/index.ts`, `plugins/gui/src/board-panel.ts`, `plugins/gui/test/window-v2.test.mjs` | `"gui".snapshot` output `{root, tasks, messages, goal?}`; `goal = {version, headline, constraints, updated_at, expanded}` with `additionalProperties: false`; `extractGoal` selects those five fields only; `ACTIVE_STATUSES = queued, ready, dispatching, running, review` get `goal_stale: true` when `goal_version < goal.version`; `goalSection()` renders frozen `## Goal (v<N>)` + verbatim headline + up to 12 exact constraints when `expanded === true && version > 0`, else exact `[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.`; `staleBadge()` marks `goal_stale` tasks and popup `goal` row; 5 s board poll |
| D2 docs (this lane) | `plugins/gui/README.md`, `docs/architecture.md`, `docs/board.md`, `docs/superpowers/plans/2026-12-27-gui-v2-port.md`, this plan | Document the five-field snapshot goal, `goal_stale` rule, frozen block and advisory, read-only status and exclusion of `source_prompt` / `expansion`; fix the archived goal shape at `docs/architecture.md:48` to the full `{version, headline, constraints, updated_at, source_prompt, expanded, expansion}` with caps 12x200 / 4000 / 12x200 |

Preserved boundaries: GUI makes no `board_*` tool calls and no goal writes;
`./tui` and `dist/tui.js` are untouched; `plugins/gui/src` and `scripts/` are
outside the docs lane's scope. Board-side `renderGoalBlock`, `frozenGoalText`,
`goalNudgeText` and main-only `board_goal_set` / `board_goal_amend` remain as in
`docs/board.md:103-109`.

## Acceptance checks

Run from `/home/h/.config/opencode`:

```
python3 scripts/check-doc-changes.py
rg -n 'board_goal_set|board_goal_amend' plugins/gui/src
test -s docs/superpowers/plans/2026-12-27-gui-goal-support.md
node --test plugins/gui/test/window-v2.test.mjs
```

Measured on the docs lane: `check-doc-changes.py` exit 0 (no behavior-changing
files in `HEAD~1..HEAD`); plan file exit 0 (non-empty); GUI test 3 tests,
3 pass, 0 fail. The `rg` check matches 1 line — the literal advisory string at
`plugins/gui/src/board-panel.ts:11` — with zero goal-write calls in the GUI;
this conflict with the brief's "zero matches" phrasing was escalated to main via
ASK before verdict or merge.
