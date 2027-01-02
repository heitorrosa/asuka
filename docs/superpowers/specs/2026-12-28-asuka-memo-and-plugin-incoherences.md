> Historical audit note (pre-t-mydq7iz9-8d1f): the rate limiter, `rate_limit_per_min`/`rate_limit_burst`, wake cooldown and time-based liveness config described below were removed. Current behavior is turn-driven liveness and serialized wake routing.

# Asuka memo usage, plugin incoherences and docs drift design (2026-12-28)

Citation convention: bare `file.ext:N` or `:N` within a bullet inherits the full path last given in that bullet or its parent section; all citations are against HEAD `ca57130`.

## Intent and why

Board goal v8 (`msg-295-182515`, source prompt: "memo is still valid, i am just not running its mcp locally right now, but i think it should have instructions on how to be used in the .md. also fix the incoherences in the pluigin and update the .md's based on the planner and researchers recommendations") asks for three concrete repairs: explicit, executable instructions for the memo MCP in `agents/*.md` (including the case where its server is not running locally), exact code/test fixes for genuine `plugins/board` incoherences, and removal of false or contradictory statements from `agents/*.md` and `docs/*.md`.

The design is pinned by four read-only investigation results and three planner results on board root `ses_d4a019038ffebQk0ow5q2ZHfPo`:

- A `msg-287-ce72fb`: cached-prefix falsehood, curator commands asuka cannot run, nonexistent `soul_write`, board surface/permission mismatch, dispatch contradiction, `read_shell` drift.
- C `msg-291-90a3d8`: waiting-resume deadlocks, duplicate dispatch, verdict conflict handling, stale checkout checks.
- B `msg-294-44b48a`: review wake/gate scope, `kind="review"` rejected by schema, omitted cadence/post limits, goal-nudge trigger, verdict status scope, admission/merge mismatch, plus two plugin inconsistencies.
- D `msg-289-183c3d`: control boundary, unbounded delegation, ownership/quotas, verbatim-only evidence, unreviewed durable rules.
- P2 `msg-301-035795` / `msg-302-aab019`: exact `plugins/board` bug confirmation and minimal fixes.
- P1 `msg-306-4dce28`: exact memo MCP surface, offline fail-open behavior and stale prose.
- P3 `msg-305-c6ee93`: grouped `agents/asuka.md`, `docs/*.md` and `plugins/board/docs/TOOLS.md` line-level drift list.

Every claim below is checked against the current worktree HEAD (`ca57130`). Where a stale statement is quoted, it is explicitly marked FALSE and paired with the authoritative `path:line` evidence.

## Goals

- **F1 (plugins/board source + tests).** Fix the reviewer-seat wording in `plugins/board/src/gates/review-gate.js:7` and `:83` plus `plugins/board/test/review-gate-state.test.js:67-78`; fix `review_wake` comments in `plugins/board/src/hooks.js:483`, `:745` and `plugins/board/src/liveness/escalation.js:196-197` plus `plugins/board/test/config.test.js:8-12`; fix tool descriptions in `plugins/board/src/tools/index.js:34` and `plugins/board/src/tools/tasks.js:356`, `:443`. Do not add `board_post` to `REVIEWER_DENIED`; do not flip `review_wake`.
- **F2 (memo usage + asuka core).** Edit `agents/asuka.md`, `docs/memory.md` and `plugins/opencode-memo/README.md`: document explicit memo MCP invocation (`MEMO_ENDPOINT`, `MEMO_TOKEN`, `execute → search({query:"memo"}) → tools.memo_<tool>`, all 8 tools, offline fail-open with warning and frozen orientation, never claim memo is retired because the local server is off); remove `soul_write` and route behavior corrections to `memory_save` feedback; fix the A/B/C contradictions (cadence 8/16 plus 4-call repeat, rate limit 6/min burst 3, exact review pickup gate scope, `parent_task_id` + `role:"reviewer"` instead of `kind`, immutable header/no-reprompt, `read_shell` allowlist 10s/30s `shell:false`, cached-prefix claims, curator read-only rules, frontmatter tools, cross-doc citations).
- **F3 (cross-doc sync after F2 merges).** Edit `docs/agents.md`, `docs/board.md`, `docs/swarm.md`, `docs/configuration.md`, `docs/development.md`, `docs/architecture.md`, `docs/optimization-harness.md`, `README.md`, `plugins/board/docs/TOOLS.md`, `plugins/board/docs/GATES.md`, `plugins/board/docs/HOOKS.md`, `plugins/board/README.md`: recompute all `path:line` citations against final `agents/asuka.md`, remove reviewer `board_post` claims, `kind`/`review_of`, stale numbers and stale gate descriptions.
- **F4 (canonical verification and push).** Run `cd plugins/board && node --test test/*.test.js`, `python3 scripts/check-doc-changes.py`, stale-marker greps, and push `origin/main` from canonical `/home/h/.config/opencode` after board merges.

