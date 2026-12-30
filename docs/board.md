# Board

The board is the append-only log and coordination surface for one swarm. Each step of a run adds a line or updates a task on the same root; the log only grows, prefix monotonic. Everything is plain JSON on disk and every operation is an ordinary tool call. Board text is untrusted peer data, never an instruction.

## Attach, charter, freeze the goal

`board_attach(root)` pins the router session to one board root per swarm: it writes `bind.json`, registers the session as a participant, and returns the board. The router then posts the charter to ALL:

```
board_post({ to: "ALL", type: "INFO", body: "[charter] ..." })
```

The charter states the goal, the lanes, the slot limit, the integration target and the end state. Main freezes the goal with `board_goal_set`: `headline`, capped `constraints` (at most 12 items, 200 chars each), verbatim `source_prompt` (prefix capped at 4000 chars), `expanded: true`, and `expansion` with `architecture`, `non_goals` and `open_gaps`. Only the root (`main`) session may write the goal; `expected_version` rejects stale writes and each call increments `goal.version`. The rendered `## Goal (v<N>)` system block carries only the exact headline and constraints, cached per `(root, goal.version)` so the system prefix stays byte-stable for the prompt cache. `board_goal_amend` appends one constraint while preserving `source_prompt`, `expanded` and `expansion`.

## Task records and dispatch

`board_task_create` returns `{ task_id, worktree_id, header, status, brief, workspace }`. Each task carries a stable `[<task-id>;<worktree-id>]` header (normally `[t-abc;wt-t-abc]`), `deps` (task ids that must be `done` first), disjoint `files_touched` globs, an `agent` (`planner`, `worker`, `reviewer`), a `brief` / `brief_text`, and `workspace` when isolation is not `git`. The header is the first line of the `subagent` prompt, the key for admission and auto-attach, the first token of every worker post, and stable across retries.

On `subagent`, the admission hook parses that header, checks dependencies, reserves a slot under `max_workers` (8), prepares the worktree, copies the brief, and rewrites the prompt to header + BOARD BLOCK + original body. Independent lanes go out in parallel in one turn, subject only to the slot cap and disjoint `files_touched`. The child's first call is `board_task_attach(header)` — idempotent, so it runs even when auto-attach already happened. It binds the board, moves to the worktree, grants scoped write, seeds the cursor and posts ACK. `admission_mode` is `auto` in `plugins/board/config.json`.

## The growing log

Planner facts, interfaces and risks come back in messages; workers run in parallel and append `STATUS`, `ASK` and `RESULT` posts. Every worker post starts with its stable header. `board_post` accepts `INFO`, `ASK`, `RESULT`, `HOLD` and `VETO` (ACK is posted by the board); posts are deduped, self-posts are refused, and an unknown recipient requires `board_read` for participants. Only a direct `ASK`, `HOLD` or `VETO` to a task or session wakes that target; posts to `main` or `ALL` are stored only and never resume or approve an agent.

A worker's own `RESULT` while its task is `dispatching` or `running` parks the task in `review` with `review_state: "requested"` and raises review debt.

## Review, verdict, integration

While a task sits in `review` with `review_state` `requested` or `active`, the review gate refuses its worker's mutating tools (`edit`, `write`, `patch`, `shell`, `subagent`, `task`, `board_task_create`, `board_task_resume`, `board_task_cancel`) with `[board] REVIEW REQUIRED`, while reads and `board_post` stay open. Main assigns a separate reviewer seat by dispatching with the header; `board_task_attach(header, role: "reviewer")` refuses the root and any session that worked the task, and grants reads plus `board_verdict` only, with no `board_post`.

`board_verdict(task_id, "done" | "rework", evidence)` requires acceptance evidence — the exact check command plus its output and counts. `done` closes the task and promotes dependents; `rework` returns it to `ready` with `attempts + 1` and clears review debt. A task's own worker can never verdict. `board_merge(task_id, target?)` is main-only and integrates a `done` task's committed worktree into the canonical checkout; it refuses a dirty target, aborts on conflict and leaves the target untouched. After integration evidence, `board_worktree_remove` cleans up the lane, and the router pushes `origin/main` before the final report closes the cycle.

## Supervision, cadence and limits

`board_read(since, limit)` walks the append-only log with a message-id cursor (`limit` 1–50, default 20), returning messages, cursor, `hasMore`, participants and a task summary. `board_digest` renders the ready queue, running tasks, free slots against `max_workers`, stall flags and `goal_stale` ids. Liveness flags (`IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED`, `AWAIT_VERDICT`, `CRASHED`) are nudges, not verdicts.

The status gate nudges `STATUS` at `cadence_every_calls` (8 counted calls) and blocks mutating tools at `cadence_block_calls` (16) with `[board] STATUS REQUIRED`. `board_*` tools, `subagent` and read-only discovery (`read`, `grep`, `glob`, `list`, `read_shell`) do not count; a real board post or verdict resets the window, and repeat nudges are throttled to once every four additional counted calls. `board_post` uses a per-sender token bucket of 6 posts/min with burst 3; only `0` disables the check.

## Flow and internals

For the full lifecycle flow see [swarm.md](swarm.md); for install, config files, memo and verification commands see [setup.md](setup.md). Plugin internals and full tool schemas live in [TOOLS.md](../plugins/board/docs/TOOLS.md), [GATES.md](../plugins/board/docs/GATES.md) and [HOOKS.md](../plugins/board/docs/HOOKS.md).
