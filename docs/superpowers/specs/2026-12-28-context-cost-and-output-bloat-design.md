# Context Cost and Output Bloat design (2026-12-28)

## Intent and why

Three read-only planner investigations on board root `ses_d4a019038ffebQk0ow5q2ZHfPo` — `msg-210-a834f4` (P1 reporting), `msg-213-9e8c36` (P2 prefix freeze), `msg-212-c3a1d8` (P3 GUI polling/dispatch) — traced excessive token spend and output churn to six interacting defects. Reporting tells the orchestrator it has capacity when admission will refuse it; metrics render all-zero token dots while real usage lives in per-task files; every `board_read` reserializes unbounded participant and task wrappers; a one-shot memo reminder toggles the system prompt by ±156 characters; the GUI polls up to 53 HTTP GETs every 3 seconds and re-fetches the full main transcript for a single number; and duplicate/orphan dispatches multiply sessions and requests.

Observed live scale at investigation time: 31 running lanes, 58 tasks, ~70 participants (`msg-210-a834f4`); 54 per-task metric files with non-zero tokens while every `.tasks.json` token field is 0; up to 63,600 GETs/hour from cache status plus 12 snapshots/minute (36 JSON reads/minute) from the board panel (`msg-212-c3a1d8`, R3 audit `t-my7tz750-1149`); 11 duplicate-title sessions producing 422 requests and 8 unattached orphans producing 245 requests, 889,047 input tokens, 42,252 output tokens, 10,007,296 cache reads and 58/61 ASKs (`msg-202`, `t-my7tz75b-04ce`).

This spec fixes the root causes and the boundaries of the repair. It is a design record only; no implementation occurs in this lane.

## Root causes

### 1. Digest `mine` and `free slots` use direct children while admission uses the subtree

- `plugins/board/src/tools/digest.js:24-41`: `perCaller` accepts `config.max_workers` (default 5); `mine` at `:28-30` counts only `running` tasks whose `dispatched_by === sessionID` (direct children); `:35` renders `"mine: ..."` and `:37` renders `"free slots: " + Math.max(0, perCaller - mine)`.
- `plugins/board/src/tasks/index.js:418-455`: `admit()` gates at `:439` on `runningCountTree(state, caller) >= this.maxWorkers` and stamps `dispatched_by` at `:448`. `runningCountTree` at `:482-506` expands owners downward across `dispatched_by` → `session_id` transitively, so nested workers' descendants count against the root caller's quota.
- Result: `board_digest` can report free slots while `board_task_create` / admission fail-closed, and the orchestrator re-dispatches into the same refusal loop. `plugins/board/test/nesting.test.js:62-84` asserts only the direct-child digest line (`/mine: 1\/5 \(caller ses_a\)/`), so the discrepancy is untested.

### 2. `board_task_metrics` renders zeroed dots instead of real token usage

- `plugins/board/src/tools/metrics.js:11-47`: single-task path calls `deps.tasks.metrics(root, id)` at `:29`; board path calls `metricsApi(deps).boardMetrics(list)` at `:33-44` and spreads `deps.tasks.metrics(root, t.id)` per task at `:40`.
- `plugins/board/src/metrics.js:35-134` and `plugins/board/src/tasks/index.js:676-687` read only `task.metrics.tokens` (`{input, output, cache_read, cache_write}`) from `<root>.tasks.json`, which is zeroed at `plugins/board/src/tasks/rules.js:101`.
- Real usage is persisted in `<root>.metrics/<taskId>.json` (`plugins/board/src/store.js:155-157`; `plugins/board/src/liveness/escalation.js:8-38`), written from `session.usage.updated` at `plugins/board/src/liveness/events.js:168-173` as `{input, output, reasoning, cache: {read, write}}` plus `steps`, `tool_calls`, `cost`, `stall_kind`. Live example: 54 metric files including `t-my7tz75m-5072.json` with `input 352705`, `cache.read 3156224`, while all `.tasks.json` tokens are 0. The nested `cache.read`/`cache.write` shape and double-counting risk with `.tasks.json` are the merge hazards.

### 3. Unbounded `board_read` wrapper and linear cursor lookup

- `plugins/board/src/tools/board.js:307-367`: `limit` is clamped to 1–50 (default 20) at `:324-326`, but `:351-363` returns `participants: board.participants` and `tasks: deps.tasks.list(root, {}).map(...)` with no cap or field projection, serialized via `okJson` (`plugins/board/src/tools/render.js:5-11`).
- Cursor resolution at `:329-332` is `board.messages.findIndex((m) => m.id === args.since)` — O(N) on every call; `start = 0` on a miss. With 215+ messages, ~70 participants and 58+ tasks, the wrapper dominates every read.
- `plugins/board/docs/TOOLS.md:93-106` documents lossless `board_read` with `"Limits: none. No content or storage caps; board_read returns what the cursor and limit ask for."`, and `plugins/board/test/tools.test.js:509-525` asserts a 20k-character message body is intact. Only the wrapper may be bounded/projected; message bodies for the requested `limit` must stay lossless.

### 4. ±156-character system prompt toggle from memo's one-shot `REMIND_SEARCH`

