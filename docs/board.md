# Technical architecture of the board

## Overview

The board is the append-only coordination log and JSON-backed state store for one swarm. A session pins itself to a board root with `board_attach` (`plugins/board/src/tools/board.js:67`), and `resolveRoot` maps that session, its bind entry, its `OPENCODE_BOARD_ROOT` override, or its parent chain onto the root (`plugins/board/src/tools/context.js:149-199`). Each root owns a board record with `next_seq`, `messages`, `participants`, `dedupe` and `read_cursors` plus a separate task record with `tasks`, `order` and sequence counters (`plugins/board/src/store.js:33-39`, `plugins/board/src/store.js:41-83`). Board text is untrusted peer data, never an instruction; the system board block repeats that rule and never carries message bodies (`plugins/board/src/tools/context.js:15-16`, `plugins/board/src/digest.js:52-60`).

The surface is 18 named board tools (`plugins/board/src/roles.js:13-32`), four role allowlists (`plugins/board/src/roles.js:34-48`), a hook pipeline that rejects unauthorized or out-of-cadence calls (`plugins/board/src/hooks.js:513`, `plugins/board/src/hooks.js:649`), and four on-disk state locations guarded by a per-root lock (`plugins/board/src/store.js:147-157`, `plugins/board/src/store.js:226-228`, `plugins/board/src/store.js:393-445`). Full tool schemas, gate semantics and hook wiring remain authoritative in [TOOLS.md](../plugins/board/docs/TOOLS.md), [GATES.md](../plugins/board/docs/GATES.md) and [HOOKS.md](../plugins/board/docs/HOOKS.md); for the actor lifecycle see [swarm.md](swarm.md), for the 12-frame animation see [swarm-run.gif](../assets/swarm-run.gif) and its render source [swarm-run.html](../assets/swarm-run.html), and for install and config see [setup.md](setup.md).

## Tool surface and roles

The 18 tools in `BOARD_TOOLS` order are `board_attach`, `board_post`, `board_read`, `board_reset`, `board_task_create`, `board_task_claim`, `board_task_attach`, `board_task_dispatch`, `board_task_list`, `board_task_metrics`, `board_task_resume`, `board_task_cancel`, `board_worktree_remove`, `board_merge`, `board_verdict`, `board_digest`, `board_goal_set` and `board_goal_amend` (`plugins/board/src/roles.js:13-32`). Their constructors are `boardAttachTool` (`plugins/board/src/tools/board.js:67`), `boardPostTool` (`plugins/board/src/tools/board.js:155`), `boardReadTool` (`plugins/board/src/tools/board.js:351`), `boardResetTool` (`plugins/board/src/tools/board.js:419`), `taskCreateTool` (`plugins/board/src/tools/tasks.js:105`), `taskClaimTool` (`plugins/board/src/tools/tasks.js:212`), `taskAttachTool` (`plugins/board/src/tools/tasks.js:242`), `taskDispatchTool` (`plugins/board/src/tools/tasks.js:353`), `taskListTool` (`plugins/board/src/tools/tasks.js:520`), `taskMetricsTool` (`plugins/board/src/tools/metrics.js:47`), `taskResumeTool` (`plugins/board/src/tools/tasks.js:549`), `taskCancelTool` (`plugins/board/src/tools/tasks.js:582`), `worktreeRemoveTool` (`plugins/board/src/tools/worktrees.js:151`), `boardMergeTool` (`plugins/board/src/tools/worktrees.js:96`), `taskVerdictTool` (`plugins/board/src/tools/tasks.js:636`), `boardDigestTool` (`plugins/board/src/tools/digest.js:7`), `boardGoalSetTool` (`plugins/board/src/tools/board.js:470`) and `boardGoalAmendTool` (`plugins/board/src/tools/board.js:543`).

