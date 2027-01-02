> Historical audit note (pre-t-mydq7iz9-8d1f): the rate limiter, `rate_limit_per_min`/`rate_limit_burst`, wake cooldown and time-based liveness config described below were removed. Current behavior is turn-driven liveness and serialized wake routing.

# Asuka memo usage, plugin incoherences and docs drift Implementation Plan

Citation convention: bare `file.ext:N` or `:N` within a bullet inherits the full path last given in that bullet or its parent section; all `path:line` citations are against HEAD `ca57130` except final asuka line maps recomputed after F2.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apply board goal v8 (`msg-295-182515`) via four decision-locked lanes: fix `plugins/board` wording/test incoherences (F1), document executable memo MCP usage and remove false claims from `agents/asuka.md`, `docs/memory.md` and `plugins/opencode-memo/README.md` (F2), sync all cross-doc citations and stale statements after F2 merges (F3), then run canonical verification and push `origin/main` (F4).

**Architecture:** F1 and F2 touch disjoint file sets and run in parallel in scoped worktrees. F1 edits only comments, refusal text, tool descriptions and tests in `plugins/board`, preserving the `roles.js` fail-closed matrix and shipped `review_wake: true`. F2 edits `agents/asuka.md` (frontmatter tools plus body), `docs/memory.md` and `plugins/opencode-memo/README.md`. After both merge, F3 recomputes every `path:line` citation against final `agents/asuka.md` and removes reviewer `board_post`, `kind`/`review_of`, stale numbers and stale gate descriptions across 12 docs. F4 is main-only canonical verification and fast-forward push. No plugin behavior, config default, `opencode.json`, `scripts/check-doc-changes.py` or `plugins/read-shell` change.

**Tech Stack:** Markdown with YAML frontmatter, Node.js built-in `node:test`, pure-stdlib `python3` for citation/check-doc verification, `rg` for stale-marker greps, `git` for scoped worktree commits and integration; `python3 scripts/check-doc-changes.py` for the repo doc check.

**Spec:** `docs/superpowers/specs/2026-12-28-asuka-memo-and-plugin-incoherences.md`

## Global Constraints

- Memo remains the valid durable store; when its local MCP is not running, documents must say it fails open with a warning and frozen orientation, with persistent reads/writes and skill sync unavailable until started — never that memo is retired (`plugins/opencode-memo/hooks.js:273-289`, `:446-454`, `plugins/opencode-memo/plugin.js:49-55`, `:92-104`).
- Do not add `board_post` to `REVIEWER_DENIED`; `plugins/board/src/roles.js:36-40` and `plugins/board/src/hooks.js:570-579` are authoritative. Do not flip `review_wake` from shipped `true` (`plugins/board/config.json:22`, `plugins/board/src/config.js:31`).
- No new features or unrelated refactors; no V2 `permissions`/`policies`, roster-only `subagent`, asuka prompt split, or new ownership/poll caps (goal v8 `non_goals`, `msg-305-c6ee93` Risks).
- Every doc change cites exact `path:line` evidence and removes the corresponding false statement; recompute `agents/asuka.md` citations only after F2 settles.
- Canonical verification: `cd plugins/board && node --test test/*.test.js` (320 tests: 315 pass, 0 fail, 5 skipped per `docs/development.md:9-14`), `python3 scripts/check-doc-changes.py` exit 0, stale-marker greps zero, `git diff --check` exit 0.

## Review Focus

