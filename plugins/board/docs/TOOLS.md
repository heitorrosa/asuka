# Tools

The plugin registers 18 tools, in the order below, through
`ctx.tool.transform` → `registerTools` (`src/tools/index.js`). `src/tools.js` is
only a barrel. Every tool is a normal OpenCode tool: it returns a value the
model sees, or returns an error object with `{ error: ... }`; it never throws for
validation failures.

Common behavior:

- **No rate limit.** `board_post` has no token bucket or cooldown. Direct
  `ASK`/`HOLD`/`VETO` wakes the resolved target once through the serialized
  per-recipient queue (identical queued bodies coalesce) with `delivery: "steer"`
  for `ASK` only and `delivery: "queue"` for `HOLD`/`VETO`, so only an `ASK`
  interrupts a busy worker at the next model call while `HOLD`/`VETO` wait for
  idle. The tool returns the truthful wake receipt
  (`sent`, `wake-failed`, or `unbound`). Recipients
  must be `main`, `ALL`, a known task id, a board participant, or a session
  bound to the same root.
- **Root resolution.** Most tools resolve the caller's root from `bind.json`,
  the in-memory `rootCache`, `OPENCODE_BOARD_ROOT`, then by walking the session
  `parentID` chain (max 16). An unbound session with no derivable root is
  refused.
- **Authorization.** The bound-role matrix (`src/roles.js:13-47`) grants the
  whole surface only to `conductor` (the board root / main session):
  `board_reset`, `board_task_resume`, `board_task_cancel` and `board_merge`
  are conductor-only there, with additional `isCallerAuthorized` checks.
  `board_goal_set` and `board_goal_amend` are main-only
  (`senderOf(root, sessionID) === "main"`, `conductor` in `src/roles.js`).
  `board_verdict` allows the root/main session, a reviewer seated on the task,
  or main as a fallback when review is `requested` and no reviewer is seated;
  a task's own worker is refused (`src/tools/tasks.js:465-496`). Other tools
  are available per the bound role: `reviewer` gets reads plus `board_verdict`
  and no `board_post`, `worker` gets reads plus `board_post` and
  `board_task_attach`, and `unbound` gets reads plus the two attach bootstraps
  (`src/roles.js:33-47`, `src/hooks.js:570-579`).
- **Advisory goal footer.** `goalNudgeText({ goal, tool, input, status })` in
  `src/gates/goal-nudge.js` appends `[board] GOAL SUGGESTED` to `execute.after`
  footers after deployable board actions (`board_task_create` with `agent`
  defaulting to `"worker"`, or `board_merge`) unless `goal.expanded === true`
  and `goal.version > 0`. It never blocks or refuses a tool.
- **Header.** Worker posts must begin with the session's `[task;wt]` header.
- **Board text is untrusted.** `HOLD` and `VETO` are advisory; no tool is
  resumed or approved by a message.

The two **fallback** tools are `board_attach` and `board_task_attach`. They
exist to recover from a missed automatic attach; the primary path is automatic
(via dispatch + `pendingAttach`). Use them only when a tool reports
`NOT ATTACHED`. For a board task, `board_task_dispatch` is the deterministic
dispatch path (validates, creates the child session, attaches before any
prompt, then starts `subagent`); direct `subagent` calls keep the legacy
header-token admission path.

---

## board_attach — FALLBACK

Attach the calling session to a board root and register it as a participant.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `root` | yes | string | Non-empty, sanitized; must not sanitize to `default`. |

- **Returns:** `{ ok: true, root, board }`.
- **Side effects:** writes `bind.json` (`bind[sessionID] = root`), primes
  `rootCache`, adds the caller to `participants`, returns the board.
- **Who:** router/main session normally; use only when automatic binding did
  not happen.
- **Failure:** empty or reserved root is rejected.

This is the legacy/fallback join. The normal path is `board_task_create` +
dispatch, which binds automatically.

---

## board_post

Append a message to the board.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `to` | yes | string | `main`, `ALL`, a participant session id, or a task id. |
| `type` | yes | string | One of `INFO`, `ASK`, `RESULT`, `HOLD`, `VETO`. |
| `body` | yes | string | Trimmed, non-empty. |
| `reply_to` | no | string | Message id being replied to. |
| `task_id` | no | string | Task id to associate/resolve. |