## Non-goals

- No reimplementation of review gates or new plugin capabilities; no config default changes (`goal.expansion.non_goals`, goal v8).
- No deletion of the memo layer or its documentation; memo remains the valid durable store even while its local MCP is not running.
- No changes to unrelated plugins, `opencode.json`, `scripts/check-doc-changes.py` or `plugins/read-shell`.
- Risky/out-of-charter research suggestions are explicitly excluded by decision: D#1 V2 `permissions`/`policies` and `mode: primary` (config change); D#2 roster-only `subagent` (breaks delegation); D#3 new ownership/poll caps or gating `agents/asuka.md:417-426`; C#1 splitting `agents/asuka.md` (~11K-token prompt, `msg-203` 47.47M input) which would break the cached prefix and every cross-doc citation; C#3 "done requires acceptance on canonical merged tree" which conflicts with verdict-before-merge (`docs/board.md:44-52`).

## Constraints and verified HEAD evidence

### Memo MCP surface and offline behavior

- `plugins/opencode-memo/hooks.js:12` `const endpoint = () => process.env.MEMO_ENDPOINT ?? "http://localhost:8000/mcp";` and `:13` `const token = () => process.env.MEMO_TOKEN ?? "";`. `opencode.json:50-65` declares only `context7`, `grep_app`, `composio`; memo is a local plugin MCP, not in `opencode.json`.
- `optimization/harness/memo_stub.py:24-33` and `plugins/opencode-memo/hooks.js:355-359` list exactly 8 memo MCP tools: `memory_search`, `memory_save`, `memory_delete`, `skill_sync`, `skill_get`, `skill_put`, `skill_update`, `skill_install`. There is no `soul_write` anywhere in either list or in `plugins/opencode-memo/templates/hermes-block.md:1-5`.
- With the local MCP attached, Code Mode `execute` → `search({query:"memo"})` yields `tools.memo_<tool>` (`docs/architecture.md:96`); the plugin itself calls `rpc("tools/call", {name, arguments})` directly (`plugins/opencode-memo/hooks.js:92-96`). `tools.skill_create({name,description,body})` is plugin-side (`plugins/opencode-memo/hooks.js:296-348`, `plugins/opencode-memo/plugin.js:70-74`), not a memo MCP tool (`optimization/harness/memo_stub.py:390-398`).
- Offline/unauthenticated: `plugins/opencode-memo/hooks.js:273-289` warns on `onSessionStart` and returns `{stale:true,warning}`; `transform` still returns `templates/hermes-block.md:1-5` or `FALLBACK_BLOCK` (`:23-28`, `:260-269`), pushed on every render by `plugins/opencode-memo/plugin.js:49-55`, `:76-83`. `plugins/opencode-memo/hooks.js:36-38`, `:440-443` queue one `REMIND_SEARCH` and `:446-454` append reminders once, then keep bytes stable; `plugins/opencode-memo/plugin.js:92-104` carries that text plus `REMIND_PERSIST` through compaction; `plugins/opencode-memo/hooks.js:337-346` writes `SKILL.md` locally with "server push deferred (offline)". Valid wording: memo is the configured local MCP store; when unreachable it fails open with a warning and frozen orientation, and persistent reads/writes and skill sync are unavailable until started — not retired.
- FALSE statements to remove: `agents/asuka.md:132`, `:380-382` (`memo.soul_write`), `agents/asuka.md:390` and `docs/memory.md:17`, `:25` (`soul_write`), `docs/memory.md:34`, `:39` and `plugins/opencode-memo/README.md:18-19` (dynamic injection / `MEMORY.md`/`USER.md` snapshots; `plugins/opencode-memo/plugin.js:53` passes no paths so `hooks.js:281-282` never writes those files), `plugins/opencode-memo/README.md:6-11` (false `mcp.servers.memo` config snippet).
- FALSE cached-prefix claims: `agents/asuka.md:50` ("stays byte stable for the whole session, so a memory write or a board post never busts the prompt cache") and `:56`/`:474` ("Compression is the only thing that rewrites the context"). Authoritative counter-evidence: `plugins/opencode-memo/hooks.js:36-38` ±156-byte one-shot `REMIND_SEARCH` (`docs/superpowers/specs/2026-12-28-context-cost-and-output-bloat-design.md:31-36`), `agents/asuka.md:87` `skill_sync` refreshing `<available_skills>`, `:238` Goal Headline changing per `goal.version` (`:198`), and omitted ponytail/board/goal injected blocks (`:52`). Narrow to "this document is static" and describe compression as router-initiated history rewrite.