```mermaid
flowchart LR
  subgraph Surface["18 BOARD_TOOLS"]
    direction TB
    A["board_attach<br/>board_post<br/>board_read<br/>board_reset"]
    B["board_task_create<br/>board_task_claim<br/>board_task_attach<br/>board_task_dispatch<br/>board_task_list"]
    C["board_task_metrics<br/>board_task_resume<br/>board_task_cancel<br/>board_worktree_remove"]
    D["board_merge<br/>board_verdict<br/>board_digest<br/>board_goal_set<br/>board_goal_amend"]
  end
  subgraph Pipeline["Hook pipeline"]
    direction TB
    E["Role gate<br/>4 bound allowlists"]
    F["execute.before<br/>review + status gates"]
    G["execute.after<br/>cadence + goal nudge"]
    H["context hook<br/>identity-only block"]
  end
  subgraph Files["Four store files"]
    direction TB
    I[("root.json<br/>log, goal, cursors")]
    J[("root.tasks.json<br/>tasks, order, seq")]
    K[("root.metrics<br/>counters")]
    L[("bind.json<br/>session to root")]
  end
  Surface -->|"tool call"| E
  E -->|"allowed"| F
  F -->|"accepted"| G
  G -->|"state change"| H
  H --> I
  H --> J
  H --> K
  H --> L
```

`ROLE_TOOLS` grants `conductor` the whole surface (including the deterministic dispatch entry point `board_task_dispatch`), `reviewer` only `READ_TOOLS` plus `board_verdict` (explicitly no `board_post`, dispatch or task lifecycle, role-switching attach, worktree removal or merge), `worker` `READ_TOOLS` plus `board_post` and `board_task_attach`, and `unbound` `READ_TOOLS` plus the two identity bootstraps (`plugins/board/src/roles.js:34-48`, `plugins/board/src/tools/index.js:48`). `allowedTools` implements role lookup, which falls back to the fail-closed `unbound` list for any unknown role (`plugins/board/src/roles.js:71-76`); `normalizeRoleName` maps `prime` and `main` onto `conductor` (`plugins/board/src/roles.js:58-69`), `toolName` strips `mcp__board__` and dotted prefixes (`plugins/board/src/roles.js:50-56`), and `check` emits a model-readable `[board] ROLE DENIED` refusal (`plugins/board/src/roles.js:86-99`). `createRoleGate.beforeTool` applies that matrix to live bindings (`plugins/board/src/roles.js:139-152`, `plugins/board/src/hooks.js:576`). `identityRole` derives authority only from the bound identity — `reviewer`, `worker`, or `worker` via `identity.task` — and `resolveRole` checks the bound identity before root equality or `isCallerMain` (`plugins/board/src/roles.js:100-109`, `plugins/board/src/roles.js:111-137`). The stable `[<task-id>;<worktree-id>]` header comes from `headerFor` and `worktreeIdFor` (`plugins/board/src/ids.js:23-29`), with `parseHeader` enforcing filename-safe ids on the first non-empty line (`plugins/board/src/ids.js:5`, `plugins/board/src/ids.js:36-66`). `headerOk` checks that a header matches the task id and one of its derived worktree ids (`plugins/board/src/tools/context.js:242-250`).

`board_post` stores deduped messages with one of `INFO`, `ASK`, `RESULT`, `HOLD`, `VETO` and returns a receipt saying only a direct `ASK`/`HOLD`/`VETO` wakes its target (`plugins/board/src/tools/board.js:155-165`, `plugins/board/src/tools/board.js:217-225`, `plugins/board/src/tools/board.js:273`, `plugins/board/src/tasks/rules.js:94`, `plugins/board/src/tools/context.js:13`); `resolveWakeTarget` never treats `ALL` or `main` as a session (`plugins/board/src/store.js:91-110`). A worker's own `RESULT` while its task is `dispatching` or `running` returns `resultReviewPlan`, parking the task in `review` with `review_state: "requested"` and `review_deadline_at: null` (`plugins/board/src/tools/board.js:37-57`). `board_read` returns messages after a message-id cursor plus `hasMore`, participants and a task summary (`plugins/board/src/tools/board.js:351-355`), while `board_digest` and `board_task_metrics` expose bounded views (`plugins/board/src/tools/digest.js:7-10`, `plugins/board/src/tools/metrics.js:47-50`).

## Persistence and locking