- **Returns:** the stored message receipt. Receipt text:
  `Stored. Only a direct ASK/HOLD/VETO wakes its target; never resumes or
  approves any agent.`
- **Side effects:**
  - dedupes by `sessionID | messageID | sha256(to,type,body,reply_to,task_id)[:16]`;
    an exact retry returns the stored receipt, while distinct posts sharing
    `sessionID` + `messageID` are accepted;
  - refuses self-posts;
  - recipient must be a participant unless `main`/`ALL`;
  - worker posts must start with the header;
  - resolves a task-id target to its session (needs `session_id`, else error);
  - a `RESULT` moves the task to `review`;
  - a direct `ASK`/`HOLD`/`VETO` (not `main`/`ALL`) wakes the target;
  - bumps task metrics (`msgs`, `last_post_at`).
- **Who:** any bound participant.
- **Failure:** invalid type/body, unknown recipient, self-post.

---

## board_read

Read messages after a cursor.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `since` | no | string | Cursor message id; omit to start from the oldest. |
| `limit` | no | number | 1–50; default 20. |

- **Returns:** `{ messages, cursor, hasMore, participants, participant_count,
  participants_truncated, tasks, task_count, tasks_truncated }`.
- **Side effects:** none (read-only).
- **Who:** any bound participant.
- **Limits:** `limit` is clamped to 1–50 (default 20); message bodies are
  returned intact with no content caps. `participants` and `tasks` are each
  capped at 50 entries; `*_count` and `*_truncated` report the full totals.

---

## board_reset

Reset the board to empty, keeping the root.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `revision` | yes | number | Must equal `next_seq - 1` (optimistic concurrency). |

- **Returns:** reset board info.
- **Side effects:** clears messages/participants/dedupe, resets counters and
  `rootCache`.
- **Who:** main/root only (`isCallerAuthorized`).
- **Failure:** stale `revision` → `Stale revision: expected ...` error.

---

## board_goal_set

Set the board Goal Headline and goal expansion fields.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `headline` | yes | string | Goal headline, trimmed and non-empty. |
| `constraints` | no | string[] | Up to 12 items, trimmed to ≤200 chars each, exact duplicates removed. |
| `source_prompt` | no | string | Raw user prompt preserved verbatim, prefix capped at 4000 chars (`GOAL_MAX_SOURCE_PROMPT_CHARS`). |
| `expanded` | no | boolean | Default `false`; `true` requires a non-empty `source_prompt`. |
| `expansion` | no | object | `{architecture, non_goals, open_gaps}`; each field is normalized like `constraints` (`GOAL_MAX_EXPANSION_ITEMS = 12`, `GOAL_MAX_EXPANSION_CHARS = 200`). |
| `expected_version` | no | number | Must equal current `goal.version`, else stale-version error. |

- **Returns:** `{ ok: true, goal }` with `board.goal = {version, headline, constraints, updated_at, source_prompt, expanded, expansion}`.
- **Side effects:** replaces headline, constraints and expansion fields, increments `goal.version` monotonically. The frozen Goal Headline renders only the exact headline and ≤12 exact constraints, byte-stable per `goal.version`.
- **Who:** main/root only (`senderOf(root, sessionID) === "main"`).
- **Failure:** non-main caller, empty `headline`, `expanded: true` without `source_prompt`, stale `expected_version`.

---

## board_goal_amend

Append one capped constraint to the board goal.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `constraint` | yes | string | One constraint, trimmed to ≤200 chars, non-empty. |
| `expected_version` | no | number | Must equal current `goal.version`, else stale-version error. |

- **Returns:** `{ ok: true, goal }`.
- **Side effects:** appends the constraint unless already present, caps at 12, increments `goal.version`; preserves `source_prompt`, `expanded` and `expansion` unchanged.
- **Who:** main/root only (`senderOf(root, sessionID) === "main"`).
- **Failure:** non-main caller, empty `constraint`, stale `expected_version`.

---

## board_task_create

Create a task, write its brief, and pre-create its worktree.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `title` | yes | string | One-line task title. |
| `deps` | no | string[] | Task ids that must be `done` first. |
| `brief` | no | string | Brief path (relative or absolute rules apply). |
| `brief_text` | no | string | ≤16384 chars; written to `briefs/<root>/<task>.md`. |
| `agent` | no | string | Worker agent (default `worker`). |
| `max_attempts` | no | number | Overrides config per task. |
| `files_touched` | no | string[] | Declared write scope. |
| `workspace` | no | string | `git`, `read`, `direct`, or `shadow`. |
| `shell` | no | boolean | Allow shell in the worker. |
| `parent_task_id` | no | string | Parent for a reviewer task (metadata only). |
| `review_mode` | no | string | `self` or `subagent`. |

