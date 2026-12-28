# Context Cost and Output Bloat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate false free-slot reporting, zeroed token metrics, unbounded `board_read` wrappers, ±156-char system-prompt toggles, 53-GET/3s GUI polling, and duplicate/orphan dispatch admission, without breaking lossless message reads or the stable system prefix.

**Architecture:** Four disjoint implementation lanes over `plugins/board/` and `plugins/gui/`: L1 reporting (read-only tools + metrics + status-gate cadence), L2 prefix freeze (board footer stability, plus a gated follow-up for memo), L3 GUI polling/snapshot (cache-status + board panel + RPC projection), L4 admission idempotency (task create/claim/admit/binding ACK). No lane owns a file another lane edits. One deferred memo lane is held behind a main decision (`m02139`). `references/` is immutable; no new deps.

**Tech Stack:** TypeScript/JavaScript OpenCode plugins, Node built-in `node --test`, Python stdlib `scripts/check-doc-changes.py`, `git` for worktree commits; no new packages.

**Spec:** `docs/superpowers/specs/2026-12-28-context-cost-and-output-bloat-design.md`

**Planner evidence:** `msg-210-a834f4` (P1), `msg-213-9e8c36` (P2), `msg-212-c3a1d8` (P3) on board root `ses_d4a019038ffebQk0ow5q2ZHfPo`.

## Global Constraints

- Keep `board_read` message bodies lossless for the requested `limit`: `plugins/board/docs/TOOLS.md:93-106` (`Limits: none`) and `plugins/board/test/tools.test.js:509-525` (20k body intact). Only the `participants`/`tasks` wrapper and cursor lookup may be bounded.
- Render callbacks stay synchronous; no `*Async` inside `render`. GUI target contract `1.22` (1.23 reference) until the host delta is verified.
- Change-gated `set()` must still call `signal.Fire()` when state actually changes, or UI freezes; cancel handles must also guard in-flight refresh after `Disposing`.
- Live metrics merge must normalize nested `cache.read`/`cache.write` to `cache_read`/`cache_write` and must not double-count against `.tasks.json`.
- No edits to `plugins/opencode-memo/**` or `plugins/vision/**` without a main decision on `m02139`; `stableSystemAnchor:true` is inert in ACP/plugin mode and is not a fix.
- No code edits in this spec/plan lane; acceptance here is `python3 scripts/check-doc-changes.py` exit 0, both docs present, no other files modified.

## Disjoint lane ownership matrix

| Lane | Owned source files | Owned tests / docs | Does not touch |
| --- | --- | --- | --- |
| L1 reporting | `plugins/board/src/tools/digest.js`, `plugins/board/src/tools/board.js`, `plugins/board/src/tools/metrics.js`, `plugins/board/src/metrics.js`, `plugins/board/src/gates/status-gate.js` | `plugins/board/test/nesting.test.js`, `plugins/board/test/digest-stalls.test.js`, `plugins/board/test/tools.test.js`, `plugins/board/test/unread.test.js`, `plugins/board/test/metrics.test.js`, `plugins/board/test/status-gate.test.js`, `plugins/board/docs/TOOLS.md` | `plugins/board/src/hooks.js`, `plugins/board/src/tasks/index.js`, `plugins/board/src/host/binding.js` |
| L2 prefix freeze | `plugins/board/src/hooks.js` (`bufferFooter`/`flushFooters` and footer call sites only) | `plugins/board/test/system-block.test.js` | `plugins/board/src/gates/status-gate.js`, `plugins/board/src/tools/*`, `plugins/opencode-memo/**`, `plugins/vision/**` |
| L3 GUI polling/snapshot | `plugins/gui/src/cache-status.ts`, `plugins/gui/src/board-panel.ts`, `plugins/gui/src/index.ts`, `plugins/gui/src/rpc.ts`, `plugins/gui/gui/plugin.toml`, `plugins/gui/package.json` (dead deps only) | `plugins/gui/test/window-v2.test.mjs` | `plugins/board/**`, `opencode.json`, `acp.jsonc` |
| L4 admission idempotency | `plugins/board/src/tasks/index.js`, `plugins/board/src/admission/index.js`, `plugins/board/src/tools/tasks.js`, `plugins/board/src/host/binding.js` | `plugins/board/test/admission.test.js`, `plugins/board/test/tasks.test.js`, `plugins/board/test/worktree-key.test.js`, `plugins/board/test/hooks.test.js` | `plugins/board/src/hooks.js`, `plugins/board/src/tools/digest.js`, `plugins/board/src/gates/status-gate.js` |
| Deferred (gated) | `plugins/opencode-memo/hooks.js`, `plugins/opencode-memo/index.js` | new memo toggle assertion (no ±156 in `bili.log`) | Held until main approves `m02139` |

## Interfaces

