# Deterministic board dispatch (design + verified feasibility)

Status: design reference plus implementation note as of 2027-01-01. The
`board_task_dispatch` tool exists in `plugins/board/src/tools/tasks.js` and is
wired into the asuka prompt (allowed by the global `*` permission, denied by the
four visible specialist roles); legacy header-admission/pending-queue
removal and the task `computer` field remain design-only. Native
`opencode_session_create` / `opencode_session_prompt` are denied globally in
`opencode.json`. Native `subagent` is denied globally too, with a hidden
`board-dispatcher` subagent allowing only `subagent`; `board_task_dispatch`
passes `agent: "board-dispatcher"` (and the caller sessionID) in its
`subagent.execute` context, so Asuka's schema and roster hide `subagent` while
dispatch still works. Direct use is forbidden by the conductor prompt and
denied in all visible roles. Verified against plugin sources and
isolated-server spikes on 2027-01-01.

## Current behavior and problems

The board currently relies on a prompt-carried header token and an in-memory
queue to bind spawned children to tasks. Read from the live plugin sources:

- **Header token is the dispatch identity.** `headerFor` builds
  `[<task-id>;<worktree-id>]` and `parseHeader` reads the first non-empty line
  (`plugins/board/src/ids.js:27`, `plugins/board/src/ids.js:36`). A dispatch tool
  is recognised either by name (`subagent`, `session_prompt`) or by a header in
  the first five non-empty prompt lines (`plugins/board/src/hooks.js:52-74`,
  `plugins/board/src/admission/index.js:128-147`). `board_*` tools are excluded
  from that header sniffing in both places, so a `board_task_dispatch` call
  carrying the header in its prompt is not pre-admitted by the legacy path.
- **Admission parses and requires the header.** `beforeTool` parses the prompt
  text and refuses on missing/invalid header (`plugins/board/src/admission/index.js:205-214`),
  resolves the root (`:216-217`), rejects an already-active task session
  (`:238-248`), calls `tasks.admit` (`:258`), claims the worktree (`:316`),
  rewrites the prompt with header + BOARD BLOCK (`:362-377`), and records the
  dispatch on the parent (`:394-395`).
- **Pending queue is process-local and keyed by parent session.**
  `pendingDispatch = new Map()` (`plugins/board/src/admission/index.js:64`),
  `setPending` / `takePendingForParent` (FIFO shift) (`:67-89`), TTL 10 min
  (`:65`, `:91-103`). `setPending(event.sessionID, { taskId, root, worktreeId, at })`
  runs after admission (`:395`).
- **Child auto-attach on first tool call via `deterministicAttach`.**
  Registered in `execute.before` (`plugins/board/src/hooks.js:520`). It walks the
  parent chain with `ctx.session.get` up to 4 hops, cached 60 s
  (`:243-271`), takes a pending entry FIFO from an ancestor (`:281-288`), then
  binds the task to the session and writes the `bind.json` map
  (`:300-311`). It does **not** move the session, apply permissions, or post the
  board ACK; that full path lives only in `autoAttachSession`
  (`plugins/board/src/host/binding.js:111-206`: bind, claim, `session.move`,
  `session.update` permissions, `tasks.attach`, `postAutoAck`).
- **Post-completion `ensureAttachedFromResult`.** After a dispatch tool returns,
  `ensureAttachedFromResult` re-parses the header from the result and binds/attaches
  (`plugins/board/src/hooks.js:440-480`, called at `:674`), then
  `admission.afterTool` binds the session and moves a completed foreground child
  to `review` (`plugins/board/src/admission/index.js:400-473`).
- **A foreground child that completes during the tool call never reaches the
  pending/auto-attach path.** `completedResult(event.result)` is true, so
  `hooks.js:695-700` skips `pendingAttach.set` and `autoAttachSession`; the
  child is only bound by the result path. If the result carries no parseable
  session id (`:688-689`) the child stays unattached.