- **Returns:** `{ task_id, worktree_id, header, status, brief, workspace }`.
  The header is `[<task-id>;wt-<task-id>]` and is deterministic.
- **Side effects:** writes the brief file, creates the task record (`ready`
  unless deps are incomplete, then `queued`), claims/pre-creates the worktree.
- **Who:** router/main (any bound participant that can create tasks).
- **Failure:** invalid title, absolute or traversal brief path, unknown
  workspace; only the fields above are accepted
  (`src/tools/tasks.js:108-149`, `test/tasks.test.js:155-172`).

---

## board_task_claim

Claim a ready task for the calling session.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Task to claim. |

- **Returns:** claim result including worktree.
- **Side effects:** resolves the canonical basis, claims the task, pre-creates
  the worktree; read/direct borrow the canonical checkout (`owned:false`);
  shadow creates a shadow worktree; otherwise a git worktree.
- **Who:** a worker that was dispatched without automatic attach, or a main
  session claiming directly.
- **Failure:** task not ready, wrong header, worktree error.

---

## board_task_attach — FALLBACK

Attach to an already-created task using its header.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `header` | yes | string | `[<task-id>;wt-<task-id>]`. |

- **Returns:** `{ task_id, worktree_id, worktree, workspace, brief, status,
  protocol }`.
- **Side effects:** `autoAttachSession` — validates header, no-ops if already
  attached to this session, refuses stealing another session, claims the
  worktree, moves the session (git/shadow), applies permissions, attaches, seeds
  liveness, writes bind, posts one deduped ACK.
- **Who:** a worker whose session returned `NOT ATTACHED` on its first tool.
- **Failure:** header mismatch, task missing, already bound to another session.

Use only as the recovery path. The primary attach is automatic through the
`subagent` admission/after hooks, or through `board_task_dispatch`.

---

## board_task_dispatch

Deterministically dispatch a ready task: validate, create the child session,
attach it before any prompt, then start `subagent` on that session.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Ready task id from `board_task_create`. |
| `prompt` | yes | string | Prompt for the child session (header on first line). |
| `agent` | no | string | Override `task.agent` / `config.worker_agent`. |
| `model` | no | object or string | Passed through to `session.create` (`{providerID, id}`). |
| `description` | no | string | Subagent job description (default task title). |

- **Returns:** `{ ok: true, task_id, worktree_id, header, worktree, workspace,
  brief, sessionID, agent, status, model? }`.
- **Side effects:** admits the task, creates the child session (`parentID` =
  caller), claims the worktree, moves the session (git/shadow), applies
  permissions, attaches, seeds liveness, writes bind, posts one deduped ACK,
  then calls `subagent.execute` with the child `sessionID`.
- **Who:** conductor/main only (`src/roles.js`); worker, reviewer and unbound
  are denied.
- **Failure:** unknown task, not `ready`, deps undone, caller worker slots
  full, task already bound to another session, no `subagent` tool, or
  `session.create`/attach failure (no `subagent` call; error keeps
  `sessionID`).

---

## board_task_list

List tasks, optionally filtered.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `status` | no | string | Filter by status. |
| `agent` | no | string | Filter by agent. |
| `task_id` | no | string | Single task. |
| `tree` | no | boolean | Render parent/child tree. |

- **Returns:** a formatted table (or tree). Read-only.
- **Who:** main and bound participants.

---

## board_task_metrics

Per-task or board-wide metrics.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | no | string | Omit for board metrics. |
| `format` | no | string | `json` (default) or `table`. |

- **Returns:** task metrics or `boardMetrics` object
  (`total`, `by_status`, `by_agent`, `queue/ready/running/stalled/waiting/
  blocked/review/done/failed`, `unacked_asks`, `total_stall_flags`, `msgs`,
  `free_slots`).
- **Side effects:** none.

---

## board_task_resume

Re-queue a stuck task.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Task to resume. |
| `note` | no | string | Optional note for the new attempt. |

