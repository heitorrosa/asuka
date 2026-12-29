# Swarm

A swarm is one router session (`asuka`) coordinating several specialist sessions through one board root. This page is the dispatch protocol end to end, as the router prompt (`agents/asuka.md`) and the board implement it.

## 1. Attach and charter

The router calls `board_attach(root)` once at session start. The root may be a plain name such as `swarm-build` or a session id. An unbound session is refused by the board, so attach comes before anything else.

Then it posts the charter to ALL:

```
board_post({ to: "ALL", type: "INFO", body: "[charter] ..." })
```

The charter states the goal, the lanes, the slot limit, the integration target and the end state. Board and swarm are paired: one root per swarm, and every task and verdict stays on it.

## 2. Planning swarm

For anything touching 2+ files, an unfamiliar codebase, an ambiguous request or no written spec, the router runs planners before execution (`agents/asuka.md:264-274`):

- Create 2-4 tasks with `agent: "planner"`, sliced by question (domain model, interfaces, tests and failure modes, constraints and prior art), with no dependencies between them.
- Each brief names the questions, the files or areas to inspect, the required output format, and forbids edits.
- Each planner posts RESULT with Facts (`path:line`), Interfaces, Constraints, Risks, Unknowns and a Proposed split.
- The router synthesizes. Conflicts are settled by reading the cited file, not by voting.
- If intent is unsettled it loads the brainstorming skill; once a design is clear it loads writing-plans and writes the plan with exact files, interfaces and acceptance checks.

## 3. Task creation

`board_task_create` returns `{task_id, worktree_id, header, brief}`. Each task carries ("Task creation" in `agents/asuka.md`):

- `title`, one line.
- `deps`, task ids, empty only when the lane is genuinely independent.
- `agent`: `planner`, `worker` or `reviewer`.
- `files_touched`: the declared scope, one glob per owned area. Two lanes never declare the same path.
- `brief` / `brief_text`, and `max_attempts` (default 2).
- `workspace` when isolation is not `git` (for example `direct` on a dirty config repo), and `shell: true` when the lane must run tests.

Briefs state the task's acceptance checks and stop rules; the board admission hook enforces dependencies, slot limits and worktree isolation rather than proof-gate policy.

## 4. Brief format

A brief is a Markdown file with: objective, owned files, interfaces to preserve, acceptance checks as exact commands, envelope format, and stop rules. The router writes it in the canonical checkout, and the admission hook copies it into the worktree. No brief templates ship in this repo: the policy-gate template directory named in `agents/asuka.md` under `~/.config/opencode/plugins/board/` does not exist here.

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

The `execute.before` hook on `subagent` parses the header, validates the caller, checks that dependencies are `done` and the task is `ready`, reserves a slot under the task lock, prepares the worktree, copies the brief, and rewrites the prompt to header + BOARD BLOCK + original body ("Dispatch and admission" in `agents/asuka.md`). A refused admission returns a short reason and does not run; the fix is to create the missing task, wait for a dependency or a free slot, never to retry the same call unchanged.

With `admission_mode: auto` the hook creates the worktree. With `manual`, the router calls `board_task_claim(task_id)` first and puts the returned path in the brief. Never dispatch by another route: no `opencode run`, no manual session create, no headerless prompt.

The child's first tool call is `board_task_attach(header)`. It is idempotent, so the child calls it even when the board already auto-attached it; it binds the board, moves to the worktree, grants scoped write, seeds the cursor, and the board posts ACK.

### One dispatch round

```mermaid
sequenceDiagram
    participant R as Router (main)
    participant B as Board hooks
    participant W as Worker session
    participant V as Reviewer session
    R->>B: board_task_create
    B-->>R: task_id, header, brief
    R->>B: subagent, prompt starts with header
    B->>B: admission, check deps and slot, prepare worktree
    B-->>W: header + BOARD BLOCK + brief
    W->>B: board_task_attach(header)
    B-->>W: ACK, worktree, scoped write
    W->>B: STATUS, ASK, RESULT
    B->>B: RESULT moves the task to review
    R->>B: board_read, board_digest
    R->>V: subagent reviewer, same header, role reviewer
    V->>B: board_task_attach(role reviewer)
    V->>B: board_verdict
    R->>B: board_verdict on the worker task
    R->>B: board_merge(task_id)
    R->>B: board_worktree_remove(task_id)
```

The reviewer is a separate seat, never the worker: `board_task_attach` with `role: "reviewer"` refuses the root session and any session that ever worked the task (`plugins/board/src/host/binding.js:217-236`). Main assigns the seat by dispatching that reviewer; the worker never seats one.

## 7. Slot limits

`max_workers` (default 8, `plugins/board/config.json:2`, overriding `plugins/board/src/config.js:11`) caps concurrently running tasks per caller; `dispatching` and `running` consume a slot (`plugins/board/src/tasks/rules.js:88`). Admission reserves the slot under the task lock, and a released slot either returns the task to `ready` for another attempt or marks it `failed` once `max_attempts` is spent (`plugins/board/src/tasks/index.js:480-494`).

Dispatch ("Dispatch and admission" in `agents/asuka.md:293-316`): all independent lanes go out as parallel `subagent` calls in one turn, subject only to the board's `max_workers` slot cap and disjoint `files_touched` — no initial 3-worker stage and no ACK/STATUS precondition. STATUS is due every 8 counted calls, mutating tools are blocked at 16 until `board_post` or `board_verdict` resets the window, with repeat nudges after 4 more counted calls (`plugins/board/config.json:17-18`, `plugins/board/src/gates/status-gate.js:6-36`, `:104`); `board_post` is limited to 6 posts/min with burst 3, and only `0` disables the check (`plugins/board/config.json:19-20`, `plugins/board/src/tools/index.js:34-53`).