- **F1 behavior parity:** reviewer `board_post` stays denied by `roles.js`; `review_wake` stays `true`; only wording/comments/descriptions and new assertions change → suite count and pass/fail unchanged.
- **Memo tool exactness:** 8 MCP tool names match `optimization/harness/memo_stub.py:24-33` and `plugins/opencode-memo/hooks.js:355-359`; `tools.skill_create` is plugin-side (`hooks.js:296-348`); `MEMO_ENDPOINT` default `http://localhost:8000/mcp` and `MEMO_TOKEN` (`hooks.js:12-13`); no `soul_write`, no `MEMORY.md`/`USER.md` snapshot claim, no `mcp.servers.memo` snippet.
- **Exact gate/number accuracy:** cadence 8/16 plus +4 repeat (`plugins/board/src/gates/status-gate.js:6-36`, `:104`, `config.json:17-18`), 6/min burst 3 with only `0` disabling (`src/tools/index.js:34-53`, `config.json:19-20`), review gate `MUTATING` excluding `board_post`/`board_verdict` (`src/gates/review-gate.js:23-33`, `:89-99`), `parent_task_id` + `role:"reviewer"` instead of `kind` (`src/tools/tasks.js:108-149`), `read_shell` 10s default / 30s max `shell:false` (`plugins/read-shell/allowlist.js:13-15`, `:6-9`, `:17-38`).
- **Citation drift:** all `path:line` references on edited doc lines resolve to the intended content in the final merged tree; stale markers removed (`soul_write`, `kind`, `review_of`, reviewer `board_post`, `lastPostAt`/`lastNudgeAt`, `14 board_*`, "off by default", "every board tool").
- **Router read-only posture:** `agents/asuka.md:19-22`, `:44` deny `shell`/`edit`/`write`/`patch`, with `skill_create` (`:153`) as the sole permitted write path; curator filesystem steps delegated or inline; main-only integration.

---

## Task boundaries (lane matrix)

| Lane | Task | Files touched | Runs after |
| --- | --- | --- | --- |
| F1 | Tasks 1-3 | `plugins/board/src/**` and `plugins/board/test/**` listed below | attach |
| F2 | Tasks 4-5 | `agents/asuka.md`, `docs/memory.md`, `plugins/opencode-memo/README.md` | attach (parallel with F1) |
| F3 | Tasks 6-7 | 12 docs listed in Task 6 and Task 7 | merge of F1 and F2 |
| F4 | Task 8 | none (canonical checkout) | merge of F3 |

No lane edits another lane's files. Workers commit inside their worktree; `main` verifies and merges via `board_verdict` + `board_merge`.

---

### Task 1: Reviewer-seat wording and refusal assertion (F1)

**Files:**
- Modify: `plugins/board/src/gates/review-gate.js:7`, `:83`
- Modify: `plugins/board/test/review-gate-state.test.js:67-78`

**Interfaces:**
- Consumes: `createReviewGate({log}) → {beforeTool(event,data), afterTool(), pending()}`; `pendingReviewsFor(tasks,sessionId) → {own,total}`; authoritative `plugins/board/src/roles.js:36-40` (`reviewer: [...READ_TOOLS, "board_verdict"]`, comment `:36-39`) enforced by `roleGate` (`plugins/board/src/hooks.js:570-579`); `plugins/board/test/roles.test.js:31-63`, `:84-102`, `:196-201` deny reviewer `board_post`.
- Produces: gate comments/refusal text aligned with the role matrix, plus a test assertion that the refusal text omits `board_post`.

- [ ] **Step 1: Fix comment and refusal text**

At `plugins/board/src/gates/review-gate.js:7`, drop `post` from "a reviewer seat may read, execute, post and verdict, but not mutate." At `:83`, change the refusal text from `Read, execute, board_read, board_post, board_verdict only.` to `Read, execute, board_read, board_digest, board_task_list, board_task_metrics, board_verdict only.` Do not add `board_post` to `REVIEWER_DENIED` (`:23-33` stays unchanged).

- [ ] **Step 2: Assert omission in `test/review-gate-state.test.js:67-78`**

In the `context object role=reviewer refuses mutation and allows reads` test, assert that the refusal content for a denied tool does not contain `board_post` (e.g. `assert.doesNotMatch(out.content, /board_post/)`), keeping the existing loop that allows `board_post` at the review-gate layer only (layer separation tested at `:75-77`).

- [ ] **Step 3: Verify**

```bash
cd plugins/board && node --test test/review-gate-state.test.js test/roles.test.js
```

Expected: exit 0, no new failures.

**Review focus:** `roles.js` and `review-gate.js` agree that a reviewer has no `board_post`; the review-gate layer test still documents layer separation.

**Boundary:** no other `plugins/board/src` or `test` file in Task 1.

---

### Task 2: `review_wake` comments and config default test (F1)

**Files:**
- Modify: `plugins/board/src/hooks.js:483`, `:745`
- Modify: `plugins/board/src/liveness/escalation.js:196-197`
- Modify: `plugins/board/test/config.test.js:8-12`

