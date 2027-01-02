# Life of a swarm: actor and board architecture

## Overview

One prompt reaches the `asuka` router and leaves as a verified change on `origin/main` through goal freeze, planning fan-out, isolated worker lanes, a review verdict, and main-only integration (`agents/asuka.md:184-195`, `plugins/board/src/tools/worktrees.js:96-149`). Coordination is mediated by a board plugin: an append-only message log with per-session read cursors (`plugins/board/src/store.js:117`, `plugins/board/src/store.js:123`) plus a task store written under a lease (`plugins/board/src/store.js:185`, `plugins/board/src/store.js:393`), not by direct agent-to-agent messaging. The router's role is to plan, task, dispatch, supervise, verdict, integrate and report once at the end; it does not edit code, merge or resolve a worker blocker itself (`agents/asuka.md:174-182`). Workers implement one task inside an assigned worktree and report in 300-word envelopes (`agents/worker.md:17-19`, `agents/worker.md:29-36`, `agents/worker.md:57`).

The [animated run](../assets/swarm-run.gif) shows the 12 frames of that lifecycle: actors on the left, append-only board milestones on the right. Its [render source](../assets/swarm-run.html) encodes the 12 captions (`assets/swarm-run.html:211-239`) and the 10 board tape lines (`assets/swarm-run.html:159-207`). For install, configuration and verified test counts see [setup.md](setup.md); for the 17-tool surface, store layout, gates and legal task transitions see [board.md](board.md).

## The 12-frame lifecycle

The frame sequence is the router's 10-step order of operations (`agents/asuka.md:184-195`) expanded into two extra result and verdict frames. Frame 1 receives the prompt (`agents/asuka.md:186`); frame 2 attaches the root and posts the charter to `ALL` (`agents/asuka.md:187`, `plugins/board/src/tools/board.js:75`, `plugins/board/src/tools/board.js:122`); frame 3 freezes the expanded goal (`agents/asuka.md:205`, `plugins/board/src/digest.js:95-114`). Frames 4-5 charter 2-4 read-only planners, collect their evidence envelopes and synthesize a split by re-reading cited files (`agents/asuka.md:188-189`). Frames 6-8 create and dispatch execution tasks, supervise STATUS and ASK traffic, and collect RESULT envelopes with passing checks (`agents/asuka.md:191-193`, `agents/worker.md:53-57`). Frames 9-10 open the review gate and post a done verdict with evidence (`agents/asuka.md:194`, `agents/asuka.md:329-336`, `plugins/board/src/tools/tasks.js:440-532`). Frame 11 merges the accepted worktree into `main` (`plugins/board/src/tools/worktrees.js:96-149`); frame 12 pushes to `origin/main` and closes with one final report (`agents/asuka.md:195`, `agents/asuka.md:532-542`, `agents/asuka.md:391`).

```mermaid
flowchart LR
  subgraph Actors["Actors across the 12 frames"]
    U["You<br/>one prompt"]
    R["asuka router<br/>attach, charter, goal"]
    P["Planner sessions<br/>read-only slices"]
    W["Worker sessions<br/>isolated worktrees"]
    V["Reviewer<br/>review seat"]
    M["main<br/>verdict and merge"]
    O["origin/main<br/>push and report"]
  end
  U -->|"frame 01"| R
  R -->|"frame 04"| P
  P -->|"frame 05"| R
  R -->|"frame 06"| W
  W -->|"frame 08"| R
  R -->|"frame 09"| V
  V -->|"frame 10"| M
  M -->|"frame 11"| O
  subgraph Board["Append-only board column"]
    BOARD[("Append-only<br/>board log")]
    B1["01 · Attach<br/>charter to ALL"]
    B2["02 · Expanded<br/>goal frozen"]
    B3["03 · Planners<br/>chartered"]
    B4["04 · Facts,<br/>interfaces, risks"]
    B5["05 · Workers<br/>in worktrees"]
    B6["06 · STATUS<br/>and ASK answered"]
    B7["07 · RESULTS<br/>checks pass"]
    B8["08 · Review PASS<br/>verdict done"]
    B9["09 · Merged<br/>into main"]
    B10["10 · Pushed<br/>final report"]
  end
  R -->|"frame 02"| B1
  R -->|"frame 03"| B2
  R -->|"frame 04"| B3
  P -->|"frame 05"| B4
  R -->|"frame 06"| B5
  W -->|"frame 07"| B6
  W -->|"frame 08"| B7
  V -->|"frame 10"| B8
  M -->|"frame 11"| B9
  M -->|"frame 12"| B10
  B1 --> B2 --> B3 --> B4 --> B5 --> B6 --> B7 --> B8 --> B9 --> B10 --> BOARD
```

## Prompt to frozen goal

