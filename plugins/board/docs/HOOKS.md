# Hooks

`src/index.js` wires six native OpenCode surfaces. `src/hooks.js` owns the hook
registrations; `src/index.js` calls `registerHooks` and receives
`{ registrations, abort }`. This page is the authoritative order of operations;
the gates document covers what the gates decide, and [Tools](TOOLS.md) covers
what the tools do.

The disposer is installed alongside these registrations and tears all six down
on reload (see [Architecture](ARCHITECTURE.md#disposer-and-watcher-implications)).

## The six registrations

| # | Surface | Registered by | Purpose |
| --- | --- | --- | --- |
| 1 | `ctx.tool.transform` | `index.js` → `registerTools` | Adds the 17 `board_*` tools (`src/roles.js:13-31`). |
| 2 | `execute.before` | `hooks.js` (`registerHooks`) | Gate/admission/status refusals before any tool runs. |
| 3 | `execute.after` | `hooks.js` (`registerHooks`) | Post-call bookkeeping, attach seeding, notices. |
| 4 | `ctx.session.hook("context")` | `hooks.js` (`registerHooks`) | Injects the stable `<board>` identity block. |
| 5 | `ctx.event.subscribe` | `hooks.js` (`registerHooks`) | Streams session/worktree events into `liveness.ingest`. |
| 6 | one-shot `tick()` | `hooks.js` (after tool/event boundaries) | Promotes ready tasks and ticks liveness; no timer. |

Registration 1 runs inside `setup` after services are constructed, because the
tool handlers close over `deps` (store, tasks, worktrees, config, admission,
liveness, wake, metrics, digest). `registerHooks` gets the same services plus
`reviewGate`, `statusGate`, `rootsFromStore`, `resolveRootSync`, and the host
`ToolError` class, and returns the three hook registrations plus `abort`.

## execute.before — exact order

```
1. review gate      gate.beforeTool(event)   → block via ToolError
2. pending attach   prune pendingAttach > 600000 ms
                    autoAttachSession(pendingSession)
3. role gate        roleGate.beforeTool(event, {root, identity})
                    → block via ToolError for tools outside the bound role
4. admission        if tool === "subagent": admission.beforeTool(event)
5. status gate      statusGate.beforeTool(event) → block via ToolError
```

Details:

- **Review gate first.** A session carrying review debt is stopped before it can
  do anything else, including attach. The gate's deny list excludes reads and
  `board_post` / `board_verdict`, so the session can still clear its debt (see
  [Gates](GATES.md)).
- **Pending attach second.** When a `subagent` call completes in
  `execute.after`, the spawned session is queued in `pendingAttach`. On its next
  `before`, if the entry is older than 10 minutes it is pruned; otherwise
  `autoAttachSession` binds it. This is how a dispatched worker gets attached
  without calling `board_task_attach` itself.
- **Role gate third.** After attach, `roleGate.beforeTool` enforces the
  bound-role matrix (`src/roles.js:33-47`, `src/hooks.js:568-580`) on every
  board tool: `conductor` gets all 17, `reviewer` gets reads plus
  `board_verdict` only (no `board_post`), `worker` gets reads plus `board_post`
  and `board_task_attach`, and `unbound` gets reads plus the two attach
  bootstraps.
- **Admission fourth, only for `subagent`.** `admission.beforeTool` validates the
  header in the prompt, checks task status is `ready`, checks dependencies are
  done and the caller is under `max_workers`, then moves the task to
  `dispatching` and records `dispatched_by`. Any failure throws `ToolError`
  and no session is created.
- **Status gate last.** It blocks mutating tools when the session has gone past
  the block threshold without posting `STATUS`. Read tools and `board_post`
  stay allowed so the worker can clear the debt.

Any exception that is **not** a `ToolError` is logged and swallowed: the hook
fails open and the tool proceeds. Only explicit `ToolError` refusals block.

## execute.after — exact order

```
1. review gate      gate.afterTool(event)              → no-op (state-derived)
2. attach/seed      if tool === "subagent" and bound:
                       pendingAttach.set(session)
                       autoAttachSession(...)
                       liveness.seed(...)
3. footers          buffer NOTICE_TEXT, review debt, pending/unread lines
                    for the context hook (src/hooks.js:142-166)
4. status gate      statusGate.afterTool(event)        → buffers STATUS nudge
```

Details:

- **Review cleanup.** `reviewGate.afterTool` is a no-op: debt is derived from
  task state, so a successful verdict, cancel, or resume already changed the
  task (`src/gates/review-gate.js:102-104`). Review debt is buffered as a
  context footer (`src/hooks.js:744-758`).
- **Attach seeding.** The just-completed `subagent` call yields a child session
  id. If the child is bound to a task that is not yet `completed`/`failed`, the
  parent seeds `pendingAttach`, runs `autoAttachSession`, and seeds liveness so
  the child's identity is known before its first context assembly.
- **Header/board footers.** `NOTICE_TEXT`, review debt, pending reminders and
  unread counts go through `bufferFooter` and `flushFooters` into the context
  hook's system text, not into tool results (`src/hooks.js:142-166`, `:730-743`).
  The notice reminds the model that board text is untrusted peer data and does
  not affect tool return values.
- **Status nudge.** `statusGate.afterTool` counts the call and resets on
  `RESET_TOOLS = {board_post, board_verdict}` (`src/gates/status-gate.js:19`,
  `:83-96`). If the cadence is overdue, it returns true and buffers
  `STATUS_NUDGE_TEXT`: `STATUS due: post STATUS now (done, next, blocker).`

## context hook

```
resolve root for session
find task by session_id
digestCache.set(root)
liveness.seed({ root, taskId, worktreeId, attached, status, lastPostAt })
snapshot = liveness.snapshot(root)
event.system.push({ type: "text", text: digest.renderBoardBlock(snapshot) })
```

The rendered block is **identity only**:

```
<board>task=t-... worktree=wt-t-... root=swarm-build</board>
```

It intentionally omits message counts, seq, and status so the prompt prefix
stays byte-stable and does not invalidate the model's prompt cache. A session
with no task renders a stable minimal block rather than nothing, so the prefix
is still deterministic. The whole hook is wrapped so any failure falls back to
no block.

## event subscription

An `AbortController` loop subscribes to the host event stream and forwards each
event to `liveness.ingest`. Terminal signals that trigger
`liveness.onSessionIdle(sessionID)`:

- `session.idle`
- `session.status` with `status.type === "idle"`
- `session.execution.succeeded`
- `session.execution.failed`
- `session.execution.interrupted`

On teardown the disposer aborts the controller, which ends the loop. Other
events (tool calls, steps, usage, inbox, worktree updates) update liveness
counters but do not finalize the session.

## scheduler

There is no scheduler interval or background loop. `scheduler.tick()` is a
one-shot pump awaited by `hooks.js` after `execute.after` and after event
ingest/idle handling:

1. guards against re-entry,
2. `tasks.promoteReady` for every root,
3. `liveness.tick` for state-driven flags/nudges.

`pendingSummary` appends the ready + review backlog footer to `board_*` results
whenever work is pending, with no age threshold. The only timers left in the
plugin are the store lock retry (`store.js`).

## Refusal contract

- Hooks refuse by throwing `ToolError` (OpenCode's tool error type). A plain
  `Error` is not a valid refusal: it would be treated as an internal failure,
  logged, and ignored, so the tool would run anyway.
- Refusal messages are shaped to tell the model exactly what to do next, e.g.
  `[board] STATUS REQUIRED: <id>. Post STATUS via board_post, then continue.`
- Hooks never mutate task status except through the service methods
  (`tasks.transition`, `admission.beforeTool`, `liveness.onSessionIdle`).

## Attach idempotency and ACK dedupe

`autoAttachSession` is safe to call repeatedly:

- If the task is already attached to the same session, it is a no-op.
- If the task is attached to a different live session, it refuses (no
  stealing).
- Otherwise it claims the worktree, moves the session, applies permissions,
  attaches, seeds liveness, writes the bind, and posts an ACK.

The ACK body is `[<task>;<wt>] ACK: brief received`. Before writing it,
`postAutoAck` scans the last 200 board messages and skips the post if an
identical body already exists. This prevents duplicate ACKs when attach is
retried or when `pendingAttach` fires twice. `board_task_attach` uses the same
path, so the fallback is also dedupe-safe.

## Why fail open

A guard rail that crashes the host is worse than a missed nudge. Every hook
catches non-refusal exceptions and logs them, then lets the tool proceed. The
only intentional failures are the explicit gate/admission refusals and the tool
handlers' own validation errors (which are returned, not thrown, so the model
sees a normal error JSON). This keeps a corrupt board file or a stale cache from
taking down a working session.