**Interfaces:**
- Consumes: `loadConfig(ctx)` (`plugins/board/src/config.js:19`, `:31`), `plugins/board/config.json:22` (`"review_wake": true`), `plugins/board/src/liveness/escalation.js:199` (`if (cfg.review_wake !== true) return;`); tests `plugins/board/test/review-policy.test.js:81`, `:98-122`, `:124-132`, `plugins/board/test/review-wake.test.js:100`, `:115-122`, `plugins/board/test/review-transitions.test.js:332`.
- Produces: accurate opt-out comments and an assertion pinning the shipped default.

- [ ] **Step 1: Correct the three comments**

`plugins/board/src/hooks.js:483`: replace "never a chat wake (see review_wake)" with wording that review debt also rides `board_*` results while a chat wake is emitted by default (`review_wake: true`) and suppressed only when set to `false`. `plugins/board/src/hooks.js:745`: replace "review_wake (off by default)" with "review_wake (on by default)". `plugins/board/src/liveness/escalation.js:196-197`: replace "opt-in: no chat wake by default" with "on by default; set review_wake:false to suppress the chat wake". Do not change `:199` or `config.json:22`.

- [ ] **Step 2: Pin default in `test/config.test.js:8-12`**

Add `assert.equal(config.review_wake, true);` inside `test("defaults come from config.json with a single per-caller budget", ...)`.

- [ ] **Step 3: Verify**

```bash
cd plugins/board && node --test test/config.test.js test/review-policy.test.js test/review-wake.test.js test/review-transitions.test.js
```

Expected: exit 0, default assertion passes.

**Review focus:** comments now match `config.json:22`, `config.js:31` and `escalation.js:199`; no behavior or default flip.

**Boundary:** no other `plugins/board/src` or `test` file in Task 2.

---

### Task 3: Tool description/comment fixes (F1)

**Files:**
- Modify: `plugins/board/src/tools/index.js:34`
- Modify: `plugins/board/src/tools/tasks.js:356`, `:443`
- Modify (if adding description assertions): `plugins/board/test/tools.test.js`, `plugins/board/test/tasks.test.js`

**Interfaces:**
- Consumes: `registerTools` rate limiter (`src/tools/index.js:35-53`, `??6`/`??3`, `if (!(rateLimitPerMin > 0)) return false`), `config.json:19-20`, `plugins/board/test/tools.test.js:348`, `:397` (`rate_limit_per_min: 0` disables); `board_task_resume` accepted statuses (`src/tools/tasks.js:375-376`), `board_verdict` caller seats (`:465-496`), `plugins/board/test/tasks.test.js:155-172` (`create` ignores legacy `kind`/`review_of`).
- Produces: descriptions matching enforced behavior.

- [ ] **Step 1: `src/tools/index.js:34`**

Change "0/absent disables the check" to "0 disables the check (absent uses the 6/min, burst 3 defaults)".

- [ ] **Step 2: `src/tools/tasks.js:356` and `:443`**

`:356`: extend `board_task_resume` description from `stalled/failed/waiting/blocked` to `stalled/failed/waiting/blocked/review/cancelled` (matching `:375-376`). `:443`: replace `Main only:` on `board_verdict` with a description stating main or the task's seated reviewer on `review_state` may verdict (matching `:465-496`); do not change the implementation.

- [ ] **Step 3: Verify**

```bash
cd plugins/board && node --test test/*.test.js
```

Expected: exit 0; 320 tests, 315 pass, 0 fail, 5 skipped (`docs/development.md:9-14`).

**Review focus:** descriptions match enforced schemas/seats, no schema or gate behavior changed.

**Boundary:** F1 ends here; commit in worktree and report RESULT with exact test output.

---

### Task 4: `agents/asuka.md` memo usage and contradiction fixes (F2)

**Files:**
- Modify: `agents/asuka.md` (frontmatter tools plus body as listed)