The router calls `board_attach(root)` once at session start, repeats that root in every child prompt, and treats a manual fallback attach as valid only before any dispatch (`agents/asuka.md:199`, `agents/asuka.md:219`). The charter goes to `ALL` before the first task (`agents/asuka.md:181`, `agents/asuka.md:187`); `board_post` accepts `INFO`, `ASK`, `RESULT`, `HOLD` and `VETO`, while `ACK` is posted automatically by the board (`agents/asuka.md:202`, `plugins/board/src/tools/tasks.js:317`).

Before deployable work, `main` freezes the goal with `board_goal_set`: a verbatim `source_prompt`, a `headline`, capped `constraints`, and `expansion` keys `architecture`, `non_goals` and `open_gaps`, with `expanded: true` requiring a non-empty `source_prompt` (`agents/asuka.md:205`). The caps are 12 constraints of 200 characters, `source_prompt` of 4000 characters, and 12 expansion items of 200 characters each (`plugins/board/src/tools/context.js:46-50`, `plugins/board/src/tools/context.js:64-79`). `renderGoalBlock` emits exactly `## Goal (v<N>)`, the headline and up to 12 constraints byte-stable for a given `goal.version` (`plugins/board/src/digest.js:95-114`), cached per `(root, goal.version)` so repeated renders push an identical system prefix (`plugins/board/src/hooks.js:327-347`). `board_goal_amend` appends one capped constraint and increments `goal.version` without rewriting `source_prompt` or `expansion` (`agents/asuka.md:206`, `plugins/board/src/tools/board.js:499`).

## Planner fan-out and dispatch

For multi-file or unsettled designs the router creates 2-4 read-only planner tasks with agent `"planner"`, disjoint slices and no dependencies, each brief naming its questions and files (`agents/asuka.md:188`, `agents/asuka.md:192`). Planners return `RESULT` envelopes with Facts carrying `path:line` anchors, Interfaces, Constraints, Risks, Unknowns and a proposed split; the router resolves conflicts by reading the cited files rather than voting (`agents/asuka.md:188-189`). Execution tasks come from the written plan: one testable deliverable per `board_task_create`, disjoint `files_touched`, and `deps` only where order matters (`agents/asuka.md:190-191`).

Dispatch passes through `execute.before` (`plugins/board/src/hooks.js:509`) into admission `beforeTool` (`plugins/board/src/admission/index.js:201-230`), which requires a parseable `[task-id;worktree-id]` header and a resolved root, seats reviewer dispatches without admitting them as workers (`plugins/board/src/admission/index.js:219-236`), and refuses a second dispatch for an already active task (`plugins/board/src/admission/index.js:238-248`). Admission calls `tasks.admit`, retrying once after 50 ms on `ELOCKED` (`plugins/board/src/admission/index.js:256-280`). In `auto` mode it claims the worktree; in `manual` mode it trusts the worktree already claimed by `board_task_claim`, releasing the slot if claim fails (`plugins/board/src/admission/index.js:297-325`, `plugins/board/config.json:7`). It then rewrites the child prompt with the immutable header plus a `boardBlock` carrying root, task, worktree dir, brief path and protocol (`plugins/board/src/admission/index.js:360-398`, `plugins/board/src/admission/brief.js:6-18`).

`max_workers` defaults to 8 (`plugins/board/config.json:2`), but this is not global concurrency: `admit` checks `runningCountTree(state, caller) >= this.maxWorkers` (`plugins/board/src/tasks/index.js:467`), and `runningCountTree` walks the caller's `dispatched_by` subtree (`plugins/board/src/tasks/index.js:510-520`); `board_digest` reports free slots against the same subtree count (`plugins/board/src/tools/digest.js:24-30`).

## Parallel work and board protocol

The dispatched child's first tool call is `board_task_attach(header)` before any other tool; it is idempotent, binds the board, moves the session into the worktree, grants worktree-scoped writes, seeds the cursor and posts `ACK` once (`agents/worker.md:23-27`, `plugins/board/src/tools/tasks.js:238-322`). The call is a fallback for a missing auto-attach: `boardBlock` states that the board attaches automatically and to call `board_task_attach` only on `NOT ATTACHED` (`plugins/board/src/admission/brief.js:6-18`, `plugins/board/src/tools/tasks.js:242-246`). With `role: "reviewer"` the same tool takes the review seat on a task in `review` and never touches `session_id`, attach or worktree (`plugins/board/src/tools/tasks.js:267-296`).