- **A child that makes zero tool calls never attaches.** `deterministicAttach`
  only runs in `execute.before` on a tool call (`hooks.js:520`); there is no
  session-start attach. `taskForSessionID` skips already-bound sessions (`:277`).
- **The pending queue is lost on reload.** It is a module-level `Map`
  re-created on cache-busted admission import/reload
  (`plugins/board/src/admission/index.js:64`, reloaded via
  `plugins/board/src/hooks.js:586-589`, module load at `:216-222`).
- **Non-determinism.** Which child gets which pending entry depends on tool-call
  order across multiple children (FIFO), whether the child calls a tool before
  another sibling does, and whether the parent still holds process state. A
  foreground child and a background child follow different paths, and host
  reloads drop queued entries. Correctness depends on prompt text and timing
  rather than an explicit dispatch record.

## Target design

Keep `board_task_create` a pure task definition with no spawn side effect. The
new `board_task_dispatch` tool owns validation and spawn; the spawned child's
session is created first and attached before any prompt is executed, so binding
does not depend on prompt parsing, tool-call order, or the child's result.

- **Task definition stays pure.** `board_task_create` keeps only metadata and
  brief (`plugins/board/src/tools/tasks.js:101-180`). Any `computer` field belongs
  on the task definition (create input + task record), not on dispatch. Note:
  no `computer` field exists in the current plugin sources (checked by grep) — it
  is a proposed addition (see Open items).
- **`board_task_dispatch` owns spawn.** Steps:
  1. Validate the task is `ready`, deps are `done`, and the caller's
     `max_workers` subtree slot is free (`board.md` task rules:
     `plugins/board/src/tasks/index.js:446-482`, `:505-522`).
  2. Claim/prepare the worktree (same `tasks.admit`/`tasks.claim` semantics as
     admission, `plugins/board/src/admission/index.js:258`, `:316`).
  3. Create the child session with `parentID = caller`, `agent`, `title`,
     `model` (`ctx.session.create`). No `location` is passed: manually verified
     in the live API test (task t-mydi598n-9915) that a session created with
     `parentID` and a different `location` inherits the server cwd; `session.move`
     then relocates it to the worktree (step 4).
  4. Attach **before** prompting: bind task, move session into worktree
     (`session.move`), apply `session.update` permissions, mark attached, post
     ACK — reuse `autoAttachSession`
     (`plugins/board/src/host/binding.js:111-206`).
  5. Invoke the built-in `subagent` tool on that **existing** `sessionID` with the
     prompt, so the native SubagentJob / background-result machinery is used.
  6. Return `{ task_id, worktree, sessionID, status }`.

Deterministic because the mapping task ↔ sessionID is passed explicitly through
the tool call instead of inferred from the prompt text and the child's first
tool call.

### Sequence

```mermaid
sequenceDiagram
  participant Parent as Parent session (router)
  participant Tool as board_task_dispatch
  participant Board as Board store
  participant Host as OpenCode host
  participant Sub as subagent tool
  participant Child as Child session

  Parent->>Tool: dispatch(task_id, prompt, agent?, model?)
  Tool->>Board: validate ready/deps/slot; admit + claim worktree
  Tool->>Host: ctx.session.create({parentID, agent, title, model})
  Host-->>Tool: sessionID
  Tool->>Board: bindSession + attach (via autoAttachSession)
  Tool->>Host: session.move({sessionID, directory})
  Tool->>Host: session.update({sessionID, permissions})
  Tool->>Board: postAutoAck
  Tool->>Sub: subagent.execute({agent, prompt, sessionID}, context)
  Sub->>Child: run prompt in existing session
  Sub-->>Tool: {sessionID, status: "running"}
  Child-->>Parent: <background-result kind="subagent"> on idle
  Tool-->>Parent: {task_id, worktree, sessionID, status}
```

### Pseudocode