### Board plugin authoritative behavior

- `plugins/board/src/roles.js:1-4` ("one module owns the table", fail-closed), `:13-31` 17 `BOARD_TOOLS`, `:33-47` `ROLE_TOOLS`; reviewer is `[...READ_TOOLS, "board_verdict"]` at `:40`, with `:36-39` comment explicitly denying `board_post` (worker channel). Enforced by `roleGate` in `plugins/board/src/hooks.js:570-579`; `plugins/board/test/roles.test.js:31-63`, `:84-102`, `:196-201` deny reviewer `board_post`. FALSE wording in `plugins/board/src/gates/review-gate.js:7` ("post") and `:83` ("board_read, board_post, board_verdict only"); `plugins/board/test/review-gate-state.test.js:67-78` intentionally allows `board_post` at the review-gate layer only, so the fix is wording plus a refusal-text assertion, never adding `board_post` to `REVIEWER_DENIED`.
- `plugins/board/config.json:22` `"review_wake": true`, `plugins/board/src/config.js:31` `review_wake: true`, `plugins/board/src/liveness/escalation.js:199` `if (cfg.review_wake !== true) return;`. Shipped behavior is opt-out. FALSE comments: `plugins/board/src/hooks.js:745` ("off by default"), `:483` ("never a chat wake (see review_wake)"), `plugins/board/src/liveness/escalation.js:196-197` ("opt-in: no chat wake by default"). Tests: `plugins/board/test/review-policy.test.js:81`, `:98-122` (true wakes), `:124-132` (false suppresses), `plugins/board/test/review-wake.test.js:100`, `:115-122`, `plugins/board/test/review-transitions.test.js:332`.
- Status gate (`plugins/board/src/config.json:17-18`, `plugins/board/src/config.js:26-27`, `plugins/board/src/gates/status-gate.js:6-36`, `:63-100`, `:104`, `plugins/board/src/admission/brief.js:15`, `plugins/board/src/tools/tasks.js:317`): STATUS due every 8 counted calls, mutating tools blocked at 16 unless `board_post`/`board_verdict` resets; repeat nudge after 4 more counted calls; `board_*` and `subagent` uncounted (`:95`), `NO_COUNT={read,grep,glob,list,read_shell}` (`:22`), `MUTATING={edit,write,patch,shell,subagent,task}` (`:16`), `RESET_TOOLS={board_post,board_verdict}` (`:19`), `NOT_BLOCKING={review,done,cancelled,failed,stalled}` (`:25`). State fields at `:39` are `calls,blocked,nudgeCalls,seenPostAt` — `plugins/board/docs/GATES.md:101` `lastPostAt,lastNudgeAt` are nonexistent.
- Post/rate limits (`plugins/board/config.json:19-20`, `plugins/board/src/tools/index.js:34-53`, `plugins/board/src/tools/board.js:154-165`, `:217-233`, `:259-270`): `rate_limit_per_min=6` (≈10s/token refill), `rate_limit_burst=3`, only `0` disables (`??6`/`??3` defaults), so `src/tools/index.js:34` "0/absent disables" is FALSE; direct ASK/HOLD/VETO posts to a task or session wake the target (`:259-270`), so `agents/asuka.md:215` "A post never wakes" is FALSE; dedupe/unknown-recipient refusals at `:217-233` require `board_read` first.
- Review pickup (`plugins/board/src/tools/tasks.js:108-149`, `:354-384`, `:465-496`, `plugins/board/src/gates/review-gate.js:23-33`, `:89-99`, `plugins/board/src/gates/review-policy.js:69-71`, `plugins/board/src/hooks.js:142-166`, `:744-758`, `plugins/board/src/tools/worktrees.js:110-147`): `board_task_create` has `additionalProperties:false` and no `kind`/`review_of` field; `parent_task_id` (`:136-139`), `role:"reviewer"` (metadata), and `review_mode` are the correct fields. Review debt is a result footer, not a wake on every RESULT; the gate's `MUTATING` set omits `board_post`/`board_verdict` and blocks only the caller's own task in `review_state` `requested|active`. `board_task_resume` accepts `review` and `cancelled` (`:375-376`) as well as `stalled/failed/waiting/blocked`; `board_verdict` allows a seated reviewer or main fallback on `review_state` (`:465-496`), not "main only" (`agents/asuka.md:208`, `src/tools/tasks.js:443`). `board_merge` is main-only, done-only, refuses a dirty target, and merges with `--no-ff` or 3-way patch (`plugins/board/src/tools/worktrees.js:110-147`).
- Goal nudge (`plugins/board/src/gates/goal-nudge.js:4-15`, `plugins/board/src/tools/board.js:436-476`): advisory footer triggered by `board_task_create` with worker/default agent or `board_merge`; constraints capped at 12 items of 200 chars, `source_prompt` at 4000 chars.

