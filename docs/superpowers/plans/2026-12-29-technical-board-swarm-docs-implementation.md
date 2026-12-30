# Technical board and swarm docs implementation plan (2026-12-29)

## Goal and constraints

Execute goal v12 for the two technical architecture pages only: rewrite `docs/board.md` (`docs/board.md:1-41`) and `docs/swarm.md` (`docs/swarm.md:1-3`) as citation-backed architecture docs matching `references/dsh-superagent/01-architecture.md:1-97`. Goal v12 explicitly overrides goal v11's internals boundary for these two files; plugin internals remain authoritative in `plugins/board/docs/TOOLS.md:1`, `plugins/board/docs/GATES.md:1` and `plugins/board/docs/HOOKS.md:1`. Design source of truth: `docs/superpowers/specs/2026-12-29-technical-board-swarm-docs-design.md:1-53`.

Docs only. Do not edit `README.md`, `docs/setup.md`, `agents/`, `plugins/`, `scripts/`, `references/`, `docs/superpowers/specs/` or `docs/superpowers/plans/`. Do not push from a writer lane; push is the final canonical lane's job via `board_merge` and `git ls-remote origin HEAD`.

## Shared writer contract

Both writer lanes produce: exactly one H1 title, `##` sections only, zero `###`, no frontmatter, `## Strengths`, `## Weaknesses` and `## Open questions` at the end, and two balanced fenced `mermaid` blocks (`flowchart LR` in one, `sequenceDiagram` or `stateDiagram` in the other). Every repo claim carries an inline backticked repo-relative `path:line` or `path:line-line` anchor that resolves in the worktree; no absolute `/home/h/.config/opencode` path:line citations, no CDN URLs, no `.mmd` references. Diagram labels stay quoted with `<br/>` line breaks and carry no `path:line` text; citations live in adjacent prose. Preserve the relative links already present in `docs/board.md:41` (`setup.md`, `../assets/swarm-run.gif`, `../assets/swarm-run.html`, `../plugins/board/docs/TOOLS.md`, `../plugins/board/docs/GATES.md`, `../plugins/board/docs/HOOKS.md`) and `docs/swarm.md:3` (`../assets/swarm-run.gif`, `../assets/swarm-run.html`, `setup.md`, `board.md`), and the inbound links `agents/asuka.md:78`, `plugins/board/README.md:58`, `plugins/board/docs/REFACTOR.md:11`.

Per-lane self-check before reporting done: `python3 scripts/check-doc-changes.py` exits 0, `git --no-pager diff --check` is empty, shape check passes (headings, fences, anchors resolving, no canonical absolute citations), and relative links from the edited file resolve.

## Lane 1 — docs/board.md only

Exclusive write scope: `docs/board.md`. Sections: `## Overview`, `## Tool surface and roles`, `## Persistence and locking`, `## Goal state and cached context`, `## Task records and legal transitions`, `## Gates, admission and liveness`, `## Strengths`, `## Weaknesses`, `## Open questions`.