Workers stay inside declared file scopes, post `STATUS` every 8 counted tool calls with the gate blocking mutating tools at 16 calls, `ASK` on the first blocker, and a single 300-word `RESULT` to `ALL` with Status, Mutations, Verification and Edge-Cases (`agents/worker.md:29-36`, `agents/worker.md:53-57`, `plugins/board/src/admission/brief.js:15-16`). The status gate counts non-read tools while `board_post` and `board_verdict` reset the cadence window (`plugins/board/src/gates/status-gate.js:16`, `plugins/board/src/gates/status-gate.js:22`, `plugins/board/src/gates/status-gate.js:78`, `plugins/board/src/gates/status-gate.js:95`). Board messages are append-only with monotonic `seq` and per-session `read_cursors`; `board_reset(revision)` is root-only and clears history irreversibly (`agents/asuka.md:202-204`, `plugins/board/src/store.js:117`, `plugins/board/src/store.js:123`, `plugins/board/src/load-state.js:23`, `plugins/board/src/load-state.js:48`).

On dispatch completion `afterTool` releases the slot on failure, binds the child session before the task reaches `review`, and transitions a completed foreground subagent into `review` with a wake (`plugins/board/src/admission/index.js:400-473`). When the worker posts `RESULT`, `resultReviewPlan` refuses non-worker posts and posts non-dispatching tasks, increments `review_round`, sets `review_state` to `requested`, and stamps `review_deadline_at` (`plugins/board/src/tools/board.js:45-65`).

## Review, verdict and integration

Review pickup requires parent `status=review` and reads `review_mode`: `mode=self` inspects and verdicts in the router, while `mode=subagent` creates one reviewer task with `parent_task_id` and dispatches agent `"reviewer"` (`agents/asuka.md:329-336`). The reviewer posts a verdict on both the review task R and the work task T; no reviewer of a reviewer is created, and a worker task is not done until both verdicts are verified (`agents/asuka.md:333-335`). `role` on a task is metadata only and never escalates a session; authority comes from `identityRole` over the bound identity (`plugins/board/src/roles.js:100-108`, `plugins/board/src/tasks/rules.js:39-40`, `agents/asuka.md:332`).

```mermaid
sequenceDiagram
  participant You
  participant Router as asuka router
  participant Board as append-only board
  participant Planner
  participant Worker
  participant Reviewer
  participant Main as main
  participant Origin as origin/main
  You->>Router: "One prompt<br/>"
  Router->>Board: "Attach root and charter to ALL"
  Router->>Board: "Freeze expanded goal"
  Router->>Planner: "Read-only brief with slice"
  Planner->>Board: "RESULT with facts and split"
  Router->>Worker: "Task header and rewritten brief"
  Worker->>Board: "STATUS every 8 calls<br/>ASK on first blocker"
  Router->>Worker: "Answer ASK"
  Worker->>Board: "RESULT with checks and counts"
  Board-->>Router: "Review debt in context"
  Router->>Reviewer: "Dispatch review seat"
  Reviewer->>Board: "Review envelope and verdict"
  Router->>Board: "board_verdict done with evidence"
  Router->>Main: "Integrate accepted worktree"
  Main->>Origin: "Push validated commit"
  Main->>You: "Final report"
```

The review gate's `MUTATING` set blocks only the caller's own task while `review_state` is `requested` or `active` and excludes `board_post` and `board_verdict`; a reviewer seat is read-and-verdict scoped (`plugins/board/src/gates/review-gate.js:23-33`, `plugins/board/src/gates/review-gate.js:79`, `plugins/board/src/gates/review-gate.js:93`, `plugins/board/src/roles.js:36-40`, `agents/asuka.md:336`). `board_verdict` accepts only root `main`, the task's seated reviewer, or a main fallback when no reviewer is seated and `review_state` is `requested`; a task's own worker cannot verdict itself, and `evidence` is required (`plugins/board/src/tools/tasks.js:440-532`). A `done` verdict transitions the task to `done`, clears review fields, and promotes ready dependents; `rework` transitions it back to `ready` with `last_verdict="rework"`, `review_state="rework"` and a cleared `session_id` (`plugins/board/src/tools/tasks.js:504-528`).

`board_merge` is main-only: it requires authorization, `status=done`, a live unmerged worktree, and a clean target checkout; on merge conflict it leaves the target untouched (`plugins/board/src/tools/worktrees.js:96-149`). No plugin tool pushes to a remote, so pushing `origin/main` remains a router duty explicitly forbidden without validation (`agents/asuka.md:391`). The cycle closes with one final report listing shipped paths per lane, command and counts as evidence, open items, the plan, and durable memo or skill updates (`agents/asuka.md:532-542`).

## Supervision and limits

