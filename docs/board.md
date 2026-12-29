# Board

`plugins/board` is the coordination layer: a file-backed, multi-agent work board for OpenCode. It gives a swarm of sessions a shared message board, a task queue with worktree isolation, liveness detection, and two guard rails (review and status gates). Everything is plain JSON on disk and every operation is a normal OpenCode tool call. There is no server, no database and no daemon beyond a one-second scheduler tick inside the plugin process (`plugins/board/README.md:1-26`).

The plugin entry is `src/index.js`, re-exported by `index.js`; `package.json` declares `{"type":"module","exports":"./src/index.js","name":"board","version":"2.0.0"}`. Local plugins under `plugins/<name>/` are auto-discovered, so the board is not listed in `opencode.json`.

## Tools

Seventeen tools are registered by the `tool.transform` hook (`plugins/board/src/tools/index.js:39-75`):

| Tool | Owner | Purpose |
| --- | --- | --- |
| `board_attach` | board | Bind this session to a board root. |
| `board_post` | board | Post INFO, ASK, RESULT, HOLD or VETO; ACK is posted by the board. |
| `board_read` | board | Poll messages and a task summary with a cursor (`since`, `limit` 1-50, default 20). |
| `board_reset` | board | Root only, revision-gated clear of the message history. |
| `board_goal_set` | board | Main only: set the Goal Headline, capped constraints, verbatim `source_prompt`, `expanded` and `expansion`, incrementing `goal.version`. |
| `board_goal_amend` | board | Main only: append one capped constraint and bump `goal.version`, preserving the expansion fields. |
| `board_task_create` | tasks | Create a task; returns `{task_id, worktree_id, header, brief}`. |
| `board_task_claim` | tasks | Pre-create the worktree (idempotent). |
| `board_task_attach` | tasks | Mandatory first call of a dispatched child; binds, moves, seeds. |
| `board_task_list` | tasks | Compact task table. |
| `board_task_metrics` | tasks | Counters, tokens, cost, stall state. |
| `board_task_resume` | tasks | New attempt for a stalled, failed, waiting, blocked, review or cancelled task. |
| `board_task_cancel` | tasks | Stop the session; keep or purge the worktree. |
| `board_worktree_remove` | tasks | Explicit worktree cleanup. |
| `board_merge` | tasks | Integrate a lane's worktree. |
| `board_verdict` | tasks | `done` or `rework`, with evidence. |
| `board_digest` | digest | Ready queue, running tasks, free slots, stall flags, `goal_stale`. |