```js
// board_task_dispatch (implemented shape; plugins/board/src/tools/tasks.js:350-515)
async function dispatch({ task_id, prompt, agent, model }, context) {
  const root = resolveRootFor(context.sessionID);
  const check = validateReadyDepsSlots(root, task_id, context.sessionID); // tasks rules
  if (!check.ok) return refuse(check.reason);
  const { task, worktree } = await admitAndClaim(root, task_id, context.sessionID);
  const created = await ctx.session.create({
    parentID: context.sessionID,
    agent: agent || task.agent || "worker",
    title: task.title,
    model, // optional; host default when omitted
  });
  const sessionID = created.id || (created.data && created.data.id);
  await autoAttachSession({ ctx, store, tasks, liveness, config }, {
    root, taskId: task_id, sessionID, postAck: true,
  }); // bind + move + permissions + attach + ACK
  const subagent = ctx.tool.list().find((t) => t.name === "subagent");
  const res = await subagent.execute(
    { agent: agent || task.agent || "worker", description: task.title, prompt, sessionID },
    { sessionID: context.sessionID, progress: async (e) => liveness.note(sessionID, e) },
  );
  return { task_id, worktree: worktree.path, sessionID, status: (res && res.metadata && res.metadata.status) || "running" };
}
```

## Verified plugin mechanics

Sources: `/tmp/opencode/spike-dispatch/**`, `/tmp/opencode/bridge-trigger/{RESULT.md,result-*.json}`,
`/tmp/opencode/bridge-inject/REPORT.md`. Date 2027-01-01.

| Mechanic | Verified status | Evidence |
|---|---|---|
| Route b: `ctx.tool.list().find(t => t.name === "subagent").execute(input, context)` | PASS | `spike-dispatch/result-b-1798839384108.json`, `plugin.log` `route b found`/`route b result`; `bridge-trigger/RESULT.md` |
| Route a: `context.tool.call("subagent", input)` returns Effect v4; needs `Effect.runPromise` | PASS | `spike-dispatch/result-a-1798839405470.json`; `plugin.log` `rawRet inspect {_id:'Effect',op:'WithFiber',...}`, `route a Effect run keys ... runPromiseType:"function"`; raw await returns `{}` (`rawRetKeys:["~effect/Effect/args"]`) and does nothing |
| Fabricated external context requires exactly `{sessionID, progress: async fn}` | PASS | `bridge-trigger/result-progress.json` (child created, `invoke.ok=true`, `PROGRESS {...status:"running"}`), `plugin.log` |
| Minimal `{sessionID}` fails with TypeError | FAIL (as expected) | `bridge-trigger/result-minimal.json`: `TypeError: s.progress is not a function. (In 's.progress(d)', 's.progress' is undefined)` |
| Extra fields (`signal`, `agent`, `agent2`, `full`) not required | PASS/unnecessary | `bridge-trigger/matrix-*.json`, `RESULT.md` matrix |
| `session.create` fields `parentID`, `agent`, `title`, `model` | PASS (parent/agent/title; model in bridge-inject) | `bridge-trigger/result-child.json` (`parentID`, `agent:"general"`, `title:"bridge-child-progress"`); `bridge-inject/REPORT.md:40` (`model:{providerID:"mock",id:"spike"}`); missing `model.id` rejected (`REPORT.md:41`) |
| `location` ignored when `parentID` set | PARTIAL — verified in manual live API test (task t-mydi598n-9915), not in isolated spike logs | a session created with `parentID` and a different `location` inherited the server cwd; no isolated spike passes `location` at create time (`result-child.json` `location.directory`) |
| `session.move` works and emits location switch | PARTIAL — move works; event emission not captured | `bridge-inject/REPORT.md:43` (moved to `cwd2` and back, location changes, id/parent/messages preserved); `opencode.strings` defines `Session.Message.LocationSwitched` (`type:"location-switched"`), no captured event log |
| Permissions via `session.update` | PARTIAL — method exists and is used by board; permission effect not re-tested live in these spikes | runtime `ctx.session.update` source in `bridge-inject/plugin.log:5,71`; board calls `session.update({sessionID, permissions})` at `plugins/board/src/host/binding.js:164`, `:259` |
| Built-in `subagent` path registers native SubagentJob / `<background-result>`; direct `session.create` + prompt does not | PASS | `bridge-trigger/result-job-running.json`, `result-anchor-messages.json`, `result-child-messages.json`; contrast `bridge-inject/REPORT.md` (plugin prompt/create child gave no subagent job) |
| Child runs prompt and replies | PASS | `bridge-trigger/result-child-messages.json`: assistant `content:[{"type":"text","text":"pong"}]`, `finish:"stop"` |

