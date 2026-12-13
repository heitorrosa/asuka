# Swarm

A swarm is one router session (`asuka`) coordinating several specialist sessions through one board root. This page is the dispatch protocol end to end, as the router prompt (`agents/asuka.md`) and the board implement it.

## 1. Attach and charter

The router calls `board_attach(root)` once at session start. The root may be a plain name such as `swarm-build` or a session id. An unbound session is refused by the board, so attach comes before anything else.

Then it posts the charter to ALL:

```
board_post({ to: "ALL", type: "INFO", body: "[charter] ..." })
```

The charter states the goal, the lanes, the worker cap, the integration target and the end state. Board and swarm are paired: one root per swarm, and every task and verdict stays on it.

## 2. Planning swarm

For anything touching 2+ files, an unfamiliar codebase, an ambiguous request or no written spec, the router runs planners before execution (`agents/asuka.md:233-243`):

- Create 2-4 tasks with `agent: "planner"`, sliced by question (domain model, interfaces, tests and failure modes, constraints and prior art), with no dependencies between them.
- Each brief names the questions, the files or areas to inspect, the required output format, and forbids edits.
- Each planner posts RESULT with Facts (`path:line`), Interfaces, Constraints, Risks, Unknowns, Novelty and a Proposed split.
- The router synthesizes. Conflicts are settled by reading the cited file, not by voting.
- If intent is unsettled it loads the brainstorming skill; once a design is clear it loads writing-plans and writes the plan with exact files, interfaces and acceptance checks.

## 3. Task creation

`board_task_create` returns `{task_id, worktree_id, header, brief}`. Each task carries (`agents/asuka.md:245-266`):

- `title`, one line.
- `deps`, task ids, empty only when the lane is genuinely independent.
- `agent`: `planner`, `worker` or `reviewer`.
- `files_touched`: the declared scope, one glob per owned area. Two lanes never declare the same path.
- `brief` / `brief_text`, and `max_attempts` (default 2).
- `workspace` when isolation is not `git` (for example `direct` on a dirty config repo), and `shell: true` when the lane must run tests.

Policy gates: every brief carries novelty (exact target, primary source page, arXiv listing, fetch date), persistence (one of the three end states) and Lean (artifact or named partial gap).

## 4. Brief format

A brief is a Markdown file with: objective, owned files, interfaces to preserve, acceptance checks as exact commands, envelope format, and stop rules. The router writes it in the canonical checkout, and the admission hook copies it into the worktree. Templates live under the board plugin's `references/` directory.

## 5. Headers

The header is `[<task-id>;<worktree-id>]`, always `[<task-id>;wt-<task-id>]` unless the lane shares a slug key. It is:

- the first line of the dispatch prompt, verbatim,
- the key for admission, auto-attach and `board_task_attach`,
- the first token of every worker post and of the metrics record,
- stable across retries: a retry keeps the same header.

## 6. Admission

The only correct dispatch is create task, then spawn with the header:

```
subagent(
  agent: "worker",
  description: "<task title>",
  prompt: "[t-abc;wt-t-abc]\n<context, no scope creep>"
)
```

The `execute.before` hook on `subagent` parses the header, validates the caller, checks that dependencies are `done` and the task is `ready`, reserves a slot under the task lock, prepares the worktree, copies the brief, and rewrites the prompt to header + BOARD BLOCK + original body (`agents/asuka.md:282`). A refused admission returns a short reason and does not run; the fix is to create the missing task, wait for a dependency or a free slot, never to retry the same call unchanged.

With `admission_mode: auto` the hook creates the worktree. With `manual`, the router calls `board_task_claim(task_id)` first and puts the returned path in the brief. Never dispatch by another route: no `opencode run`, no manual session create, no headerless prompt.

The child's first tool call is `board_task_attach(header)`. It is idempotent, so the child calls it even when the board already auto-attached it; it binds the board, moves to the worktree, grants scoped write, seeds the cursor, and the board posts ACK.

## 7. Staging and slot limits

`max_workers` (default 5) caps concurrently running tasks per caller; `dispatching` and `running` consume a slot.

Dispatch is staged (`agents/asuka.md:288`): start with at most 3 workers. Add a 4th or 5th only when every running lane has auto-ACKed and posted STATUS, at least one lane is waiting or blocked, the new lane is independent, and its files are disjoint. Never fan out to 5 speculatively. Parallel work goes out as parallel `subagent` calls in one turn.

Every subagent call carries a task and a header, including planner, reviewer, researcher and explore. Continue a lane with `subagent(sessionID=..., prompt="[<header>]\n...")` instead of creating a new task, unless the lane is unrecoverable.

## 8. RESULT and verdict flow

The worker posts STATUS/ASK/RESULT and returns a 300-word envelope (Status, Mutations, Novelty, Lean, Edge-Cases, Deliverables). A RESULT flips the task to `review` and raises review debt.

The router verifies before it trusts (`agents/asuka.md:315-342`):

- read the diff, status and log with `read_shell`,
- re-run the acceptance command and compare counts,
- confirm every mutation is inside the declared scope and the worktree.

Then `board_verdict(task_id, "done" | "rework", evidence)`. On `rework`, `board_task_resume` starts the next attempt with the note. For `review_mode: subagent`, a reviewer task is created with `parent_task_id`, `kind: "review"` and `review_mode: "self"`, and the reviewer agent is dispatched; a reviewer reports `REVIEWER DONE <R> for <T>` and the router posts verdicts on both tasks. A worker task is not done until the reviewer envelope is verified.

Accepted lanes enter an integration queue. The router does not merge by hand: it dispatches an apply task, or uses `board_merge`. A lane is done only when its output is integrated.

## 9. Supervision

- Poll `board_read` with a cursor; a post never wakes the router. `board_digest` shows the ready queue, running tasks and free slots.
- Liveness flags (`IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED`, `AWAIT_VERDICT`) are nudges, not verdicts.
- A stale lane is steered once, then killed, then re-dispatched as a new task with a note pointing at the failed id. `board_task_resume` reopens a stalled, failed, waiting or blocked task.
- An ASK is answered, or decided with the human, then resumed or cancelled. The router never debugs the blocker itself and never takes over the file.
- Never leave two live sessions writing as the same task. A promoted fork keeps the old id as an alias only.
- Persistence: a lane does not stop at "no witness found". It ends in a finalized proof, an exact determination, or a precise frontier with measured numbers and the exact reason it cannot continue.

## 10. Report

One report per swarm, at the end (`agents/asuka.md:509-519`): what shipped per lane with the integrated path, evidence (command and counts), open items, the plan path, and what was persisted to memo or as skills. No step replay, no apology, no permission request.