Content to document with verified anchors:
- 17 `BOARD_TOOLS` (`plugins/board/src/roles.js:13-31`), four role scopes (`:33-47`) including reviewer's `board_post` denial (`:36-40`), `toolsForRole` (`:74`), `identityRole` bound to identity only (`:100-108`), `headerFor` (`plugins/board/src/ids.js:27-28`).
- Tool constructors: `plugins/board/src/tools/board.js:75,122,307,375,426,499`; `plugins/board/src/tools/tasks.js:101,208,238,324,353,386,440`; `plugins/board/src/tools/worktrees.js:96,151`; `plugins/board/src/tools/digest.js:7`; `plugins/board/src/tools/metrics.js:47`.
- Store files `<root>.json`, `<root>.tasks.json`, `<root>.metrics/`, `bind.json` (`plugins/board/src/store.js:147-155,226`), atomic write (`:185`), blank board/tasks (`:33,37`), cursors (`:117,123`), authorization (`:242,285`), `withLock` lease (`plugins/board/src/store.js:393` with `plugins/board/src/config.js:38` 30 s lease and `plugins/board/src/config.js:12-15` 20 ms × 250 retry / 10 s stale; `ELOCKED` at `plugins/board/src/store.js:417`), 1 MB rotation (`plugins/board/src/load-state.js:23,26-44,48`).
- Goal caps 12 constraints/200 chars, `source_prompt` 4000 chars, 12×200 expansion items (`plugins/board/src/tools/context.js:46-50,64-79`), `renderGoalBlock` (`plugins/board/src/digest.js:95-114`), `(root, goal.version)` cache (`plugins/board/src/hooks.js:327-347`), advisory `GOAL SUGGESTED` (`plugins/board/src/gates/goal-nudge.js:4-15`).
- 13 `STATUSES` (`plugins/board/src/tasks/rules.js:5-17`), `REVIEW_STATES` and `REVIEW_MODES` (`:23-24`), `MSG_TYPES` (`:94`), `effectivePriority` (`:220`), `wouldCycle` (`:234`), `promoteReadyFromState` (`plugins/board/src/tasks/index.js:93`). Legal mutations only: `create` (`plugins/board/src/tasks/index.js:163`, cycle guard `:226`), `admit` (`:446-482` checks header, authorization, worktree, deps and per-caller slot at `:467`), `attach` (`:557-579`), `transition` (`:582-615`), `release` (`:618-640`); review park via `resultReviewPlan` (`plugins/board/src/tools/board.js:45-65`), `timeoutReviews` (`plugins/board/src/liveness/tick.js:24-69`), `board_verdict` (`plugins/board/src/tools/tasks.js:440-532`).
- Gates `MUTATING`, `NO_COUNT`, `STATUS REQUIRED` and counted predicate (`plugins/board/src/gates/status-gate.js:16,22,78,95`), `REVIEWER SEAT`, `REVIEW REQUIRED` (`plugins/board/src/gates/review-gate.js:23-33,79,93`), hook order `execute.before` (`plugins/board/src/hooks.js:509`), `execute.after` (`:645`), context hook (`:860`), scheduler tick (`plugins/board/src/scheduler.js:15,60`), `config.json` defaults (`plugins/board/config.json:2,7,17-20`).
- Diagrams: `flowchart LR` mapping the 17 tools through hook gates into the four store files; `stateDiagram` containing only the legal task transitions listed above, with no invented edges.
- Honest `## Open questions` must note the `agents/reviewer.md:21` vs `plugins/board/src/roles.js:36-40` divergence and that the fail-closed role matrix wins.

## Lane 2 — docs/swarm.md only

Exclusive write scope: `docs/swarm.md`. Sections: `## Overview`, `## The 12-frame lifecycle`, `## Prompt to frozen goal`, `## Planner fan-out and dispatch`, `## Parallel work and board protocol`, `## Review, verdict and integration`, `## Supervision and limits`, `## Strengths`, `## Weaknesses`, `## Open questions`.

Content to document with verified anchors:
- 10-step router sequence (`agents/asuka.md:184-195`), worker attach-first (`agents/worker.md:30-34`), `board_task_attach` fallback and ACK (`plugins/board/src/tools/tasks.js:238-322`), `resultReviewPlan` on worker `RESULT` (`plugins/board/src/tools/board.js:45-65`, `plugins/board/src/admission/index.js:400-473`), review pickup (`agents/asuka.md:329-336`), `board_verdict` authority and evidence (`plugins/board/src/tools/tasks.js:440-532`), `board_merge` (`plugins/board/src/tools/worktrees.js:96-149`), final report (`agents/asuka.md:532-542`).
- Goal freeze, `## Goal (v<N>)` render (`plugins/board/src/digest.js:95-114`) and `board_goal_amend` version increment (`plugins/board/src/tools/board.js:499`).
- Admission and liveness: `createAdmission` (`plugins/board/src/admission/index.js:186`), `beforeTool` prompt rewrite and `ELOCKED` 50 ms retry (`:204-230`, `:360-400`), `afterTool` (`:400-473`), `boardBlock` (`plugins/board/src/admission/brief.js:6-18`), liveness modules (`plugins/board/src/liveness/index.js:28`, `plugins/board/src/liveness/events.js:70`, `plugins/board/src/liveness/flags.js:7`, `plugins/board/src/liveness/escalation.js:64,86`, `plugins/board/src/liveness/tick.js:26-69,88`), 1 MB rotation (`plugins/board/src/load-state.js:23,48`).
- Diagrams: `flowchart LR` of the actors (`You`, `asuka router`, planner/worker sessions, reviewer, `main`, `origin/main`) against the append-only board column reflecting the 12 frames; `sequenceDiagram` for one task from charter and goal through dispatch, STATUS/ASK/RESULT, review verdict and merge.
- Honest `## Open questions` must note the goal-v12 push asymmetry: `agents/asuka.md:391` forbids pushing unvalidated changes and no plugin tool pushes, while goal v12 assigns push to the verification lane.