- **L1 consumes:** `TaskService.runningCountTree(state, callerSessionId)` (`plugins/board/src/tasks/index.js:482-506`), `boardDigestTool(deps, config)` (`plugins/board/src/tools/digest.js:7`), `boardReadTool(deps)` (`plugins/board/src/tools/board.js:307`), `taskMetricsTool(deps, config)` (`plugins/board/src/tools/metrics.js:11`), `createStatusGate` (`plugins/board/src/gates/status-gate.js:27`). **Produces:** digest `mine`/`free slots` equal to subtree count; bounded wrapper `{messages, cursor, hasMore, participants, tasks}` with lossless `messages`; non-zero merged task/board metrics; one STATUS nudge per cadence.
- **L2 consumes:** `bufferFooter(sessionID, line)`, `flushFooters(sessionID, system)` (`plugins/board/src/hooks.js:148-172`), callers at `:740`, `:758`, `:779`, `:810`, `:834`, `:850`, append to `event.system` at `:893`; `frozenGoalText` at `:330-349`. **Produces:** byte-identical `event.system` across consecutive renders when board state is unchanged.
- **L3 consumes:** `WindowContext.AddSlot`/`AddPanel`/`CreateSignal`/`Disposing`, `task.delay(seconds, callback) → {cancel()}`, `view.Memo(key, version, build)`, `Server.RequestAsync("GET", path)`, `RpcAsync("gui","snapshot",{sessionID})`, `readBoardSnapshot(sessionID)` (`plugins/gui/src/index.ts:32-52`), `Board` RPC (`plugins/gui/src/rpc.ts:3-43`). **Produces:** change-gated signal, cancelled timers and guarded in-flight refresh, bounded GET count with no transcript refetch, projected snapshot fields.
- **L4 consumes:** `TaskService.create` (`:150-264`), `claim` (`:312-383`), `admit` (`:418-455`), `runningCountTree` (`:482-506`), `createAdmission({ctx,store,tasks,config,wake,digestCache}) → {beforeTool,afterTool,setPending,...}`, `ELOCKED` retry (`plugins/board/src/admission/index.js:205-219`), `postAutoAck` (`plugins/board/src/host/binding.js:282-319`). **Produces:** idempotent create/claim keyed by header/`worktree_key`, duplicate-title guard on active tasks, exactly-one ACK per task+session.

## Review Focus

- **Reporting honesty:** digest `mine` must equal `runningCountTree(root, sessionID)` for nested dispatch; `plugins/board/test/nesting.test.js:62-84` currently asserts only direct children and must gain a nested-tree assertion.
- **Lossless read vs bounded wrapper:** `plugins/board/test/tools.test.js:509-525` 20k body must still pass while `participants`/`tasks` are projected/capped; cursor lookup must remain correct on a miss (`start = 0`) and on a hit.
- **Metrics provenance:** live `<root>.metrics/<taskId>.json` (`input`, `output`, `reasoning`, `cache.read`, `cache.write`) merged without double counting zeroed `.tasks.json` values; liveness escalation (`plugins/board/src/liveness/escalation.js:8-38`) must still read its own files unchanged.
- **Prefix stability:** no `event.system` churn from board footers (`plugins/opencode-memo/hooks.js:36-38` `REMIND_SEARCH` remains the separate ±156 toggle until the deferred gate).
- **GUI cost:** assert GET count per 3s tick and that `/session/{main}/message` is never requested; assert `cancel()` is called on `Disposing` and no `set()` after dispose.
- **Dispatch idempotency:** repeated follow-up header must never spawn a second session for the same task; title-only dedupe must not merge distinct tasks; `postAutoAck` must not suppress a legitimate ACK after message pruning.

---

### Task 1 (L1): Honest reporting — digest, metrics, board_read, status gate

**Files:** see L1 row of the ownership matrix.

- [ ] **Step 1: Align digest `mine` and `free slots` with subtree admission**

  In `plugins/board/src/tools/digest.js:24-41`, replace the direct `dispatched_by === me` filter at `:28-30` with `deps.tasks.runningCountTree(state, sessionID)` (same `state` from `deps.tasks.list(root, {})` ordering), so `:35` and `:37` report the exact count admission uses at `plugins/board/src/tasks/index.js:439`. Add a nested-tree assertion to `plugins/board/test/nesting.test.js` and update `plugins/board/test/digest-stalls.test.js` for the new `mine`/`free slots` values without changing the `stalls` contract.

- [ ] **Step 2: Merge live per-task metric files into `board_task_metrics`**

  In `plugins/board/src/tools/metrics.js:11-47` (and `plugins/board/src/metrics.js:35-134` only if a normalization helper is needed), read `<root>.metrics/<taskId>.json` for the single-task path (`:29`) and for each task in the board path (`:40`), normalizing `cache.read`/`cache.write` to `cache_read`/`cache_write` and preferring non-zero live token values over zeroed `task.metrics.tokens` (`plugins/board/src/tasks/rules.js:101`) without summing both. Update `plugins/board/test/metrics.test.js` with a fixture containing nested `cache.read`/`cache.write` and assert non-zero board totals.