- `plugins/opencode-memo/hooks.js:36-38`: `REMIND_SEARCH` is 154 JS characters / 156 UTF-8 bytes. `guardBefore` (`:421-444`) queues it once on the first non-memo tool call per in-memory guard (`createGuard` `:373-375`); `plugins/opencode-memo/index.js:84-87` pushes it as a separate one-shot `event.system.push({type:"text", text:g.pending.join("\n")})` and clears `g.pending` at `:86`. OpenCode joins system blocks with `"\n\n"` → +156 characters for one render, then −156.
- Confirmed in `/home/h/.local/state/billion-context/bili.log:35407,35421` (65935→66091→65935) and the same toggle at `:191/:202`, `:312/:392/:434`, `:1602/:1668/:1857`. `billion-context/dist/chunks/bili-Z22UTLRN.js:48` (`noteSystemPromptFingerprint` measures `JSON.stringify(system).length`) turns this into a cache fingerprint change.
- Ruled out by size or stability (`msg-213-9e8c36`): `plugins/board/src/hooks.js:21-22` `NOTICE_TEXT` 139/141 bytes; `plugins/board/src/gates/goal-nudge.js:4-5` 133; `plugins/board/src/gates/status-gate.js:6` 52; `plugins/opencode-memo/hooks.js:39-41` `REMIND_SKILL` 139/141; `:31-33` `REMIND_PERSIST` 99; ponytail subagent injection is session-constant. Board blocks are byte-stable: `plugins/board/src/tools/digest.js:61` `renderBoardBlock` (identity only), `:101` `renderGoalBlock`, `plugins/board/src/hooks.js:330-349` `frozenGoalText` keyed on `(root, goal.version)`; `plugins/board/docs/HOOKS.md:102-112` and `docs/ARCHITECTURE.md:17` define the stable prefix.
- Config matrix: `opencode.json:4-8` auto-loads memo/vision from `plugins/`; `:47-49` `compaction.auto=false`; `acp.jsonc:4-18` compress keys (`maxContextLimit 55%`, `nudgeGrowthTokens 3000`, `requireUsageSampleForPressure true`, `injectNudge true`) govern fold nudges, not system bytes; `~/.config/billion-context/billion-context.json:1-4` is `{"providers": {}}`; `billion-context/docs/configuration.md:127` `stableSystemAnchor` default false and "plain-proxy lanes only" (inert in ACP/plugin mode), `:140` `promptCache.routing` disabled, `:141` `cacheKeepalive.enabled` false; `plugins/opencode-memo/plugin.js:32-34` exposes only `MEMO_ENDPOINT`/`MEMO_TOKEN`, no guard-disable flag.

### 5. GUI polling fan-out, full transcript refetch, unconditional `Fire`, no cancellation

- `plugins/gui/src/cache-status.ts:3` `POLL_SECONDS=3`; `:27-30` `set(patch)` calls `signal?.Fire()` unconditionally on every poll even when values are unchanged; `:80-104` `fetchSummary` issues `3 + min(N, 50)` GETs (53 max) on `/session` paths without `/api`; `:88-93` fetches the entire `/session/{main}/message` transcript solely to compute `reqHit` from `assistants[0]` at `:97-99`; `:101` caps child sessions at 50. At 3s cadence that is up to 63,600 GETs/hour.
- `plugins/gui/src/cache-status.ts:236-238` `Disposing` only flips `disposed`, `:250-255` `refresh().finally(() => task.delay(3, tick))` and `:286-287` initial `refresh()` + `task.delay` keep no `cancel()` handle; in-flight requests are not aborted on dispose.
- `plugins/gui/src/board-panel.ts:3` `AUTO_REFRESH_SECONDS=5`; `:40-43` `set` bumps the signal unconditionally; `:426-428` `Disposing` only flips `disposed`; `:430-449` `refresh()` calls `RpcAsync("gui","snapshot",{sessionID})` and replaces all state; `:458-508` `render` uses `view.Memo("board", signal.Version(), ...)`; `:510-511` stores no cancel handle.
- `plugins/gui/src/index.ts:32-52` `readBoardSnapshot` sanitizes `sessionID` to `[A-Za-z0-9_-]{0,128}` at `:34`, reads 3 JSON files (`bind.json`, `<root>.tasks.json`, `<root>.json`) at `:35-40`, returns raw `tasks` and `messages` and stamps `goal_stale` at `:45-51`; called from `:54-62` `Plugin.define` via `Board` RPC (`plugins/gui/src/rpc.ts:3-43`, `events:{}` at `:42` means no push invalidation).
- Contract/asset drift: `plugins/gui/gui/plugin.toml:5` `contract="1.22"`, `:9` `capabilities=["server-rpc"]`, `:11-13` unused `[[stores]]`; `plugins/gui/package.json` retains dead `@opentui/solid` and `solid-js` deps. `plugins/gui/test/window-v2.test.mjs:49-64` stubs `task.delay` to return `{cancel(){}}` but no test calls `cancel`; `:183-241` asserts 3s/5s polls; `:243-321` asserts goal/stale. `/home/h/.local/share/opencode/log/opencode.log:18728` shows `/api/session/...` HTTP paths, so the `/api` prefix and contract 1.22→1.23 delta still need host verification. `scripts/check-doc-changes.py:10` `BEHAVIOR_PATTERNS=("src/*.ts","commands/*.md","skills/*/*.md")` does not gate `plugins/gui/**`, so GUI edits need explicit tests.