**Interfaces:**
- Consumes: memo MCP tool surface `optimization/harness/memo_stub.py:24-33`, `plugins/opencode-memo/hooks.js:12-13`, `:23-28`, `:36-38`, `:92-96`, `:273-289`, `:296-348`, `:355-359`, `:421-454`, `plugins/opencode-memo/plugin.js:49-55`, `:70-74`, `:76-83`, `:92-104`, `plugins/opencode-memo/templates/hermes-block.md:1-5`; board contract `plugins/board/config.json:17-22`, `plugins/board/src/gates/status-gate.js:6-36`, `:95`, `:104`, `plugins/board/src/gates/review-gate.js:23-33`, `:89-99`, `plugins/board/src/gates/goal-nudge.js:4-15`, `plugins/board/src/tools/index.js:34-53`, `plugins/board/src/tools/board.js:154-165`, `:217-233`, `:259-270`, `:436-476`, `plugins/board/src/tools/tasks.js:108-149`, `:354-384`, `:465-496`, `plugins/board/src/tools/worktrees.js:110-147`, `plugins/board/src/roles.js:33-47`; `plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`.
- Produces: executable memo MCP instructions, one correction route (`memory_save` feedback), accurate board/gate/cache/shell/curator rules, and a final line map for F3 citations.

- [ ] **Step 1: Frontmatter and cached-prefix claims**

Verify frontmatter tool permissions match `agents/asuka.md:19-22` (`shell`, `edit`, `write`, `patch` deny), `:44` (exempt `skill_create` at `:153`) and the 15 `board_*` allows at `:23-37` while marking `board_task_attach` (`:201`, child-only per `:211`) and `board_merge` (`:207`, main-only) as not permitted for asuka. Narrow `:50` from byte-stable prompt cache to "this document is static"; qualify `:56` and `:474` as router-initiated history rewrite; extend `:52` to mention memo `REMIND_SEARCH` (`plugins/opencode-memo/hooks.js:36-38`), `skill_sync` (`:87`), Goal Headline (`:238`, `:198`) and injected blocks (`:52`).

- [ ] **Step 2: Memo usage block (`:74-79`, `:87`, `:132`, `:380-390`)**

Document: with the local memo MCP attached (`MEMO_ENDPOINT`, default `http://localhost:8000/mcp`, `MEMO_TOKEN`, `plugins/opencode-memo/hooks.js:12-13`), `execute` → `search({query:"memo"})` exposes `tools.memo_memory_search`, `tools.memo_memory_save`, `tools.memo_memory_delete`, `tools.memo_skill_sync`, `tools.memo_skill_get`, `tools.memo_skill_put`, `tools.memo_skill_update`, `tools.memo_skill_install` (`docs/architecture.md:96`, `optimization/harness/memo_stub.py:24-33`); `tools.skill_create({name,description,body})` is plugin-side (`plugins/opencode-memo/hooks.js:296-348`). When the local MCP is not running or unauthenticated, `onSessionStart` warns and returns `{stale:true,warning}` while the frozen orientation block still renders (`hooks.js:273-289`, `:260-269`, `plugin.js:49-55`, `:76-83`); persistent reads/writes and `skill_sync` are unavailable until the server starts — memo is still the valid durable store, not retired. Delete every `soul_write` reference at `:132`, `:380-382` and replace with `memory_save(type="feedback")` (`:390`, `optimization/MISSION.md:74`).

- [ ] **Step 3: Board contract, cadence and review pickup (`:191-238`, `:297-338`, `:344-348`)**