### Final verified run (child IDs)

- `spike-dispatch` route a: child `ses_d2cd0f46fffeErKarJmVcqnR9S`, parent
  `ses_d2cd0f4d9ffeBMHY6YSPS2a6eY` (`result-a-1798839405470.json`).
- `spike-dispatch` route b: child `ses_d2cd147e8fferOn9aow7WXNeEE`, parent
  `ses_d2cd14888ffe5cD2gDHQd83WqW` (`result-b-1798839384108.json`).
- `bridge-trigger` final clean run: anchor `ses_remoteanchor0000000000002`,
  child `ses_d2cb967c3ffeeYoNxOJgfdy5XI`. Job visible while running:
  `GET /api/experimental/job?sessionID=ses_remoteanchor0000000000002&descendants=true`
  returned `{kind:"subagent", id/childSessionID:"ses_d2cb967c3ffeeYoNxOJgfdy5XI",
  sessionID:"ses_remoteanchor0000000000002", status:"running", agent:"General",
  description:"bridge-trigger"}` (`result-job-running.json`); after completion
  returns `[]` (`result-job-after.json`). Parent received synthetic
  `<background-result kind="subagent" sessionID="ses_d2cb967c3ffeeYoNxOJgfdy5XI" state="completed" description="bridge-trigger">\npong\n</background-result>`
  (`result-anchor-messages.json`). Child replied `pong`
  (`result-child-messages.json`).
- `bridge-trigger` minimal failure: child `ses_d2cb97f01ffeWtLCdAHHNyjClk`
  (`result-minimal.json`).

**Open (observed indirectly, not re-verified live):** TUI/desktop rendering of a
dispatch-created child was not directly observed; source rules are `parentID` +
`agent` + running job. Child board context after attach/move is expected through
the `context` hook (`plugins/board/src/hooks.js:857-897`) but was not re-verified
in these spikes.

## Migration

Retire the header-token path and the in-memory pending queue; keep
`board_task_attach` for external dispatchers.

- **Retire header-token admission + `pendingDispatch`.** Remove the prompt-header
  requirement in `admission.beforeTool` (`plugins/board/src/admission/index.js:205-214`),
  the `DISPATCH_LINE` sniffing (`hooks.js:52-74`, `admission/index.js:128-147`),
  the pending queue (`admission/index.js:64-107`, `:395`), `deterministicAttach`
  (`hooks.js:273-319`), `ensureAttachedFromResult` (`hooks.js:440-480`), and the
  `pendingAttach` map/auto-attach branch (`hooks.js:234`, `:556-567`, `:695-715`).
- **Keep `board_task_attach` fallback.** Continue to accept an explicit
  `{task_id}` attach from external dispatchers; or deprecate it once all
  dispatchers use `board_task_dispatch`. It calls `autoAttachSession`
  (`plugins/board/src/tools/tasks.js:238`, `:297`), which already does the full
  bind/move/permission/attach/ACK path.
