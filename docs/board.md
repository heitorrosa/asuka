# Board

`plugins/board` is the coordination layer: a file-backed, multi-agent work board for OpenCode. It gives a swarm of sessions a shared message board, a task queue with worktree isolation, liveness detection, and two guard rails (review and status gates). Everything is plain JSON on disk and every operation is a normal OpenCode tool call. There is no server, no database and no daemon beyond a one-second scheduler tick inside the plugin process (`plugins/board/README.md:1-26`).

The plugin entry is `src/index.js`, re-exported by `index.js`; `package.json` declares `{"type":"module","exports":"./src/index.js","name":"board","version":"2.0.0"}`. Local plugins under `plugins/<name>/` are auto-discovered, so the board is not listed in `opencode.json`.

## Tools

Fifteen tools are registered by the `tool.transform` hook:

| Tool | Owner | Purpose |
| --- | --- | --- |
| `board_attach` | board | Bind this session to a board root. |
| `board_post` | board | Post INFO, ASK, RESULT, HOLD or VETO; ACK is posted by the board. |
| `board_read` | board | Poll messages and a task summary with a cursor (`since`, `limit` 1-50, default 20). |
| `board_reset` | board | Root only, revision-gated clear of the message history. |
| `board_task_create` | tasks | Create a task; returns `{task_id, worktree_id, header, brief}`. |
| `board_task_claim` | tasks | Pre-create the worktree (idempotent). |
| `board_task_attach` | tasks | Mandatory first call of a dispatched child; binds, moves, seeds. |
| `board_task_list` | tasks | Compact task table. |
| `board_task_metrics` | tasks | Counters, tokens, cost, stall state. |
| `board_task_resume` | tasks | New attempt for a stalled, failed, waiting or blocked task. |
| `board_task_cancel` | tasks | Stop the session; keep or purge the worktree. |
| `board_worktree_remove` | tasks | Explicit worktree cleanup. |
| `board_merge` | tasks | Integrate a lane's worktree. |
| `board_verdict` | tasks | `done` or `rework`, with evidence. |
| `board_digest` | digest | Ready queue, running tasks, free slots, stall flags. |

`board_attach` and `board_task_attach` are the two fallback tools: if a session is not bound, they bind it. Authorization is checked per tool: reset, resume, cancel and merge are limited to the root session, a bound participant or the task session; `board_verdict` is narrower (`plugins/board/docs/TOOLS.md`).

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
5. `board_task_resume` reopens a stalled, failed, waiting or blocked task; `board_task_cancel` stops it.

Tasks may also carry a `parent_task_id`, a `kind` (`review`) and a `review_mode` (`none`, `self`, `subagent`). The review seat fields, `review_state` (`none`, `requested`, `active`, `verdict_sent`, `rework`) and the attempt log are maintained by the task service (`rules.js:23-24`, `133-145`, `230-280`).

## Worktrees

Every task resolves to a worktree id, derived from its `worktree_key` (a slug) or its task id when no key is claimed (`rules.js:44-63`). Tasks sharing a key share one path; the header id is `wt-<key>`. Four workspace types exist (`rules.js:21`):

- `git`: a real `git worktree` on a per-lane branch.
- `shadow`: a bare repo under `<board_dir>/shadow/<projectID>.git`.
- `read`: read-only, for planners and reviewers.
- `direct`: no isolation.

The header carries both the current and the legacy worktree id so old `[task;wt-task]` headers still admit (`rules.js:53-63`). `board_merge` integrates a lane; `board_worktree_remove` cleans up, and the router only removes a worktree after integration evidence exists.

## Briefs

`board_task_create` accepts `brief` (a path) and `brief_text`. The board writes `brief_text` to `briefs/<root>/<taskId>.md` in the state directory. The admission hook copies the brief into the worktree and rewrites the dispatch prompt to `header + BOARD BLOCK + original body`. The brief carries objective, owned files, interfaces, acceptance checks, envelope format and stop rules.

## Gates

Two independent modules: `src/gates/review-gate.js` (stateless; derives debt from task state each call) and `src/gates/status-gate.js` (per-session state). Both fail open on internal error (`plugins/board/docs/GATES.md:1-13`).

**Review gate.** Debt exists while a task is `review` and `review_state` is `requested` or `active`. A worker holding debt is refused `edit`, `write`, `patch`, `shell`, `subagent`, `task`, `board_task_create`, `board_task_resume` and `board_task_cancel` with `[board] REVIEW REQUIRED: <ids>`. A seated reviewer is refused the same list with `[board] REVIEWER SEAT: ...`; the bound-role matrix grants the seat reads plus `board_verdict` only. A task's own worker session is refused the seat (no self-review). Debt disappears when the verdict, cancel, resume or rework changes the task; there is no wake-text arming step.

**Status gate.** Per session it counts tool calls since the last post and nudges at `cadence_every_calls` (8) or `cadence_every_ms` (180000). It blocks at `cadence_block_calls` (16) or `cadence_block_ms` (360000), but only for mutating tools (`edit`, `write`, `patch`, `shell`, `subagent`, `task`) on a non-terminal task, with `[board] STATUS REQUIRED: <id>. Post STATUS via board_post, then continue.` Reads and `board_*` tools are not counted or blocked. Repeat nudges are throttled by `cadence_repeat_ms` plus four calls; terminal tasks are exempt.

Hook order on `execute.before` is review gate, pending attach/admission, then status gate.

## Liveness and digest

The liveness module flags sessions as `IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED` or `AWAIT_VERDICT` from metrics and board silence (`stall_idle_ms`, `stall_board_ms`, `unattached_ms`, `await_verdict_ms`). A flag is a nudge, not a verdict. `board_digest` is the scheduler view: ready queue, running tasks, free slots and stall flags.

## Verdicts and merge

`board_verdict(task_id, verdict, evidence)` is the only status the router sets (`done` or `rework`). Evidence is the command plus its output summary, counts included. A `PROOF.md` submission without a Lean artifact or a named partial gap gets `rework`. `board_merge` is the integration tool; the router never merges by hand.

## Per-root state and hook registries

One plugin instance serves any number of board roots. All durable state is keyed by root: `<root>.json` (messages), `<root>.tasks.json`, `<root>.metrics/`, `<root>.lock`, plus `bind.json`, briefs and shadow repos (`plugins/board/README.md:76-101`). Resolution order for the state directory is `config.board_dir`, then `OPENCODE_BOARD_DIR`, then `~/.local/share/opencode/board`. Hooks are registered once per plugin instance (`tool.transform`, `execute.before`, `execute.after`, `context`, `event`, scheduler), and each hook resolves the caller's root before acting; there is no global mutable board state shared across roots.