Four paths back every root: `<root>.json` via `boardPath`, `<root>.tasks.json` via `tasksPath`, `<root>.metrics` via `metricsDir`, and shared `bind.json` via `bindPath` (`plugins/board/src/store.js:147-157`, `plugins/board/src/store.js:226-228`). All JSON writes go through `writeJsonAtomic`, which writes a pid-and-timestamp temp file and renames it into place, removing the temp on failure (`plugins/board/src/store.js:185-199`). Missing or corrupt records normalize to `blankBoard` and `blankTasks`, keeping `next_seq: 1` and empty `messages`, `participants`, `dedupe`, `read_cursors`, `tasks` and `order` (`plugins/board/src/store.js:33-39`, `plugins/board/src/store.js:41-83`). `lastReadSeq` and `markRead` keep a monotonic per-session read cursor on the board record, advanced only by `board_read`, with absent or garbage values read as `0` (`plugins/board/src/store.js:117-133`).

`isCallerAuthorized` allows the root itself, a `bind.json` entry for that root, or a session already bound as a task under it (`plugins/board/src/store.js:242-260`); `isSessionBoundToRoot` excludes the root so bound participants cannot act as `main` on a verdict (`plugins/board/src/store.js:263-282`); `isCallerMain` additionally requires no `parentID` in the host session record, preventing child spoofing (`plugins/board/src/store.js:285-310`). `withLock` takes a per-root `mkdir` mutex guarded by a `lease.json` heartbeat that `renewLease` refreshes inside the critical section and `releaseLock` removes in `finally` (`plugins/board/src/store.js:309-342`, `plugins/board/src/store.js:370-385`, `plugins/board/src/store.js:393-445`). Takeover is only allowed when the same-host owner pid is dead or the cross-host heartbeat expired past `LOCK_LEASE_DEFAULT_MS = 30000`, with a `10_000` ms mtime fallback for lease-less legacy locks (`plugins/board/src/config.js:28`, `plugins/board/src/store.js:12-15`, `plugins/board/src/store.js:342-368`). Contention retries `20` ms × `250` before throwing `ELOCKED` (`plugins/board/src/store.js:12-14`, `plugins/board/src/store.js:398-419`). Diagnostic logs `admission.log` and `hook-trace.log` use fail-open one-file rotation at `DEFAULT_MAX_LOG_BYTES = 1024 * 1024`, renaming the current file to `<name>.1` before starting fresh (`plugins/board/src/load-state.js:13-27`, `plugins/board/src/load-state.js:48-74`).

## Goal state and cached context

`normalizeBoard` normalizes `goal` into `version`, `headline`, `constraints`, `updated_at`, `source_prompt`, `expanded` and `expansion` (`plugins/board/src/tools/context.js:93-105`). Caps are 12 constraints of 200 chars each, `source_prompt` 4000 chars, and 12 expansion items of 200 chars each in `architecture`, `non_goals` and `open_gaps` (`plugins/board/src/tools/context.js:46-50`, `plugins/board/src/tools/context.js:52-62`, `plugins/board/src/tools/context.js:64-79`). `board_goal_set` and `board_goal_amend` are main-only and use `expected_version` to guard stale writes, with each call incrementing `goal.version` (`plugins/board/src/tools/board.js:470-476`, `plugins/board/src/tools/board.js:543-549`). `renderGoalBlock` emits a version-free `## Goal` headline, the exact headline and up to 12 constraints with no paraphrase or truncation (`plugins/board/src/digest.js:95-112`). The `context` hook re-renders that goal text each turn with no version-keyed cache: because the rendering omits `goal.version`, `board_goal_set` and `board_goal_amend` bumps that leave the headline and constraints unchanged emit a byte-identical system prefix and preserve the prompt cache, while real headline or constraint edits change it (`plugins/board/src/hooks.js:346-358`, `plugins/board/src/hooks.js:904-907`). Append-once `bufferFooter` and a fixed-size 2560-byte left-padded `flushFooters` slot carry trailing notices at constant byte length so notice churn never re-bills or grows the cached prefix (`plugins/board/src/hooks.js:145-183`, `plugins/board/src/hooks.js:908-909`). `goalNudgeText` is advisory only: successful `board_task_create` for a worker or `board_merge` without an expanded goal appends `GOAL SUGGESTED`, and never blocks the call (`plugins/board/src/gates/goal-nudge.js:1-15`, `plugins/board/src/hooks.js:847`). The `context` hook renders a separate identity-only `<board>` block with `renderBoardBlock`, capped at 1024 bytes and deliberately excluding volatile status, counters and message bodies (`plugins/board/src/hooks.js:873-913`, `plugins/board/src/digest.js:4`, `plugins/board/src/digest.js:52-93`).