`:191`: correct "seventeen tools" to the 15 permitted for asuka and mark `:201`/`:207` not permitted; hand integration to main/operator at `:186`, `:229`, `:347-348`. `:199`: add `parent_task_id`, `review_mode`, `priority`, `worktree_key`, `role` (`tasks.js:108-149`). `:208`: `board_verdict` allows the seated reviewer or main fallback on `review_state` (`tasks.js:465-496`). `:215`: replace "A post never wakes" with "direct ASK/HOLD/VETO posts to a task or session wake that target" (`board.js:259-270`), while `to:"ALL"` posts do not wake. Add a "Cadence and post limits" subsection: STATUS due every 8 counted calls, mutating tools blocked at 16 unless `board_post`/`board_verdict` resets, repeat nudge after 4 more counted calls, `board_*` and `subagent` uncounted, `NO_COUNT={read,grep,glob,list,read_shell}`, `MUTATING={edit,write,patch,shell,subagent,task}`, 6 posts/min burst 3 (only `0` disables), `board_read` first on dedupe/unknown-recipient refusal (`status-gate.js:6-36`, `:63-104`, `config.json:17-20`, `tools/index.js:34-53`, `board.js:154-165`, `:217-233`). `:229-238`: goal nudge is advisory and triggers only on `board_task_create` (worker/default) or `board_merge`, with 12 constraints/200 chars and `source_prompt` 4000 chars (`goal-nudge.js:4-15`, `board.js:436-476`). `:293`: copy header verbatim from `board_task_list` and check active title/worktree before create. `:296-297`: narrow "no separate dispatch tool: none exists" to implementation workers, de-quote the verbatim user quote and remove the em dash (`:64`, `:528`, `:54`, `:72`). `:299`, `:308-309`: immutable header/no-reprompt on `Conflict` or existing active session; add `review` to `board_task_resume` statuses (`tasks.js:375-376`); resolve review/waiting with `board_task_resume`/`board_verdict`, never a prompt. `:317-322`: replace "On every worker RESULT or REVIEW READY wake" with polling `board_digest` after RESULT (review notice is a result footer, `review-policy.js:69-71`, `hooks.js:142-166`, `:744-758`); replace `kind="review"` with `parent_task_id` + `role:"reviewer"` metadata (`:136-139`); state exact gate scope (`MUTATING` excludes `board_post`/`board_verdict`, blocks only the caller's own task in `review_state` `requested|active`, reviewer has no `board_post` by `roles.js:36-40`). `:326-334`: `git log --oneline origin/main..HEAD`; drop `git -C` ban and misplaced `:338` `grep`/`awk` line.

- [ ] **Step 4: read_shell, curator and dispatch sidekicks (`:150-151`, `:417-426`, `:438-458`)**

`:150-151`: sync to `plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38` — read-only verbs in-process via `node:fs`, native `rg`/`git` read subcommands/`node --check` via `spawn(shell:false)`, default 10s timeout / 30s max, 32 KiB cap, one command per call. `:417-426`: mark `session_prompt`/`session_promote` oversight-only so `:296` has one dispatch path. `:438-458`: remove impossible `~/.config/opencode/skills/.archive/` move (`:454`) and `~/.config/opencode/.skill-audit.md` write (`:456`) under `:19-22`, `:44`, `:168`; delegate filesystem steps to a worker or return the audit inline.

- [ ] **Step 5: Verify stale markers and emit line map**

```bash
rg -n 'soul_write|kind="review"|A post never wakes|never busts the prompt cache|30s timeout|skills/\.archive|\.skill-audit\.md' agents/asuka.md; echo "exit=$?"
```

Expected: no matches (exit 1). Record final line numbers for `:19-37`, `:44-87`, `:132`, `:150-162`, `:191-238`, `:296-334`, `:344-348`, `:380-390`, `:417-458`, `:474` and hand the map to F3.

**Review focus:** read-only posture and frontmatter permissions unchanged except `skill_create` exemption wording; no false cached-prefix, soul_write, curator-write or `kind` claim survives; memo offline wording never says "retired".

**Boundary:** only `agents/asuka.md` in Task 4.

---

### Task 5: `docs/memory.md` and `plugins/opencode-memo/README.md` (F2)

**Files:**
- Modify: `docs/memory.md`
- Modify: `plugins/opencode-memo/README.md`

**Interfaces:**
- Consumes: `plugins/opencode-memo/plugin.js:32-35`, `:39-121`, `plugins/opencode-memo/hooks.js:12-13`, `:23-28`, `:36-38`, `:260-269`, `:273-289`, `:296-348`, `:355-359`, `:421-454`, `plugins/opencode-memo/templates/hermes-block.md:1-5`, `optimization/harness/memo_stub.py:24-33`, `opencode.json:50-65`, `docs/architecture.md:96`.
- Produces: exact memo tool list, invocation path, offline behavior, corrected citations.

- [ ] **Step 1: Rewrite `docs/memory.md:15-39` and fix citations**

Replace `soul_write` at `:17`, `:25` with `memory_save(type="feedback")`; remove dynamic injection / `MEMORY.md`-`USER.md` snapshot claims at `:34`, `:39` (frozen byte-stable per-session orientation plus once-appended reminders, `plugin.js:42-44`, `:76-83`, `hooks.js:446-454`; `plugin.js:53` passes no paths so `hooks.js:281-282` never writes those files); fix guard description `:35` (`hooks.js:424-428` sets `searched` for `memory_search` or `memory_save`, `put` for `skill_put` or `skill_create`); fix citations `:3`→`agents/asuka.md:68-70`, `:9`→`agents/asuka.md:70-142`, `:17`→`agents/asuka.md:132` / `:371-373`, `:36`→`agents/asuka.md:460-470`, `:37`→`:384-393`, `:38`→`:438-458` (recompute against final asuka from Task 4 if F2 merges sequentially in one lane). Add the memo tool block: `MEMO_ENDPOINT` default `http://localhost:8000/mcp`, `MEMO_TOKEN`; `execute → search({query:"memo"}) → tools.memo_<tool>` for all 8 tools; plugin-side `skill_create`; offline fail-open warning + frozen orientation with MCP reads/writes/skill sync unavailable until started.

- [ ] **Step 2: Fix `plugins/opencode-memo/README.md:6-11`, `:18-19`**

Remove the false `mcp.servers.memo` `opencode.json` snippet (`:6-11`; `opencode.json:50-65` has only `context7`, `grep_app`, `composio`; memo is plugin MCP at `MEMO_ENDPOINT` with Bearer `MEMO_TOKEN`, `plugin.js:32-35`, `hooks.js:12-13`, `:52-64`) and the `MEMORY.md`/`USER.md` snapshot claim (`:18-19`; `plugin.js:53`, `:76-83`, `hooks.js:260-269`). Document the frozen orientation block, offline warning and tool list.

- [ ] **Step 3: Verify**

```bash
rg -n 'soul_write|MEMORY\.md.*USER\.md|mcp\.servers\.memo|localhost:5000' docs/memory.md plugins/opencode-memo/README.md; echo "exit=$?"
python3 scripts/check-doc-changes.py
```

Expected: first grep no matches (exit 1); check-doc-changes exit 0.

**Review focus:** every tool name matches `memo_stub.py:24-33`; offline wording matches `hooks.js:273-289`; every citation resolves.

**Boundary:** F2 ends here; commit in worktree and report RESULT with the asuka final line map.

---

### Task 6: Board contract doc sync (F3, part 1)

**Files:**
- Modify: `docs/agents.md`, `docs/board.md`, `docs/swarm.md`
- Modify: `plugins/board/docs/TOOLS.md`, `plugins/board/docs/GATES.md`, `plugins/board/docs/HOOKS.md`, `plugins/board/README.md`

**Interfaces:**
- Consumes: final `agents/asuka.md` line map from F2; authoritative `plugins/board/src/roles.js:13-47`, `plugins/board/src/hooks.js:142-166`, `:570-579`, `:744-758`, `plugins/board/src/gates/review-gate.js:7`, `:23-33`, `:83`, `:89-99`, `:102-104`, `plugins/board/src/gates/status-gate.js:6-39`, `:63-104`, `plugins/board/src/tools/board.js:230-233`, `:259-270`, `plugins/board/src/tools/tasks.js:108-149`, `:354-384`, `:465-496`, `plugins/board/src/tools/worktrees.js:110-147`, `plugins/board/config.json:10`, `:17-22`, `plugins/board/src/config.js:19`, `:26-31`, `opencode.json:20-22`, `:35-46`.
- Produces: all 7 docs aligned with final asuka line numbers and plugin truth.

- [ ] **Step 1: `docs/agents.md`**

`:16`: replace "every board tool" with the 15 tools permitted for asuka and cite `agents/asuka.md:23-37` plus `:191`, `:201`, `:207`; keep global `webfetch`/`websearch` allow (`opencode.json:35-46`). `:27`: remove `explore` row (`opencode.json:20-22` disables it). `:40`: fix Goal attachment citation from `:27-28` / `:191` to final `agents/asuka.md` frontmatter and `:227-238` ranges. `:69`: remove `board_post` from the reviewer's allowed tools (`plugins/board/src/roles.js:36-40`, `plugins/board/test/roles.test.js:31-63`, `:84-102`, `:196-201`).

- [ ] **Step 2: `docs/board.md`**

`:82`: remove `kind` and replace with `parent_task_id`, `role:"reviewer"` (metadata) and `review_mode` (`plugins/board/src/tools/tasks.js:108-149`, `:136-139`, `test/tasks.test.js:155-172`). `:117`: state exact review gate scope (`MUTATING` excludes `board_post`/`board_verdict`, only caller's own task in `review_state` `requested|active`, reviewer seat has no `board_post`). `:119`: include `subagent` in non-counted tools (`status-gate.js:95`), keep 8/16 and +4 repeat (`:104`). Replace `:230-233` citation if `board.js:226` is cited (e.g. `docs/swarm.md:129`).

- [ ] **Step 3: `docs/swarm.md`**

`:24`: fix citation `:233-243` to final asuka Section 10 range (`:250-260` at HEAD, recompute). `:103`: add 8/16 STATUS gate and 6/min burst 3 post limit. `:109`: fix test runner lines to `cd plugins/board && node --test test/*.test.js` (`docs/development.md:9-14`). `:119`: remove `kind: "review"` → `parent_task_id` + `role:"reviewer"` and remove reviewer `board_post` claims. `:129`: fix `plugins/board/src/tools/board.js:226` → `:230-233` for dedupe/unknown recipient.

- [ ] **Step 4: `plugins/board/docs/` and `plugins/board/README.md`**

`TOOLS.md:18-26`: clarify conductor-only tools (`roles.js:33-47`, not "bound participant"). `:179-182`: delete `kind` (`:180`) and `review_of` (`:181`) rows, keep `parent_task_id` and `review_mode`. `:331-332`: align description/error "main only" with authorized caller (`tasks.js:465-496`). `GATES.md:38-42`: remove any reviewer `board_post` allowance wording; `:101`: replace `lastPostAt,lastNudgeAt` with `calls,blocked,nudgeCalls,seenPostAt` (`status-gate.js:39`); `:172-173` and `:175`, `:185`: include `roleGate` (`hooks.js:571`) in hook order and align clearing/debt wording with `review-gate.js:102-104` no-op and `status-gate.js:19` `RESET_TOOLS`. `HOOKS.md:16`: replace "14 `board_*` tools" with 17 (`roles.js:13-31`); `:31-37`: include `roleGate`; `:64-79`: fix `afterTool` claim (no-op in `review-gate.js:102-104`; `RESET_TOOLS` in `status-gate.js:19`) and "notice appended to result" → footer via `hooks.js:142-166`. `plugins/board/README.md:20-22`, `:208`, `:236-253`: align gate descriptions, 6/min burst 3 (only `0` disables), shared exact numbers and tool count 17.

- [ ] **Step 5: Verify**

```bash
rg -n 'reviewer.*board_post|kind.*review|review_of|lastPostAt|lastNudgeAt|14 .*board_\*' docs/agents.md docs/board.md docs/swarm.md plugins/board/docs/TOOLS.md plugins/board/docs/GATES.md plugins/board/docs/HOOKS.md plugins/board/README.md; echo "exit=$?"
```

Expected: no false matches (exit 1), except legitimately scoped negative statements; review each hit.

**Review focus:** no reviewer `board_post` claim, no `kind`/`review_of`, no nonexistent status fields, all asuka citations recomputed against F2 final lines.

**Boundary:** only the 7 files in Task 6.

---

### Task 7: Remaining docs and README sync (F3, part 2)

**Files:**
- Modify: `docs/configuration.md`, `docs/development.md`, `docs/architecture.md`, `docs/optimization-harness.md`, `README.md`

**Interfaces:**
- Consumes: final `agents/asuka.md` line map from F2; `plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`, `plugins/board/src/config.js` (`OPENCODE_BOARD_DIR`), `plugins/board/README.md:84-86`, `:196-198`, `plugins/opencode-memo/plugin.js:32-35`, `opencode.json:50-65`, `docs/architecture.md:96`.
- Produces: accurate `read_shell`, env var, memo MCP and citation claims.

- [ ] **Step 1: Fix `read_shell` and env var claims**

`docs/configuration.md:50`: state 10s default / 30s max, read-only verbs in-process, native `rg`/`git` read subcommands/`node --check` via `spawn(shell:false)` (`plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`); `:52` already cites `OPENCODE_BOARD_DIR` correctly. `docs/development.md:70-71`: replace "universal in-process verbs" and "30s timeout" with the same split and 10s/30s; `:72`: replace `BOARD_ADMISSION_LOG` env var with `OPENCODE_BOARD_DIR` (board dir) and cite `BOARD_ADMISSION_LOG`/`BOARD_HOOK_TRACE_LOG` only as log overrides (`plugins/board/README.md:196-198`). `docs/optimization-harness.md:98`: replace "universal in-process verbs, `shell:false`, 30s timeout" with in-process read verbs + `spawn(shell:false)` native verbs, 10s default / 30s max.

- [ ] **Step 2: Fix memo and citation claims**

`docs/architecture.md:90`: recompute any asuka citation against final F2 lines; `:96`: keep exact memo plugin MCP default `http://localhost:8000/mcp` / `MEMO_TOKEN` and `execute → search({query:"memo"}) → tools.memo_<tool>` path, plus offline fail-open note. `docs/optimization-harness.md:53`: remove `BOARD_ADMISSION_LOG` from the immutable/invariant list if it is not a real config key, or mark it as a log-path override only. `README.md`: sync any `agents/asuka.md:line` citations or stale memo/gate claims against final F2 lines.

- [ ] **Step 3: Verify all citations and stale markers**

```bash
python3 scripts/check-doc-changes.py
git diff --check
rg -n 'BOARD_ADMISSION_LOG|30s timeout|soul_write|mcp\.servers\.memo|kind: "review"|review_of' docs/configuration.md docs/development.md docs/architecture.md docs/optimization-harness.md README.md; echo "exit=$?"
```

Expected: check-doc-changes and diff check exit 0; remaining `BOARD_ADMISSION_LOG` hits only as log-path overrides in `docs/development.md:72`, `docs/optimization-harness.md:53` or removed.

**Review focus:** exact `path:line` citations into final asuka and plugin source; no false read_shell or memo claim.

**Boundary:** F3 ends here; commit in worktree and report RESULT with citation audit counts.

---

### Task 8: Canonical verification and push (F4, main-only)

**Files:** none (canonical `/home/h/.config/opencode` after `board_verdict` + `board_merge` of F1, F2, F3)

**Interfaces:**
- Consumes: merged canonical tree; `scripts/check-doc-changes.py:10-41` behavior-file patterns; `docs/development.md:9-14` canonical board test command; `plugins/board/src/tools/worktrees.js:110-147` main-only merge contract.
- Produces: recorded acceptance output and fast-forward `origin/main`.

- [ ] **Step 1: Canonical test suite**

```bash
cd plugins/board && node --test test/*.test.js
```

Expected: exit 0, 320 tests, 315 pass, 0 fail, 5 skipped (`docs/development.md:9-14`).

- [ ] **Step 2: Doc check, diff check and stale-marker sweep**

```bash
python3 scripts/check-doc-changes.py
git diff --check
rg -n 'soul_write|kind: "review"|kind="review"|review_of|review_wake \(off by default\)|lastPostAt|lastNudgeAt|14 .*board_\*|every board tool|mcp\.servers\.memo|MEMORY\.md.*USER\.md' agents/ docs/ README.md plugins/opencode-memo/README.md plugins/board/docs/ plugins/board/README.md; echo "exit=$?"
```

Expected: check-doc-changes and diff check exit 0; stale-marker sweep only negative/diagnostic mentions, zero false claims.

- [ ] **Step 3: Citation audit and push**

Check every `path:line` citation on edited lines against the final tree (file exists, line in range, intended content). Verify `git status --porcelain=v1 -b` is clean and fast-forward, then `git push origin main` (no force push, no rewrite).

Expected: `## main...origin/main` with no `[ahead ...]`.

**Review focus:** acceptance commands reproduced verbatim with exact pass/fail counts; no unverified claim in the final report.

**Boundary:** F4 ends the effort; no follow-up tasks.