## Exact anchor discipline and false-claim guards

Brief line numbers are stale for several tool files (off by 2 or more); every anchor listed in this plan was verified against worktree HEAD `88d26cf` and must be re-verified by each writer before use. Do not assert that `max_workers=8` (`plugins/board/config.json:2`) is global concurrency: `runningCountTree(state, caller)` at `plugins/board/src/tasks/index.js:467` and `:510-520` scopes it to the caller's dispatch subtree, matching `plugins/board/src/tools/digest.js:24-30`. Do not attribute a `git push` to any tool: `agents/asuka.md:391` and `docs/board.md:31` make push a router duty. Do not claim task `role` changes authority: it is metadata only (`plugins/board/src/tasks/rules.js:39-40`; `plugins/board/src/roles.js:100-108`). Do not cite `docs/superpowers/specs/*` or `docs/superpowers/plans/*` from `docs/board.md` or `docs/swarm.md`; those historical docs are intentionally excluded from the current-surface link check.

## Lane 3 — canonical verification and push

Run only after both writer lanes finish, on the canonical checkout, in order:
1. `python3 scripts/check-doc-changes.py` — expect exit 0 and `No behavior-changing files modified. Documentation checks not required.`
2. `cd plugins/board && node --test test/*.test.js` — expect green; baseline recorded at `docs/setup.md:34-37` and reproduced in this worktree as `tests 342`, `pass 337`, `fail 0`, `cancelled 0`, `skipped 5`, `todo 0`.
3. Relative-link check across `README.md`, `docs/*.md`, `agents/asuka.md`, `plugins/board/README.md` and `plugins/board/docs/*.md` — expect zero broken links. `README.md:9-13` must contain no `docs/` links and no Mermaid.
4. Shape check on both rewritten docs: H1 + `##` only, zero `###`, balanced `mermaid` fences with valid diagram headers, zero CDN or `.mmd`, zero canonical `/home/h/.config/opencode` path:line citations, every backticked `path:line` resolving, and `## Strengths` / `## Weaknesses` / `## Open questions` present.
5. `git --no-pager diff --check` — expect exit 0 and empty output; `git status --short` — expect only `docs/board.md` and `docs/swarm.md` modified.
6. Commit the two files on the task worktree branch with a clear docs-only message, then integrate via `board_merge` to `origin/main` and confirm `git ls-remote origin HEAD` moved.

## Acceptance matrix

| Check | Command | Pass condition |
| --- | --- | --- |
| Doc-change gate | `python3 scripts/check-doc-changes.py` | exit 0, no behavior-changing files |
| Whitespace | `git --no-pager diff --check` | exit 0, empty output |
| Board tests | `cd plugins/board && node --test test/*.test.js` | 0 fail; 337 pass / 5 skipped baseline |
| Links | relative-link check over README, docs, agents, plugins/board docs | 0 broken |
| Shape | heading / fence / citation / canonical-path check | 0 violations |
| Scope | `git status --short` | only `docs/board.md` and `docs/swarm.md` |
| Integration | `board_merge` + `git ls-remote origin HEAD` | `origin/main` advanced |