## Task records and legal transitions

Thirteen `STATUSES` define the task lifecycle: `queued`, `ready`, `dispatching`, `running`, `idle`, `waiting`, `blocked`, `review`, `done`, `failed`, `stalled`, `dropped`, `cancelled` (`plugins/board/src/tasks/rules.js:5-19`). `WORKSPACES` is `git`, `read`, `direct`, `shadow`; `TERMINAL` is `done`, `failed`, `dropped`, `cancelled`; `REVIEW_STATES` is `none`, `requested`, `active`, `verdict_sent`, `rework`; `REVIEW_MODES` is `none`, `self`, `subagent` (`plugins/board/src/tasks/rules.js:21-26`). `MSG_TYPES` lists `INFO`, `ASK`, `RESULT`, `HOLD`, `VETO` (`plugins/board/src/tasks/rules.js:94`), `effectivePriority` ages waiting tasks by one band per 60 s floored at `-1` (`plugins/board/src/tasks/rules.js:218-227`), and `wouldCycle` rejects dependency cycles before creation (`plugins/board/src/tasks/rules.js:229-234`). `promoteReadyFromState` pops a lazy-deletion min-heap ordered by `(effectivePriority, seq, id)` to promote queued tasks (`plugins/board/src/tasks/index.js:90-93`). `SLOT_STATUSES` is `dispatching` and `running` (`plugins/board/src/tasks/rules.js:90`).

```mermaid
stateDiagram
  [*] --> queued
  [*] --> ready
  queued --> ready
  ready --> dispatching
  dispatching --> running
  dispatching --> review
  running --> review
  dispatching --> ready
  dispatching --> failed
  running --> ready
  running --> failed
  review --> done
  review --> ready
  review --> stalled
  stalled --> ready
  failed --> ready
  done --> [*]
```

`create` rejects self-dependency and `wouldCycle`, then starts a task `ready` when `doneDeps` holds and `queued` otherwise (`plugins/board/src/tasks/index.js:163`, `plugins/board/src/tasks/index.js:222-230`). `admit` parses the header, checks caller authorization, task existence, worktree ids, `ready` status, `doneDeps`, and the per-caller slot cap before setting `dispatching` and `dispatched_by` (`plugins/board/src/tasks/index.js:446-482`). That cap is `runningCountTree(state, caller) >= this.maxWorkers`: `runningCountTree` walks `dispatched_by` and task `session_id` transitively through the caller's own dispatch subtree, so `max_workers: 8` (`plugins/board/config.json:2`) scopes a caller's tree rather than global concurrency (`plugins/board/src/tasks/index.js:467-470`, `plugins/board/src/tasks/index.js:505-522`, `plugins/board/src/tools/digest.js:24-30`). `attach` binds an unbound child from the dispatch lease, refuses to steal another session or mutate a terminal task, and sets `running` (`plugins/board/src/tasks/index.js:554-580`); `board_task_attach` is the idempotent fallback for a missing auto-attach (`plugins/board/src/tools/tasks.js:242-248`). `transition` validates the target against `STATUSES` and maintains attempt, event and terminal timestamps (`plugins/board/src/tasks/index.js:582-615`); `release` frees a slot on failed dispatch, incrementing `attempts` and setting `ready` below `max_attempts` or `failed` at the cap (`plugins/board/src/tasks/index.js:617-636`). `board_task_dispatch` is the conductor-only deterministic dispatch entry point: it admits a ready task, creates the child session and starts the built-in `subagent` tool on that session (`plugins/board/src/tools/tasks.js:353-518`, `plugins/board/src/tools/index.js:48`). `board_task_resume` and `board_task_cancel` are main-only lifecycle entry points (`plugins/board/src/tools/tasks.js:549-553`, `plugins/board/src/tools/tasks.js:582-586`).