- **Files likely touched:** `plugins/board/src/tools/tasks.js` (new dispatch tool
  + task `computer` field), `plugins/board/src/roles.js` (allowlist),
  `plugins/board/src/tasks/index.js` (ready/deps/slot validation reuse),
  `plugins/board/src/admission/index.js` (remove header path),
  `plugins/board/src/hooks.js` (remove pending/auto-attach), `plugins/board/docs/TOOLS.md`
  and `HOOKS.md`, `docs/swarm.md`.
- **Brief contract:** a dispatched task brief no longer needs to embed a header
  line; the tool passes task identity explicitly.
- **Tool docs / README / doc pointer:** add `board_task_dispatch` to the tool
  table and link this document from `docs/board.md` and `TOOLS.md`.

## Open items

Unverified items remaining after the first dispatch slice:

- `location` ignored when `parentID` is set — verified in the manual live API
  test (task t-mydi598n-9915: parentID + different location inherited server
  cwd), not re-captured in the isolated spike logs.
- `session.move` event emission (`location-switched`) — method works, event not
  captured; confirm listeners/UI update.
- `session.update` permission application after move — method exists and is used
  by board code; effect not re-verified live in the dispatch spikes.
- TUI/desktop rendering of a dispatch-created child (expect `parentID` + `agent` +
  running job); not directly observed.
- Child board context after attach/move via the `context` hook; expected but not
  re-verified.
- `computer` field does not exist on the task record or create input today
  (grep found none); design must define it and its validation.
- Confirm behavior when the parent session cancels/interrupts a dispatched child
  and how `board_task_resume`/`board_task_cancel` interact with the native job.

Implementation checklist (ordered slices; no production changes in this doc):

1. **Task field.** Add `computer` to task definition/create input; acceptance:
   new unit test asserts create persists it and dispatch does not accept it.
2. **Validation + dispatch tool.** Add `board_task_dispatch` using existing
   ready/deps/slot checks + `admit`/`claim` + `create`/attach-before-prompt.
   Acceptance: unit test with fake `ctx` asserts order (create → bind/move/
   update → subagent.execute on existing sessionID).
3. **Isolated-server spike replication.** In an isolated `opencode serve` (mock
   provider, per `/tmp/opencode/bridge-trigger/start.sh`) verify: job visible in
   `/api/experimental/job?descendants=true`, parent gets `<background-result
   kind="subagent">`, child replies, `session.move` event captured. Acceptance:
   matrix all PASS with captured JSON.
4. **Remove header path.** Delete header admission + pending queue +
   `deterministicAttach`/`ensureAttachedFromResult`; keep `board_task_attach`.
   Acceptance: existing board tests updated; no references to `pendingDispatch`
   or `DISPATCH_LINE` in `plugins/board/src`.
5. **Docs.** Update `TOOLS.md`, `HOOKS.md`, `swarm.md`, `board.md` pointer.

## Evidence

Paths, commands, counts, date 2027-01-01. No secrets/passwords included.

- `plugins/board/src/hooks.js` (979 lines), `plugins/board/src/admission/index.js`
  (476 lines), `plugins/board/src/host/binding.js` (317 lines),
  `plugins/board/src/ids.js`, `plugins/board/src/tools/tasks.js` — read in full.
- `/tmp/opencode/spike-dispatch/result-a-1798839405470.json`,
  `result-b-1798839384108.json`, `plugin.log`, `cfg/opencode/plugins/spike/index.js`.
- `/tmp/opencode/bridge-trigger/RESULT.md`, `result-child.json`,
  `result-child-messages.json`, `result-anchor-messages.json`,
  `result-job-running.json`, `result-job-after.json`, `result-minimal.json`,
  `cfg/opencode/plugins/trigger/index.js`.
- `/tmp/opencode/bridge-inject/REPORT.md` (156 lines), `plugin.log`, `action.log`.
- Evidence JSONs inspected: 2 spike-dispatch result files (`result-a-*`,
  `result-b-*`), 8 bridge-trigger `result-*.json` / `matrix-*.json` files;
  `bridge-trigger/RESULT.md` matrix records minimal-context FAIL and the rest
  PASS.