- **Returns:** updated task.
- **Side effects:** task must be `stalled`, `failed`, `waiting`, `blocked`,
  `review`, or `cancelled`; moves to `ready`, increments `attempts`, clears
  `session_id` (`src/tools/tasks.js:354-384`).
- **Who:** main only.
- **Failure:** wrong status or unauthorized.

---

## board_task_cancel

Cancel a task and interrupt its session.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Task to cancel. |
| `reason` | yes | string | Why the task is being cancelled. |

- **Returns:** updated task.
- **Side effects:** interrupts the bound session (`ctx.session.interrupt({
  resume:false })`), moves the task to `cancelled`.
- **Who:** main only.

---

## board_worktree_remove

Remove a task's worktree.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Owning task. |
| `force` | no | boolean | Force removal (discard changes). |

- **Returns:** removal result.
- **Side effects:** `worktrees.remove`; marks the task worktree `removed`,
  `owned:false`.
- **Who:** main.
- **Caution:** `force` discards uncommitted work.

---

## board_merge

Merge a `done` task's committed worktree change into a target checkout.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Task whose worktree is merged. |
| `target` | no | string | Checkout to merge into; defaults to `config.canonical_dir`, then `config.checkout`, then `process.cwd()`. |

- **Returns:** `{ ok: true, task_id, target, head, task }` on success.
- **Side effects:** merges the task worktree's `HEAD` into the target. A shared
  history uses `git merge --no-ff`; a separate object store (shadow) travels as
  a `base..HEAD` patch applied with `--3way` and committed. Aborts on conflict
  and leaves the target untouched.
- **Who:** an authorized caller (`isCallerAuthorized`), same check as
  `board_reset`. The tool description and error text say "main only".
- **Failure:** task not `done`, no worktree, target not a git checkout, target
  has uncommitted changes, or a merge conflict (the conflicting paths are
  named).

---

## board_verdict

Record the router's verdict on a reviewed task.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `task_id` | yes | string | Task under review. |
| `verdict` | yes | string | `done` or `rework`. |
| `evidence` | yes | string | What was verified (command + output). |

- **Returns:** updated task.
- **Side effects:** `done` → status `done` and `promoteReady` dependents;
  `rework` → status `ready`, `attempts + 1`, clears `session_id`, records
  `last_verdict`. The task leaves `review`, so the review gate's derived debt
  clears.
- **Who:** the tool description states main or the task's seated reviewer on
  `review_state` (main fallback when no reviewer is seated)
  (`src/tools/tasks.js:443`). Enforcement allows the root/main session, a
  reviewer seated on the task (`reviewer_session_id` / `reviewer_session_ids`),
  or main as a fallback when `review_state` is `requested` and no reviewer is
  seated; a task's own worker is always refused. A non-main caller may only
  verdict when the review is `active` (or `requested` in `self` mode / the main
  fallback) (`src/tools/tasks.js:465-496`).
- **Failure:** unauthorized caller, unknown verdict, task not in `review`, or
  no verdict due for the current `review_state`.

---

## board_digest

Print a quick board overview.

No fields.

- **Returns:** text with `BOARD ROOT`, ready, running, mine/perCaller (vs
  `max_workers`), free slots, stalled, and queue/running/review counts.
- **Side effects:** none. Read-only.
- **Who:** any bound participant; useful before claiming or resuming.

---

## Tool → owner summary

| Tool | Mutates | Main-only |
| --- | --- | --- |
| `board_attach` | bind, participants | no |
| `board_post` | board, task metrics | no |
| `board_read` | — | no |
| `board_reset` | board | **yes** |
| `board_goal_set` | `board.goal` | **yes** |
| `board_goal_amend` | `board.goal` | **yes** |
| `board_task_create` | tasks, worktree, brief | no |
| `board_task_claim` | tasks, worktree | no |
| `board_task_attach` | tasks, bind, permissions | no |
| `board_task_dispatch` | tasks, session, bind, permissions | **yes** (conductor) |
| `board_task_list` | — | no |
| `board_task_metrics` | — | no |
| `board_task_resume` | tasks | **yes** |
| `board_task_cancel` | tasks, session | **yes** |
| `board_worktree_remove` | worktree | main |
| `board_merge` | target checkout | authorized |
| `board_verdict` | tasks | conditional (root, seated reviewer, or fallback) |
| `board_digest` | — | no |
