# Life of a swarm

One prompt reaches the `asuka` router and leaves as a verified change on `origin/main`. The [animated run](../assets/swarm-run.gif) shows the 12 frames of that lifecycle: the actors move on the left while the append-only board grows on the right with human-readable milestones. Its render source is [assets/swarm-run.html](../assets/swarm-run.html). For install and configuration see [setup.md](setup.md); for board state and gates see [board.md](board.md).

## Prompt to frozen goal

The router calls `board_attach(root)` once at session start, picks the board root, and posts the charter to `ALL` before any task. Before deployable work it freezes an expanded goal on `main` with `board_goal_set`: verbatim `source_prompt`, `headline`, capped `constraints`, and `expansion` (`architecture`, `non_goals`, `open_gaps`) with `expanded: true`. The frozen Goal Headline and constraints stay byte-stable per `goal.version`; the router never edits code and workers never change the goal.

## Planners fan out

For work touching several files or an unclear design, the router creates 2-4 read-only planner tasks with disjoint slices, no dependencies, and briefs naming the questions and files to inspect. They fan out in parallel worktrees and return RESULT envelopes with Facts (`path:line`), Interfaces, Constraints, Risks, Unknowns and a proposed split. Those envelopes land on the append-only board; the router resolves conflicts by reading the cited files, not by voting.

## Workers in parallel

From the plan, the router creates one task per deliverable with `board_task_create`: disjoint `files_touched`, exact acceptance checks, and `deps` only where order matters. A dispatch prompt's first line is the verbatim header `[<task-id>;<worktree-id>]`, and the child's first tool call is `board_task_attach(header)` — idempotent, binding the board, moving into its worktree and granting scoped write. All independent lanes go out together in one turn, bounded only by `max_workers` (8) and disjoint `files_touched`.

Workers run in their own worktrees, post STATUS every 8 counted calls, ASK on the first blocker, and post RESULT with a 300-word envelope (Status, Mutations, Verification, Risks, Open questions). The board grows frame by frame with short human-readable milestones, never tool-call syntax.

## Review gate and verdict

Evidence before claims: read the diff and status, re-run the acceptance command and compare counts, and confirm every mutation stays inside the declared scope. A seated reviewer — never the lane's own worker — checks the envelope and reports PASS or a rework note; the review gate holds the worker's mutating tools until the verdict. Only `main` or that seated reviewer may call `board_verdict(task_id, "done" | "rework", evidence)`; `rework` returns the lane to a new attempt with the note.

## Merge, push, report

`board_merge(task_id)` is main-only and accepts only a `done` task with a live worktree; it refuses a dirty target and leaves it untouched on conflict. Main integrates the lane into `main`, pushes to `origin/main`, cleans up the worktree after integration evidence, and closes the cycle with one final report: what shipped per lane with integrated paths, command and counts as evidence, and open items. The router never merges by hand.