Review and verdict close the loop. `resultReviewPlan` parks a `dispatching` or `running` task in `review` on its own worker's `RESULT` with `review_state: "requested"` and `review_deadline_at: null`; there is no review timeout timer (`plugins/board/src/tools/board.js:37-57`). `onSessionIdle` settles a RESULT or an idle attached running task into `review` and wakes `main` via `wakeReview`, holds a parent in `idle`/`running` while it has live children, and stalls an ended session with no RESULT as `stall_kind: "no_result"` (`plugins/board/src/liveness/tick.js:39-115`, `plugins/board/src/liveness/tick.js:117-252`, `plugins/board/src/liveness/escalation.js:190-205`). `board_verdict` is available to `main` or the seated reviewer on `review_state`, requires acceptance evidence, and marks a task `done` or returns it to `ready` for `rework` (`plugins/board/src/tools/tasks.js:636-640`). `board_merge` is main-only, accepts only a committed `done` worktree change, and aborts on conflict without touching the target (`plugins/board/src/tools/worktrees.js:96-100`); `board_worktree_remove` is explicit cleanup (`plugins/board/src/tools/worktrees.js:151-154`).

## Gates, admission and liveness

`statusGate` refuses `MUTATING` tools (`edit`, `write`, `patch`, `shell`, `subagent`, `task`) once the cadence window is blocked, keeps `board_post`, `board_verdict` as `RESET_TOOLS`, excludes `NO_COUNT` read-only discovery (`read`, `grep`, `glob`, `list`, `read_shell`) and all `board_*` tools plus `subagent` from the counted predicate, and emits `[board] STATUS REQUIRED` with a task id (`plugins/board/src/gates/status-gate.js:14-25`, `plugins/board/src/gates/status-gate.js:74-79`, `plugins/board/src/gates/status-gate.js:83-96`). Tasks in `review`, `done`, `cancelled`, `failed` or `stalled` never block their session (`plugins/board/src/gates/status-gate.js:24-25`, `plugins/board/src/gates/status-gate.js:98-100`). `reviewGate` refuses all mutation for a `reviewer` seat with `[board] REVIEWER SEAT` and refuses `MUTATING` tools — including `board_task_create`, `board_task_resume` and `board_task_cancel` — for a worker with unresolved review debt with `[board] REVIEW REQUIRED` (`plugins/board/src/gates/review-gate.js:22-33`, `plugins/board/src/gates/review-gate.js:77-99`).

Hook order in `hooks.js` is `execute.before` registering the role, review and status gates (`plugins/board/src/hooks.js:513`, `plugins/board/src/hooks.js:525`, `plugins/board/src/hooks.js:576`, `plugins/board/src/hooks.js:636`), `execute.after` running `reviewGate.afterTool`, `statusGate.afterTool` and `goalNudgeText` (`plugins/board/src/hooks.js:649`, `plugins/board/src/hooks.js:659`, `plugins/board/src/hooks.js:836`, `plugins/board/src/hooks.js:847`), and the `context` hook injecting the identity-only board and goal blocks (`plugins/board/src/hooks.js:866`, `plugins/board/src/hooks.js:894`). `createAdmission` handles dispatch events (`subagent`, `session_prompt` and header-bearing prompts) (`plugins/board/src/admission/index.js:144-150`, `plugins/board/src/admission/index.js:189`). The scheduler is one-shot and turn-driven: `hooks.js` awaits `tick()` after tool and event boundaries (`plugins/board/src/hooks.js:859`, `plugins/board/src/hooks.js:940`), and `pendingSummary` appends ready/review backlog footers to `board_*` results whenever work is pending (`plugins/board/src/scheduler.js:8-20`, `plugins/board/src/scheduler.js:45-71`). Shipped defaults are `max_workers: 8`, `admission_mode: "auto"`, `cadence_every_calls: 8`, `cadence_block_calls: 16`, `max_log_bytes: 1048576` and `lock_lease_ms: 30000` (`plugins/board/config.json:2`, `plugins/board/src/config.js:10-24`, `plugins/board/src/config.js:28`). There is no `board_post` rate limit and no wake cooldown; direct `ASK`/`HOLD`/`VETO` wakes the resolved recipient with a truthful receipt (`plugins/board/src/tools/board.js:13`, `plugins/board/src/tools/context.js:15-16`). Liveness flags are state-driven (`LOOP`, `NO_PROGRESS`, `UNREPORTED`, `UNATTACHED`) and render as single-line nudges, not verdicts (`plugins/board/src/liveness/flags.js:6-17`, `plugins/board/src/digest.js:136-146`).