`board_attach` and `board_task_attach` are the two fallback tools: if a session is not bound, they bind it. Authorization is checked per tool: reset, resume and cancel are limited to the root session, a bound participant or the task session, while `board_merge` is main-only (`plugins/board/src/tools/worktrees.js:110-120`). `board_verdict` is narrower still; see [Verdicts and merge](#verdicts-and-merge).

## Task lifecycle and statuses

Statuses are defined in `plugins/board/src/tasks/rules.js:5-19`:

```
queued, ready, dispatching, running, idle, waiting, blocked,
review, done, failed, stalled, dropped, cancelled
```

`TERMINAL` is `done`, `failed`, `dropped`, `cancelled` (`rules.js:26`). `SLOT_STATUSES` is `dispatching` and `running`: those consume one of `max_workers` slots (`rules.js:88`).

The normal path:

1. `board_task_create` writes `ready` (or `queued` while a dependency is open). Dependencies are task ids; `doneDeps` requires every dep to be `done`, and `wouldCycle` rejects cyclic deps (`rules.js:202-228`).
2. Admission on `subagent` moves it through `dispatching` to `running` and reserves a slot.
3. The worker posts STATUS/ASK/RESULT. On RESULT the task enters `review` and `review_state` becomes `requested` or `active`.
4. `board_verdict(done)` closes it as `done`; `rework` returns it to a new attempt. `max_attempts` (default 2) bounds retries before a release marks it `failed`.
5. `board_task_resume` reopens a stalled, failed, waiting, blocked, review or cancelled task; `board_task_cancel` stops it (`plugins/board/src/tools/tasks.js:354-384`).

The same lifecycle as a state machine. `promoteReady` is what moves `queued` lanes once their dependencies are `done`; it runs on the one-second scheduler tick (`plugins/board/src/scheduler.js:69-74`) and after a `done` verdict (`plugins/board/src/tools/tasks.js:504-508`). A released slot either returns the task to `ready` for another attempt or marks it `failed` once `max_attempts` is spent (`plugins/board/src/tasks/index.js:480-494`).

```mermaid
stateDiagram-v2
    [*] --> queued: create with open deps
    [*] --> ready: create with deps done
    queued --> ready: promoteReady, all deps done
    ready --> dispatching: admission reserves a slot
    dispatching --> running: child attached
    running --> waiting: ASK or external wait
    waiting --> running: answer and resume
    running --> blocked: blocker declared
    blocked --> running: blocker cleared
    running --> review: RESULT posted
    review --> done: board_verdict done
    review --> ready: board_verdict rework
    running --> stalled: liveness or slot release
    stalled --> ready: board_task_resume
    failed --> ready: board_task_resume
    waiting --> ready: board_task_resume
    blocked --> ready: board_task_resume
    ready --> cancelled: board_task_cancel
    running --> cancelled: board_task_cancel
    done --> [*]
    failed --> [*]
    cancelled --> [*]
```

`idle` is the short pause between a worker finishing its turn and the RESULT that flips the task to `review`; it is not a terminal state. `dispatching` and `running` are the only statuses that consume a worker slot (`plugins/board/src/tasks/rules.js:88`).

Tasks may also carry a `parent_task_id`, a `role` (`"reviewer"` as metadata only; permissions come from the bound session) and a `review_mode` (`self`, `subagent`). `board_task_create` has `additionalProperties: false`; only the declared schema fields are accepted (`plugins/board/src/tools/tasks.js:108-149`, `:130-139`, `plugins/board/test/tasks.test.js:155-172`). The review seat fields, `review_state` (`none`, `requested`, `active`, `verdict_sent`, `rework`) and the attempt log are maintained by the task service (`rules.js:23-24`, `133-145`, `230-280`).

## Worktrees

Every task resolves to a worktree id, derived from its `worktree_key` (a slug) or its task id when no key is claimed (`rules.js:44-63`). Tasks sharing a key share one path; the header id is `wt-<key>`. Four workspace types exist (`rules.js:21`):

- `git`: a real `git worktree` on a per-lane branch.
- `shadow`: a bare repo under `<board_dir>/shadow/<projectID>.git`.
- `read`: read-only, for planners and reviewers.
- `direct`: no isolation.

The header carries both the current and the legacy worktree id so old `[task;wt-task]` headers still admit (`rules.js:53-63`).

### Merge and cleanup

`board_merge(task_id, target?)` is main-only and only accepts a `done` task with a live worktree (`plugins/board/src/tools/worktrees.js:110-123`). It resolves the target to `target`, else `config.canonical_dir`, else `config.checkout`, else the current directory (`worktrees.js:125-128`), and refuses a target with uncommitted changes (`worktrees.js:130-137`). A git worktree merges normally; a shadow worktree travels as a `base..HEAD` patch applied with `git apply --3way` and committed as `board: merge <task_id>` (`worktrees.js:63-93`). A conflict is reported with the conflicting paths and leaves the target untouched (`worktrees.js:139-145`). `board_worktree_remove(task_id, force?)` is the explicit cleanup, and the router removes a worktree only after integration evidence exists.

## Briefs

`board_task_create` accepts `brief` (a path) and `brief_text`. The board writes `brief_text` to `briefs/<root>/<taskId>.md` in the state directory. The admission hook copies the brief into the worktree and rewrites the dispatch prompt to `header + BOARD BLOCK + original body`. The brief carries objective, owned files, interfaces, acceptance checks, envelope format and stop rules.

## Goal layer and scheduling

Each board root stores `board.goal = {version, headline, constraints, updated_at, source_prompt, expanded, expansion}` (`plugins/board/src/tools/context.js`). `constraints` is normalized to at most 12 items of at most 200 characters each, exact duplicates removed. `source_prompt` is a verbatim prefix capped at `GOAL_MAX_SOURCE_PROMPT_CHARS = 4000` with no rewriting; `expanded` is a boolean defaulting to `false`; `expansion` is `{architecture, non_goals, open_gaps}`, each an array capped by `GOAL_MAX_EXPANSION_ITEMS = 12` and `GOAL_MAX_EXPANSION_CHARS = 200` with trim/cap/dedupe via `normalizeGoalExpansion`. Only the root (`main`) session may write the goal (`senderOf(root, sessionID) === "main"`): `board_goal_set` requires `headline`, accepts optional `constraints`, `source_prompt`, `expanded`, `expansion` and `expected_version`, and rejects `expanded: true` without a non-empty `source_prompt`. `board_goal_amend` appends one constraint and preserves `source_prompt`, `expanded` and `expansion` unchanged. Both increment `goal.version`, and an `expected_version` mismatch rejects the stale write (`plugins/board/src/tools/board.js`). No worker or specialist may change the goal; the role matrix grants `board_goal_set` and `board_goal_amend` to `conductor` only (`plugins/board/src/roles.js:13-35`).

The context hook renders a separate frozen Goal Headline block (`## Goal (v<N>)` plus exact verbatim headline and at most 12 exact constraints only, never expansion fields) cached per `(root, goal.version)` and appended to `event.system` alongside the board block; byte-stability across renders preserves the prompt cache (`plugins/board/src/hooks.js:328-347`, `873-877`, `plugins/board/src/digest.js:96-118`). The goal-nudge classifier `goalNudgeText({ goal, tool, input, status })` (`plugins/board/src/gates/goal-nudge.js`) is pure and emits `'\n\n[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.'` only when the status is `completed` (missing status treated as `completed`), the tool starts with `board_`, the action is deployable (`board_task_create` with `agent` defaulting to `"worker"`, or `board_merge`), and `!(goal && goal.expanded === true && Number(goal.version) > 0)`. Ephemeral board actions and any expanded goal return `""`. `execute.after` calls it with `rootFor(sessionID)`, `normalizeBoard(root, store.readBoard(root)).goal`, `event.tool`, `event.input` and `event.status`, then passes a non-empty line to `bufferFooter(sessionID, line)` inside the existing fail-open try/catch; the footer is advisory and never blocks or refuses a tool (`plugins/board/src/hooks.js:645-840`). New tasks and dispatch attempts stamp `goal_version`; `goalStale(task, state)` marks any `queued`, `ready`, `dispatching`, `running` or `review` task whose stamp is older than `board.goal.version` (`plugins/board/src/tasks/rules.js:211-215`, `plugins/board/src/tasks/index.js:172,242`). `board_digest` and `board_task_list` report `goal_stale`, and `board_digest` reports ready queue, running tasks, per-caller free slots and stall flags.

The GUI (`plugins/gui`) displays the goal layer read-only: its `"gui".snapshot` RPC exposes only the optional `goal` fields `{version, headline, constraints, updated_at, expanded}` (never `source_prompt` or `expansion`) plus `goal_stale` on active tasks; the board panel renders the frozen `## Goal (v<N>)` block with verbatim headline and up to 12 exact constraints when an expanded goal is attached, otherwise the exact `[board] GOAL SUGGESTED: no expanded goal attached. Call board_goal_set with source_prompt and expanded=true before deployable work.` advisory, and marks stale tasks with a `stale` badge and popup `goal` row.

`max_workers` is 8 (`plugins/board/config.json:2`, overriding `plugins/board/src/config.js:11`), per caller; independent lanes dispatch in parallel in one turn up to `max_workers`, subject only to disjoint `files_touched`, with no initial 3-worker stage and no ACK/STATUS precondition (`agents/asuka.md`, "Dispatch and admission"). `priority` is an integer `0..2` (default `1`, out-of-range falls back to `1`); `effectivePriority` subtracts one band for every 60 s a task waits, floored at `-1`, so tasks cannot starve (`plugins/board/src/tasks/rules.js:218-227`, `plugins/board/src/tasks/index.js:166-171`). `promoteReady` uses a lazy-deletion min-heap ordered by `(effectivePriority, seq, id)` that discards stale entries on pop (`plugins/board/src/tasks/index.js:39-115`).

## Gates

Two independent modules: `src/gates/review-gate.js` (stateless; derives debt from task state each call) and `src/gates/status-gate.js` (per-session state). Both fail open on internal error (`plugins/board/docs/GATES.md:1-13`).

**Review gate.** Debt exists while the caller's own task is `review` and `review_state` is `requested` or `active`. A worker holding debt is refused `edit`, `write`, `patch`, `shell`, `subagent`, `task`, `board_task_create`, `board_task_resume` and `board_task_cancel` with `[board] REVIEW REQUIRED: <ids>`; the `MUTATING` deny list excludes `board_post` and `board_verdict` (`plugins/board/src/gates/review-gate.js:23-33`, `:89-99`). A seated reviewer is refused the same list with `[board] REVIEWER SEAT: ...`; the bound-role matrix grants the seat reads plus `board_verdict` only and no `board_post` (`plugins/board/src/roles.js:36-40`). A task's own worker session is refused the seat (no self-review). Debt disappears when the verdict, cancel, resume or rework changes the task; there is no wake-text arming step.

**Status gate.** Per session it counts tool calls since the last post and nudges at `cadence_every_calls` (8). It blocks at `cadence_block_calls` (16), but only for mutating tools (`edit`, `write`, `patch`, `shell`, `subagent`, `task`) on a non-terminal task, with `[board] STATUS REQUIRED: <id>. Post STATUS via board_post, then continue.` `board_*` tools and `subagent` are not counted, and `NO_COUNT = {read, grep, glob, list, read_shell}` is not counted or blocked (`plugins/board/src/gates/status-gate.js:16-22`, `:95`). Repeat nudges are throttled to once every four additional counted calls (`:104`); terminal tasks are exempt.

Hook order on `execute.before` is review gate, pending attach/admission, then status gate.

## Liveness and digest

The liveness module flags sessions as `IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED` or `AWAIT_VERDICT` from metrics and board silence (`stall_idle_ms`, `stall_board_ms`, `unattached_ms`, `await_verdict_ms`). A flag is a nudge, not a verdict. `board_digest` is the scheduler view: ready queue, running tasks, per-caller free slots, stall flags and `goal_stale` task ids.

## Verdicts and merge

`board_verdict(task_id, verdict, evidence)` is the only status the router sets (`done` or `rework`). Evidence is the command plus its output summary, counts included. `board_merge` is the integration tool; the router never merges by hand.

Verdict authorization is computed per call (`plugins/board/src/tools/tasks.js:456-491`):

- The root session always may verdict.
- A session bound as main may verdict, unless it is this task's worker.
- A seated reviewer may verdict. Seats are `reviewer_session_id` plus `reviewer_session_ids`.
- A task's own worker never may verdict. `isWorker` is excluded from every path, including the main fallback (`tasks.js:458-465`).
- A merely bound participant cannot act as main (`tasks.js:466-470`).
- The main fallback applies only when no reviewer is seated, `review_state` is `requested`, and the caller is authorized on the root (`tasks.js:471-480`).

Even an authorized caller needs the task in `review` and a verdict that is due: a non-main caller needs `review_state` `active`, or `requested` when the mode is `self` or the main fallback applies (`tasks.js:488-492`).

```mermaid
flowchart TD
    A[board_verdict] --> B{caller is this task's worker?}
    B -- yes --> X[refuse: worker cannot verdict itself]
    B -- no --> C{root session?}
    C -- yes --> OK[authorized]
    C -- no --> D{seated reviewer?}
    D -- yes --> OK
    D -- no --> E{bound participant?}
    E -- yes --> X2[refuse: not main]
    E -- no --> F{review requested, no seat, caller authorized?}
    F -- yes --> OK
    F -- no --> X3[refuse]
    OK --> G{status review and verdict due?}
    G -- no --> X4[refuse]
    G -- yes --> H{verdict done?}
    H -- yes --> I[status done, clear review, promoteReady]
    H -- no --> J[status ready, review_state rework, round + 1]
```

Reviewer seats are assigned by main, not by the worker: main dispatches the reviewer with the task header, and the reviewer calls `board_task_attach(header, role: "reviewer")`, which seats it (`plugins/board/src/tools/tasks.js:259-287`). The seat requires the task to be in `review`, refuses the root session and any session that ever worked the task, and grants read-only permissions on the worktree plus `board_verdict` (`plugins/board/src/host/binding.js:214-282`). A RESULT from a reviewer seat never transitions the task.

## Per-root state and hook registries

One plugin instance serves any number of board roots. All durable state is keyed by root: `<root>.json` (messages), `<root>.tasks.json`, `<root>.metrics/`, `<root>.lock`, plus `bind.json`, briefs and shadow repos (`plugins/board/README.md:76-101`). Resolution order for the state directory is `config.board_dir`, then `OPENCODE_BOARD_DIR`, then `~/.local/share/opencode/board`. Hooks are registered once per plugin instance (`tool.transform`, `execute.before`, `execute.after`, `context`, `event`, scheduler), and each hook resolves the caller's root before acting; there is no global mutable board state shared across roots.

The default board root and log directory are `~/.local/share/opencode/board` (`plugins/board/README.md:86`, `:196-198`), with `BOARD_ADMISSION_LOG` and `BOARD_HOOK_TRACE_LOG` overriding the two log paths directly. The one-second scheduler tick lives in `plugins/board/src/scheduler.js`; board or plugin changes take effect after a service restart, which `plugins/reload/README.md:1-68` exposes as the `reload` tool (detached restart after ~3 s, 30 s lock against repeat calls).