### 6. Duplicate/orphan dispatches, ACK dedupe and status-gate nudge churn

- `plugins/board/src/tasks/index.js:150-264` `create()` mints a fresh id with no title/`worktree_key` dedupe; `:312-383` `claim()` is idempotent per task and shares `worktree_key`; `:418-455` `admit()` requires `isCallerAuthorized` and subtree slot availability; `:482-506` `runningCountTree` trusts `session_id`/`dispatched_by`, so unbound orphans stay invisible. Admission hooks fail closed at `plugins/board/src/hooks.js:595-641`; `plugins/board/src/admission/index.js:205-219` retries on `ELOCKED`, `:343` `setPending`, `:348-421` `release`/`bindSession`.
- `plugins/board/src/host/binding.js:282-319` `postAutoAck` checks `board.messages.slice(-200)` at `:289-291` while writing `board.dedupe[from + "|auto-ack|" + taskId]` at `:307`. Once 200 messages elapse or a message is pruned, the same ACK can be posted again; conversely a map-only check could suppress a legitimate ACK whose message was pruned.
- `plugins/board/src/gates/status-gate.js:27-153`: `afterTool` at `:109-142` counts non-board tools, resets on `board_post`/`board_verdict`, and repeats `STATUS_NUDGE_TEXT` every `cadence_repeat_ms=60000` plus 4 counted calls (`:132-141`), injected at `plugins/board/src/hooks.js:833-834`; unread footers at `hooks.js:785-819` add 5×200-char previews. `plugins/board/src/config.js:10-37` sets 8 calls/180s and block 16/360s. Repeated follow-up prompts (`msg-60`) plus digest's false free slots produced the duplicate/orphan burst in `msg-202`.

## Constraints

- Read-only investigation: this lane edits only the two declared docs under `docs/superpowers/{specs,plans}/`; no code, config or `references/` edits (`docs/README.md:33` marks `references/` immutable).
- No new dependencies; no behavior changes in this lane. Acceptance: `python3 scripts/check-doc-changes.py` exit 0 (`No behavior-changing files modified. Documentation checks not required.`), both files present, no other files modified.
- Implementation constraints to carry forward: preserve `board_read` lossless message bodies (`plugins/board/docs/TOOLS.md:105-106`, `plugins/board/test/tools.test.js:509-525`); render callbacks stay synchronous (no `*Async` in render); GUI target contract 1.22 (1.23 reference); change-gated `set()` must still bump `signal.Version()` when state changes; cancel handles must guard in-flight refresh after dispose; live-metrics merge must normalize nested `cache.read`/`cache.write` and avoid double counting; `plugins/opencode-memo/**` and `plugins/vision/**` are deferred (`m02139`) and require a main decision before edits.
- Baseline verification at this HEAD (reproduced): `cd plugins/board && node --test test/*.test.js` → 333 tests, 328 pass, 0 fail, 5 skipped; `node --test plugins/gui/test/*.test.mjs` → 3 tests, 3 pass, 0 fail, 0 skipped.

## Non-goals

- No code implementation, no config changes, no `references/` digest edits, no `docs/TOOLS.md` edit in this lane (the plan assigns it to L1).
- No content or storage cap on `board_read` message bodies; no removal of the memo plugin or its frozen orientation block; no moving board notices to the user channel (would change behavior and tests).
- No dedupe by title alone (would merge distinct tasks), no disabling of `stableSystemAnchor` as a prefix fix (inert in plugin mode), and no claim that the exact 1.22→1.23 contract delta is known.

## Open gaps and risks

- Opencode's exact system-block join separator was inferred from 154 + 2 = 156 bytes plus blank-line separation in the live prompt, not read from the CLI bundle.
- The `/api` prefix for GUI `RequestAsync` paths and the contract 1.22→1.23 event names are unconfirmed on the live host; a wrong prefix silently breaks cache status. Authoritative reference for the delta: `https://raw.githubusercontent.com/anomalyco/opencode/dev/packages/desktop/crates/opencode-plugin-spec/docs/api.md` (fetched by R3 audit `t-my7tz750-1149`).
- `events:{}` means there is no push-based invalidation yet; polling is the only refresh path.
- Whether main's own tasks count toward `max_workers`, and the exact subtree ownership of the 31 live lanes, were not computed from the 312KB `.tasks.json`.
- Other consumers of `<root>.metrics/*.json` besides `liveness/escalation.js` were not enumerated; a metrics merge must not break liveness escalation.
- Dedupe-by-map in `postAutoAck` can suppress a legitimate ACK if its message was pruned; nudge suppression can delay the STATUS protocol.
- Changing only board/plugin footers leaves the 156-byte memo toggle live; main must decide whether the deferred memo lane may edit `plugins/opencode-memo/**` (`m02139`).