- [ ] **Step 3: Bound the `board_read` wrapper and speed up cursor lookup**

  In `plugins/board/src/tools/board.js:307-367`, keep `messages: slice` untouched (lossless) but bound/project `participants` and `tasks` at `:351-363` (e.g. id/status projection, capped at 100 each) and replace the O(N) `findIndex` at `:329-332` with an indexed/binary cursor lookup by message `seq` with an id-scan fallback. Update `plugins/board/docs/TOOLS.md:105-106` to state the wrapper caps while retaining the no-body-cap guarantee, and update `plugins/board/test/tools.test.js` and `plugins/board/test/unread.test.js` (20k body intact, cursor correctness).

- [ ] **Step 4: Remove status-gate nudge churn**

  In `plugins/board/src/gates/status-gate.js:109-142`, suppress repeated `STATUS_NUDGE_TEXT` within one `cadence_repeat_ms=60000` window while preserving the STATUS-block protocol and `board_post`/`board_verdict` reset at `:117-123`. Update `plugins/board/test/status-gate.test.js` (cadence/reset rules unchanged).

- [ ] **Step 5: L1 verification**

  ```bash
  cd plugins/board && node --test test/*.test.js
  ```
  Baseline at HEAD: 333 tests, 328 pass, 0 fail, 5 skipped. Expected after L1: zero failures, skipped <= 5, all new digest/metrics/wrapper assertions pass.

---

### Task 2 (L2): Prefix freeze — stable board/system footers

**Files:** `plugins/board/src/hooks.js`, `plugins/board/test/system-block.test.js`.

- [ ] **Step 1: Eliminate one-shot `event.system` footer churn**

  In `plugins/board/src/hooks.js:146-172` (`bufferFooter`/`flushFooters`) and its callers at `:740`, `:758`, `:779`, `:810`, `:834`, `:850` appending at `:893`, make footer emission keyed and idempotent so repeated renders with unchanged board state emit identical `event.system` bytes (keep `frozenGoalText` at `:330-349` and the stable prefix defined in `plugins/board/docs/HOOKS.md:102-112` and `docs/ARCHITECTURE.md:17`). Do not move notices to the user channel.

- [ ] **Step 2: Assert system-byte stability**

  Add to `plugins/board/test/system-block.test.js` an assertion that two consecutive context renders with no state change produce byte-identical `event.system`. Run `cd plugins/board && node --test test/*.test.js` → zero failures.

- [ ] **Step 3: Confirm the config matrix is inert (read-only)**

  Verify no edit is needed to `opencode.json:4-8`, `:47-49`, `acp.jsonc:4-18`, or `~/.config/billion-context/billion-context.json:1-4`; `billion-context/docs/configuration.md:127` (`stableSystemAnchor` "plain-proxy lanes only") does not apply in ACP/plugin mode.

- [ ] **Step 4: Deferred memo gate — requires main decision on `m02139`**

  Only after explicit main approval, replace the one-shot `REMIND_SEARCH` path in `plugins/opencode-memo/hooks.js:36-38`, `:421-444` and `plugins/opencode-memo/index.js:84-87` with a stable/folded orientation block so the ±156-byte toggle disappears; verify no `65935→66091→65935` pattern in `/home/h/.local/state/billion-context/bili.log`. Without approval, leave this lane out and record the ±156 toggle as an open Edge-Case.

---

### Task 3 (L3): GUI polling and snapshot containment

**Files:** see L3 row of the ownership matrix.

- [ ] **Step 1: Verify the HTTP path prefix and contract delta**

  Confirm on the live host whether `Server.RequestAsync("GET", path)` prepends `/api` (`/home/h/.local/share/opencode/log/opencode.log:18728` shows `/api/session/...` paths) and resolve the contract `1.22` → `1.23` event names from `https://raw.githubusercontent.com/anomalyco/opencode/dev/packages/desktop/crates/opencode-plugin-spec/docs/api.md`. Do not guess: a wrong prefix silently breaks cache status.

- [ ] **Step 2: Cut `cache-status.ts` fan-out and add cancellation**

  In `plugins/gui/src/cache-status.ts:27-30`, compare computed summary against the previous value and call `signal?.Fire()` only on a real change. In `:80-104`, remove the full `/session/{main}/message` transcript fetch at `:88-93` (derive `reqHit` from `mainInfo`/last assistant usage already available, falling back to `sessionHit` at `:97-99`), cap child detail GETs (e.g. 10 instead of 50 at `:101`), and apply the verified `/api` prefix. In `:236-238`, `:250-255`, `:286-287`, store the `task.delay` handle and call `cancel()` on `Disposing`, plus an in-flight `disposed` guard after `await`.