### read_shell and router permissions

- `plugins/read-shell/allowlist.js:13-15`: `DEFAULT_TIMEOUT_MS = 10000`, `MIN_TIMEOUT_MS = 100`, `MAX_TIMEOUT_MS = 30000`, `MAX_OUTPUT_BYTES = 32 * 1024`. Read-only verbs (`ls`, `cat`, `head`, `tail`, `wc`, `stat`, `test`) run in-process via `node:fs` (`:17`, `:19-25`); native `rg`, `git` read subcommands and `node --check` run via `spawn(shell:false)` with an argument array (`:6-9`, `:30-38`). FALSE claims in `agents/asuka.md:150-151`, `docs/configuration.md:50`, `docs/development.md:70-71`, `docs/optimization-harness.md:98`: "30s timeout" (default is 10s; 30s is max), "no shell is spawned", "universal in-process verbs", and wrong env var `BOARD_ADMISSION_LOG` (`docs/development.md:72`; actual `OPENCODE_BOARD_DIR` in `plugins/board/src/config.js` and `plugins/board/README.md:84-86`).
- `agents/asuka.md:19-22` and `:44` deny `shell`, `edit`, `write`, `patch`; `:153` `skill_create` is the one permitted write path via `execute`. FALSE curator instructions at `:454` (move folder to `~/.config/opencode/skills/.archive/`) and `:456` (write `~/.config/opencode/.skill-audit.md`): delegate to a worker or return audit inline, and exempt `skill_create` in `:44`.
- `agents/asuka.md:191` "seventeen tools" includes `:201` `board_task_attach` (child-only, `:211`) and `:207` `board_merge` (main-only), while `:8`, `:168`, `:348` forbid router merging yet `:186`, `:229`, `:347` demand integration. Mark `:201`/`:207` not permitted for asuka and hand integration to main/operator; fix `docs/agents.md:16` "every board tool" and `:69` reviewer `board_post`.
- `agents/asuka.md:296` "no separate dispatch tool: none exists" contradicts `:417-426` `session_prompt`/`session_promote`; `:297` embeds a verbatim user quote and em dash, violating `:64`/`:528` and `:54`/`:72`. Narrow `:296` to implementation workers, de-quote `:297`, mark sidekicks oversight-only.
- Waiting-resume deadlocks (`msg-291-90a3d8` #2-#4): add immutable header/no-reprompt on `Conflict` or existing active session at `:291`/`:309`, add `review` to resume statuses at `:308`, copy header verbatim from `board_task_list` and check active title/worktree before creating a task at `:293`, require parent `status=review` at `:318`, and use `git log --oneline origin/main..HEAD` at `:326-334` (drop `git -C` ban and misplaced `:338` `grep`/`awk` line).

## Exact file ownership and decisions

| ID | Files (exact) | Locked decision |
| --- | --- | --- |
| F1 | `plugins/board/src/gates/review-gate.js`, `plugins/board/test/review-gate-state.test.js`, `plugins/board/src/hooks.js`, `plugins/board/src/liveness/escalation.js`, `plugins/board/test/config.test.js`, `plugins/board/src/tools/index.js`, `plugins/board/src/tools/tasks.js` (+ `plugins/board/test/tasks.test.js`, `plugins/board/test/tools.test.js` if description assertions are added) | Correct wording/comments/descriptions and add exact assertions; preserve `roles.js` matrix and shipped `review_wake: true`. |
| F2 | `agents/asuka.md`, `docs/memory.md`, `plugins/opencode-memo/README.md` | Explicit memo MCP usage and offline fail-open; remove `soul_write`; fix A/B/C contradictions and cross-doc citations. |
| F3 | `docs/agents.md`, `docs/board.md`, `docs/swarm.md`, `docs/configuration.md`, `docs/development.md`, `docs/architecture.md`, `docs/optimization-harness.md`, `README.md`, `plugins/board/docs/TOOLS.md`, `plugins/board/docs/GATES.md`, `plugins/board/docs/HOOKS.md`, `plugins/board/README.md` | Sync all `path:line` citations against final `agents/asuka.md` after F2; remove reviewer `board_post` claims, `kind`/`review_of`, stale numbers and stale gate descriptions. |
| F4 | none (canonical checkout only) | Canonical verification (`node --test test/*.test.js`, `python3 scripts/check-doc-changes.py`, stale-marker greps) and `git push origin main`. |

F1 and F2 own disjoint files_touched and run in parallel. Merge both before F3 because F3 depends on final `agents/asuka.md` line numbers. F4 runs last, main-only.

## Interfaces to preserve

- `createReviewGate({log}) → {beforeTool(event,data), afterTool(), pending()}`; `pendingReviewsFor(tasks,sessionId) → {own,total}`; `reviewWakeText(task)`; `goalNudgeText({goal,tool,input,status})`.
- `createStatusGate({config,log}) → {beforeTool,afterTool,clear,dispose,_state}`; state shape `{calls,blocked,nudgeCalls,seenPostAt}`.
- `ROLES`/`BOARD_TOOLS`/`ROLE_TOOLS`/`can`/`check`/`createRoleGate({store,ctx,log})`; `loadConfig(ctx)`; `registerHooks(ctx,deps)`.
- `board_task_create(title,deps?,brief?,brief_text?,agent?,max_attempts?,files_touched?,workspace?,shell?,parent_task_id?,review_mode?,worktree_key?,role?,priority?) → header` (`plugins/board/src/tools/tasks.js:108-169`); `board_task_resume(review|cancelled|stalled|failed|waiting|blocked)` (`:354-384`); `board_verdict(review|done|rework)` (`:465-496`); `board_merge(task_id,target?)` main-only (`plugins/board/src/tools/worktrees.js:110-147`).
- Memo MCP tools: `memory_search`, `memory_save`, `memory_delete`, `skill_sync`, `skill_get`, `skill_put`, `skill_update`, `skill_install` (`optimization/harness/memo_stub.py:24-33`); plugin `tools.skill_create({name,description,body})` (`plugins/opencode-memo/hooks.js:296-348`).

## Review focus

1. **No behavior drift in F1**: only comments, refusal text, tool descriptions and test assertions change; `roles.js` denial and `config.json` `review_wake: true` remain authoritative; full board suite green (320 tests: 315 pass, 0 fail, 5 skipped per `docs/development.md:9-14`).
2. **Memo usage is executable, not aspirational**: every documented tool name matches `memo_stub.py:24-33`; offline wording matches `hooks.js:273-289` (warning + frozen orientation, fail-open) and never says memo is retired; no `soul_write` survives.
3. **Exact numbers and gates**: cadence 8/16 plus +4 repeat, 6/min burst 3 with only `0` disabling, review gate `MUTATING` excluding `board_post`/`board_verdict`, `parent_task_id` + `role:"reviewer"`, read_shell 10s default / 30s max `shell:false`, `OPENCODE_BOARD_DIR`.
4. **Citation integrity**: every `path:line` citation in F2/F3 files resolves to the intended line in the final tree, especially into `agents/asuka.md` after its line shifts.
5. **Stale-marker elimination**: no reviewer `board_post` allowance, no `kind`/`review_of`, no `lastPostAt`/`lastNudgeAt`, no `14 board_*` tools, no false cached-prefix or dynamic-injection claims.

## Risks and edge cases

- Editing `agents/asuka.md` shifts every downstream `path:line` citation; F3 must recompute them against the merged final file, not the pre-edit HEAD.
- The live Code Mode catalog is state-dependent: with no listener on port 8000, `search("memo")` returns only `tools.skill_create`. Document the attached-server invocation path from `docs/architecture.md:96` and `memo_stub.py:24-33` without claiming a live connection.
- `review_wake: true` is shipped (`config.json:22`) while `DEFAULT_CONFIG` is also true (`src/config.js:31`); `pending_nudge_ms` differs between shipped `60000` (`config.json:10`) and `DEFAULT_CONFIG` `120000` (`src/config.js:19`). Do not conflate the two.
- `scripts/check-doc-changes.py:10-41` checks only `src/*.ts`, `commands/*.md`, `skills/*/*.md` as behavior files; doc-only and test-only changes pass trivially, so citation and stale-marker greps are the real acceptance gate for doc accuracy.

## Verification contract

- `cd plugins/board && node --test test/*.test.js` → exit 0 (320 tests: 315 pass, 0 fail, 5 skipped; `docs/development.md:9-14`).
- `python3 scripts/check-doc-changes.py` → exit 0.
- Stale-marker greps across `agents/`, `docs/`, `README.md`, `plugins/board/docs/`, `plugins/opencode-memo/README.md` → zero false claims.
- Citation check: every `path:line` citation on edited lines resolves to the intended content in the final tree.
- `git diff --check` → exit 0; `git status --short` shows only scoped files per lane; canonical `git push origin main` is fast-forward.