The router supervises with `board_read` and `board_digest` (`agents/asuka.md:193`, `agents/asuka.md:217-218`). The synchronous `context` hook seeds the digest cache and liveness record for an attached lane before session events arrive (`plugins/board/src/hooks.js:856-870`, `plugins/board/src/liveness/events.js:64-79`). Liveness is an in-memory map of lane records folded from `session.*` events with injected `wake` as its only outbound channel (`plugins/board/src/liveness/index.js:1-3`, `plugins/board/src/liveness/index.js:23-29`, `plugins/board/src/liveness/events.js:87-89`). Defaults are 300 s idle stall, 600 s board silence, 120 s unattached, 180 s before the first nudge, 60 s nudge interval, 3 max nudges, 5 loop threshold, 3 no-progress steps and 300 s await-verdict (`plugins/board/src/liveness/index.js:9-21`, `plugins/board/config.json:4-11`, `plugins/board/config.json:16`). `flagsFor` derives `IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `AWAIT_VERDICT` and `UNATTACHED` only for lanes with a `taskId` (`plugins/board/src/liveness/flags.js:5-37`). `maybeNudge` emits rate-limited synthetic nudges and escalates at `max_nudges` by transitioning the task to `stalled` and posting a `STALL:*` `ASK` to `main` (`plugins/board/src/liveness/escalation.js:71-91`, `plugins/board/src/liveness/escalation.js:93-118`, `plugins/board/src/liveness/escalation.js:40-69`). `tick` calls `timeoutReviews`, which re-requests a review once on deadline expiry and marks it `stalled` with `review_timeout` on the second timeout (`plugins/board/src/liveness/tick.js:26-69`, `plugins/board/src/liveness/tick.js:88-102`). Admission and hook-trace logs rotate to `.1` at 1 MB (`plugins/board/src/load-state.js:23-25`, `plugins/board/src/load-state.js:48-60`).

## Strengths

- Header-bound deterministic attach makes an auto-attached child and a manual `board_task_attach` fallback follow the same protocol with the same immutable identity (`plugins/board/src/admission/index.js:360-398`, `plugins/board/src/tools/tasks.js:238-322`).
- Admission is fail-closed on header, root, duplicate active sessions and lock contention with a 50 ms `ELOCKED` retry, releasing reserved slots when claim fails (`plugins/board/src/admission/index.js:238-325`).
- The rendered goal block is byte-stable per `goal.version`, keeping the prompt prefix cache intact across context renders (`plugins/board/src/digest.js:95-114`, `plugins/board/src/hooks.js:327-347`).
- Liveness flags, nudges and review deadlines escalate stalled lanes into a `STALL:*` `ASK` to `main` rather than waiting silently (`plugins/board/src/liveness/flags.js:5-37`, `plugins/board/src/liveness/escalation.js:71-91`, `plugins/board/src/liveness/tick.js:26-69`).
- Authority derives from the bound identity, and task `role` metadata cannot escalate a session (`plugins/board/src/roles.js:100-108`, `plugins/board/src/tasks/rules.js:39-40`).

## Weaknesses

- Liveness state is a process-local `Map`, so a plugin restart loses lane records and in-flight nudge counters (`plugins/board/src/liveness/index.js:25-26`).
- Metrics persistence, warn posts, session binding and review wakes are best-effort with caught errors, so evidence can lag the task store (`plugins/board/src/liveness/escalation.js:35-37`, `plugins/board/src/liveness/escalation.js:66-68`, `plugins/board/src/admission/index.js:430-436`).
- `board_reset(revision)` is root-only and irreversible, so a mistaken reset destroys the append-only milestone tape (`agents/asuka.md:204`).
- `max_workers` counts the caller's dispatch subtree, not global tasks, so several sibling routers can still exceed 8 concurrent running tasks (`plugins/board/src/tasks/index.js:467`, `plugins/board/src/tasks/index.js:510-520`, `plugins/board/config.json:2`).
- Pushing `origin/main` is not automated by any board tool; it depends on the router's manual validation and push step (`agents/asuka.md:391`, `plugins/board/src/tools/worktrees.js:96-149`).

## Open questions

- Goal v12 assigns the final push of `origin/main` to the verification lane, while `agents/asuka.md:391` forbids pushing unvalidated changes and no plugin tool pushes; the atomic boundary between verified integration and remote push is still a router responsibility rather than an enforced tool gate (`agents/asuka.md:391`, `plugins/board/src/tools/worktrees.js:96-149`).
- `agents/reviewer.md:21` allows `board_post` for the reviewer while `plugins/board/src/roles.js:36-40` denies it; the fail-closed role matrix `[...READ_TOOLS, "board_verdict"]` wins at runtime (`plugins/board/src/gates/review-gate.js:78-82`).
- Long-run behavior of the board message log under heavy swarm traffic is not measured; 1 MB rotation keeps individual logs bounded but appends no archival or query index (`plugins/board/src/load-state.js:23`, `plugins/board/src/load-state.js:48-60`).