`experimental.subagent_depth` stays at 2 (`opencode.json:11`) so a master orchestrator can dispatch asukas that each spawn their own subagents under their own limit.

Every subagent call carries a task and a header, including planner, reviewer, researcher and explore. Continue a lane with `subagent(sessionID=..., prompt="[<header>]\n...")` instead of creating a new task, unless the lane is unrecoverable.

## 8. RESULT and verdict flow

The worker posts STATUS/ASK/RESULT and returns a 300-word envelope (Status, Mutations, Verification, Risks, Open questions). A RESULT flips the task to `review` and raises review debt.

The router verifies before it trusts ("Verification with read_shell" in `agents/asuka.md`):

- read the diff, status and log with `read_shell`,
- re-run the acceptance command and compare counts,
- confirm every mutation is inside the declared scope and the worktree.

Then `board_verdict(task_id, "done" | "rework", evidence)`. Only the root or a session bound as main, or the task's seated reviewer, may verdict; the task's own worker never can (`plugins/board/src/tools/tasks.js:456-491`). On `rework`, `board_task_resume` starts the next attempt with the note. For `review_mode: subagent`, a reviewer task is created with `parent_task_id`, `role: "reviewer"` as metadata and `review_mode: "self"`, and the reviewer agent is dispatched; main assigns the seat by dispatching that reviewer with the header, and the reviewer claims it with `board_task_attach(role: "reviewer")` (`plugins/board/src/tools/tasks.js:108-149`, `:130-139`). The bound reviewer seat permits reads plus `board_verdict` only, with no `board_post` (`plugins/board/src/roles.js:36-40`). A reviewer reports `REVIEWER DONE <R> for <T>` and the router posts verdicts on both tasks. A worker task is not done until the reviewer envelope is verified.

Accepted lanes enter an integration queue. The router does not merge by hand: `board_merge(task_id, target?)` is main-only, requires the task to be `done`, refuses a dirty target, aborts on conflict and leaves the target untouched (`plugins/board/src/tools/worktrees.js:96-149`). After integration evidence, `board_worktree_remove` cleans the lane up. A lane is done only when its output is integrated.

## 9. Guard rails

Three checks shape a round:

- **Review gate.** While a task sits in `review` with `review_state` `requested` or `active`, its worker is refused mutating tools with `[board] REVIEW REQUIRED`, and the seated reviewer is restricted to reads plus `board_verdict` (`plugins/board/src/gates/review-gate.js`).
- **Status gate.** A session that goes `cadence_every_calls` (8) without a post is nudged, and blocked at `cadence_block_calls` (16) for mutating tools, with `[board] STATUS REQUIRED`; repeat nudges are throttled to once every four additional counted calls (`plugins/board/src/gates/status-gate.js`).
- **Mention rule.** There is no separate mention gate in the source: `board_post` dedupes/unknown-recipient refusals require `board_read` first, and validates the recipient against the board participants (`plugins/board/src/tools/board.js:217-233`). Address peers by task id, never by session id.

## 10. Supervision

- Poll `board_read` with a cursor; `board_digest` shows the ready queue, running tasks and free slots. Direct ASK, HOLD or VETO posts to a task or session wake that target; posts to `main` or `ALL` do not wake (`plugins/board/src/tools/board.js:259-270`).
- After a worker RESULT, poll `board_digest` and read the review debt footer: review debt is appended to context system text, not a wake on every RESULT (`plugins/board/src/hooks.js:142-166`, `:744-758`, `plugins/board/src/gates/review-policy.js:69-71`).
- Liveness flags (`IDLE`, `LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED`, `AWAIT_VERDICT`) are nudges, not verdicts.
- A stale lane is steered once, then killed, then re-dispatched as a new task with a note pointing at the failed id. `board_task_resume` reopens a stalled, failed, waiting, blocked, review or cancelled task (`plugins/board/src/tools/tasks.js:354-384`).
- An ASK is answered, or decided with the human, then resumed or cancelled. The router never debugs the blocker itself and never takes over the file.
- Never leave two live sessions writing as the same task. A promoted fork keeps the old id as an alias only.
- Persistence: a lane ends when its output is verified and integrated (`board_verdict` then `board_merge`), or when it is definitively blocked and reported with an ASK or a Failure RESULT naming the exact blocker; never abandon a live task silently.

### The router loop

```mermaid
flowchart TD
    A[board_digest] --> B{ready queue and free slot?}
    B -- yes --> C[dispatch the next lane]
    B -- no --> D[board_read since cursor]
    C --> D
    D --> E{new messages?}
    E -- ASK --> F[answer, or decide with human, then resume or cancel]
    E -- RESULT --> G[verify diff and acceptance command]
    G --> H{pass?}
    H -- yes --> I[board_verdict done]
    H -- no --> J[board_verdict rework, then resume]
    I --> K[board_merge]
    K --> L[board_worktree_remove]
    E -- none --> M[liveness flags, steer or kill]
    M --> A
    F --> A
    J --> A
    L --> A
```

One turn of the loop is digest, then poll, then act on what changed, then digest again. The router never merges by hand and never writes in a lane's worktree.

## 11. Report

One report per swarm, at the end ("Report" in `agents/asuka.md`): what shipped per lane with the integrated path, evidence (command and counts), open items, the plan path, and what was persisted to memo or as skills. No step replay, no apology, no permission request.