## Strengths

- One explicit, fail-closed tool list and role matrix deny any newly registered board tool until a role allowlist names it (`plugins/board/src/roles.js:11-13`, `plugins/board/src/roles.js:71-76`).
- Authority comes only from bound identity; task `role` is metadata and cannot escalate a session (`plugins/board/src/roles.js:100-109`, `plugins/board/src/tasks/rules.js:38-41`).
- Atomic JSON renames, a heartbeat-guarded per-root mutex and provable-death takeover prevent partial writes and silent corruption (`plugins/board/src/store.js:185-199`, `plugins/board/src/store.js:342-368`, `plugins/board/src/store.js:393-445`).
- Version-free goal and identity-only context blocks plus a fixed-size footer slot keep the system prefix byte-stable for the prompt cache (`plugins/board/src/hooks.js:145-183`, `plugins/board/src/hooks.js:346-358`, `plugins/board/src/digest.js:52-93`, `plugins/board/src/digest.js:95-112`).
- Status, review and role gates are fail-closed on mutations while leaving reads and the reporting channel open (`plugins/board/src/gates/status-gate.js:14-25`, `plugins/board/src/gates/review-gate.js:22-33`).
- Dependency cycles, terminal states, worktree ids and per-caller slot trees are validated inside the task store rather than trusted to prompt discipline (`plugins/board/src/tasks/rules.js:229-234`, `plugins/board/src/tasks/index.js:446-482`, `plugins/board/src/tasks/index.js:505-522`).

## Weaknesses

- The board log and task records only grow: there is no retention or compaction of old messages and completed tasks in the store (`plugins/board/src/store.js:33-39`, `plugins/board/src/store.js:201-223`).
- The per-root mutex is process-and-host scoped through `pidAlive` and lease heartbeats, not a distributed consensus store (`plugins/board/src/store.js:21-31`, `plugins/board/src/store.js:342-368`).
- `transition` validates status membership only; it does not enforce a global state machine, so callers must supply the legal edges documented above (`plugins/board/src/tasks/index.js:582-615`).
- `max_workers: 8` bounds a caller's dispatch subtree, not total swarm concurrency, so several callers can exceed eight running tasks in aggregate (`plugins/board/config.json:2`, `plugins/board/src/tasks/index.js:467-470`, `plugins/board/src/tasks/index.js:505-522`).
- Logging is fail-open and drops errors instead of surfacing them into the hook path (`plugins/board/src/load-state.js:48-74`).
- `board_merge` and `board_verdict` operate on local worktrees and caller-supplied acceptance evidence; no plugin tool pushes to `origin/main` (`plugins/board/src/tools/worktrees.js:96-100`, `plugins/board/src/tools/tasks.js:636-640`, `agents/asuka.md:361`).

## Open questions

- How to bound historical board and task growth without breaking `read_cursors`, `dedupe` or verdict evidence (`plugins/board/src/store.js:33-39`, `plugins/board/src/store.js:117-133`).
- How `max_workers` should be interpreted for multi-root or multi-caller swarms, given that `runningCountTree` counts only the caller's dispatch subtree (`plugins/board/src/tasks/index.js:505-522`, `plugins/board/src/tools/digest.js:24-30`).
- Push authority remains a router duty rather than a board tool: `agents/asuka.md:361` forbids pushing unvalidated changes, so integration to `origin/main` is outside the tool surface documented here (`plugins/board/src/tools/worktrees.js:96`, `agents/asuka.md:361`).