- [ ] **Step 3: Bound and cancel the board snapshot**

  In `plugins/gui/src/board-panel.ts:3`, `:40-43`, `:426-428`, `:430-449`, `:510-511`, gate `set()` on a real state change, store and cancel the poll handle on dispose, and guard in-flight responses. In `plugins/gui/src/index.ts:32-52`, project `tasks`/`messages` to the fields the panel renders while preserving `goal_stale` (`:45-50`) and the five goal fields; align `plugins/gui/src/rpc.ts:3-43` output schema and `plugins/gui/gui/plugin.toml:5`, `:11-13` (remove unused `[[stores]]` if contract requires); drop dead `@opentui/solid`/`solid-js` from `plugins/gui/package.json` only if unused by build.

- [ ] **Step 4: L3 verification**

  Update `plugins/gui/test/window-v2.test.mjs:49-64`, `:183-241`, `:243-321` to call the stub's `cancel()` and assert GET count per tick, no transcript GET, and no `Fire()` on unchanged state. Run:

  ```bash
  node --test plugins/gui/test/*.test.mjs
  ```
  Baseline at HEAD: 3 tests, 3 pass, 0 fail, 0 skipped. Expected after L3: zero failures with the new assertions.

---

### Task 4 (L4): Admission idempotency and ACK dedupe

**Files:** see L4 row of the ownership matrix.

- [ ] **Step 1: Idempotent create/claim-before-spawn**

  In `plugins/board/src/tasks/index.js:150-264`, guard `create()` against duplicate active titles/`worktree_key` (do not merge distinct tasks on title alone); in `:312-383` make `claim()` idempotent by header/`worktree_key` before session spawn; keep `admit()` (`:418-455`) and `runningCountTree` (`:482-506`) slot semantics intact. In `plugins/board/src/admission/index.js:205-219`, `:343`, `:348-421` and `plugins/board/src/tools/tasks.js`, serialize `ELOCKED` retry and `setPending`/`release`/`bindSession` so a repeated follow-up header cannot spawn a second session. Add assertions to `plugins/board/test/admission.test.js`, `plugins/board/test/tasks.test.js`, `plugins/board/test/worktree-key.test.js`.

- [ ] **Step 2: Durable ACK dedupe**

  In `plugins/board/src/host/binding.js:282-319`, read `board.dedupe[from + "|auto-ack|" + taskId]` (`:307`) in addition to the bounded `messages.slice(-200)` scan (`:289-291`) so an ACK is posted at most once per task+session without suppressing a legitimate ACK whose message was pruned. Add an ACK dedupe test to `plugins/board/test/hooks.test.js`.

- [ ] **Step 3: L4 verification**

  ```bash
  cd plugins/board && node --test test/*.test.js
  ```
  Expected: zero failures, skipped <= 5, including the new idempotency and ACK assertions.

---

### Task 5: Verification and integration order

- [ ] **Step 1: Integration sequence**

  1. L1 reporting and L4 admission idempotency first (disjoint `plugins/board` files; they may run in parallel worktrees, each running the full board suite). L1 makes digest free slots trustworthy, removing the false-dispatch trigger; L4 closes the duplicate/orphan spawn path.
  2. L2 prefix freeze second on `plugins/board/src/hooks.js` (disjoint from L1/L4), followed by the full board suite; the ±156 memo toggle stays open pending main's `m02139` decision.
  3. L3 GUI after the `/api` path and contract delta are verified and board reporting is stable; run `node --test plugins/gui/test/*.test.mjs`.
  4. Deferred memo lane only with main approval; verify `bili.log` has no ±156 toggles.

- [ ] **Step 2: Final acceptance commands from the worktree root**

  ```bash
  python3 scripts/check-doc-changes.py
  cd plugins/board && node --test test/*.test.js
  node --test plugins/gui/test/*.test.mjs
  git diff --check
  git status --short
  ```

  Expected: `check-doc-changes.py` prints `No behavior-changing files modified. Documentation checks not required.` for doc-only lanes (or `All required documentation updates present.` for code lanes, since `docs/` is updated alongside), exit 0; board suite 0 fail, skipped <= 5; GUI suite 0 fail; `git diff --check` clean; `git status --short` shows only declared lane files.

- [ ] **Step 3: Commit, report and integrate**

  Commit inside each lane's worktree with a clear message (`docs:` for these two docs; `fix(board):` / `fix(gui):` for implementation lanes). Never commit to the shared branch and never merge from a lane. Main verifies, runs `board_verdict("done")` and `board_merge`, then pushes only if chartered. Each lane posts a 300-word envelope (Status / Mutations / Edge-Cases / Deliverables) to `ALL` with exact commands and counts.
