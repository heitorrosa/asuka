# Goal-layer and concurrency implementation plan (2026-12-27)

Goal headline (board `ses_d4a019038ffebQk0ow5q2ZHfPo`, v1): "Ship current Asuka + plugin docs and Goal-layer/concurrency updates to origin/main". Constraints: preserve read-only `asuka`, header + `board_task_attach`, role matrix, review/status gates, main-only verdict/merge, memo single-writer, `question` tool, allowlisted `read_shell`; keep `max_workers` 8 with staged 3-to-8 dispatch and depth-2 Asuka orchestration; keep `node --test test/*.test.js` and `python3 scripts/check-doc-changes.py` green; verify every lane's acceptance command and output counts before `board_verdict` and `board_merge`.

This is the implementation record for the four landed dependency lanes plus the final documentation alignment lane. All code is already on `main` at `4c4912419e1e13ea6379383f8a6dea164590150b`; the plan states the exact files, interfaces, lane boundaries and acceptance commands so the design is auditable.

## Literature synthesis (one line)

Four-article comparison recorded on the board: METR's control assessment supports a main-only append-only control surface with tamper-evidence and observable side effects while warning against agent-controlled request paths and human-review bottlenecks; Anthropic's emerging multiagent systems supports explicit ownership and verifiable completion while warning about conformity and correlated cascades; multi-agent political economy supports first-claim/quotas while warning about rule proliferation; multi-agent governance supports prescriptive ownership and verbatim evidence boards while warning about superseded rules and herding — hence versioned constraints, main-only goal writes and never agent-written rules (`references/metr/01-anthropic-control-assessment.md`, `references/anthropic/02-patterns-and-problems-in-emerging-multiagent-systems.md`, `references/anthropic/03-multi-agent-political-economy.md`, `references/anthropic/04-political-economy-of-multi-agent-governance.md`).

## Lane boundaries and exact files

| Lane | Scope | Files / interfaces |
| --- | --- | --- |
| Cfg (config + prompts) | `agents/*.md`, `opencode.json`, `docs/swarm.md` | Global `webfetch`/`websearch` allow in `opencode.json:35-46`, three MCP servers in `opencode.json:50-65`, staged 3-to-8 dispatch and depth-2 routing in `agents/asuka.md:282` |
| G1 (Goal core) | `plugins/board/src/tools/board.js`, `src/tools/context.js`, `src/tools/index.js`, `src/roles.js`, tests | `board_goal_set`, `board_goal_amend`: main-only (`senderOf(root, sessionID) === "main"`), `expected_version` guard, `goal.version` increment; `GOAL_MAX_CONSTRAINTS = 12`, `GOAL_MAX_CONSTRAINT_CHARS = 200`, `normalizeConstraints`, `normalizeBoard` |
| G2 (goal version stamping) | `plugins/board/src/tasks/index.js`, `src/tasks/rules.js`, `src/tools/digest.js`, `src/tools/tasks.js`, tests | `goal_version` stamped on task create and attempt open; `ACTIVE_STATUSES`, `goalStale(task, state)`, `goal_stale` field in `board_digest` and `board_task_list`; `effectivePriority` with 60 s aging floored at `-1`; lazy-deletion min-heap in `promoteReady` ordered by `(effectivePriority, seq, id)`; `priority` integer `0..2` (default `1`) |
| M (memo / frozen headline) | `plugins/board/src/digest.js`, `src/hooks.js`, `docs/memory.md`, tests | `renderGoalBlock(goal)` renders `## Goal (v<N>)` with verbatim headline and up to 12 constraints; `frozenGoalText` caches per `(root, goal.version)` up to `GOAL_CACHE_MAX = 64` and appends a separate byte-stable system block in `event.system`; `plugins/board/README.md:86` board dir and `docs/memory.md` path fix |
| Docs alignment (this lane) | Owned docs only; no edits to `agents/*.md`, `opencode.json`, `plugins/board/src/**`, `plugins/board/test/**`, `docs/swarm.md`, `docs/memory.md` | `README.md`, `docs/README.md`, `docs/agents.md`, `docs/architecture.md`, `docs/board.md`, `docs/configuration.md`, `docs/development.md`, `docs/optimization-harness.md`, `docs/TESTING.md`, `plugins/board/README.md`, `scripts/check-doc-changes.py`, this plan |

## Interfaces to preserve

- `[<task-id>;<worktree-id>]` first prompt line and `board_task_attach(header)` first tool call; ACK is posted by the board, never by a child.
- `asuka` remains the sole read-only primary router; `read_shell` remains allowlisted with `shell:false`, one command per call, 30 s timeout and 32 KiB cap; specialists keep their frontmatter permission matrix.
- Review/status gates, reviewer seat independence (no self-review), main-only `board_verdict` and `board_merge`, memo single-writer, `question` tool, docs/test lockstep.
- `max_workers` 8 (`plugins/board/config.json:2`, `plugins/board/src/config.js:11`), staged 3-to-8 dispatch, `experimental.subagent_depth: 2`.

## Acceptance commands and measured baseline

```
python3 scripts/check-doc-changes.py
cd /home/h/.config/opencode/plugins/board && node --test test/*.test.js
rg -n '<four stale-claim markers>' README.md docs plugins/board/README.md
```

The third command's four markers are an obsolete MCP server, an obsolete local endpoint, a global web-deny claim and a removed skill path (not quoted verbatim so the check itself stays clean).

Expected and reproduced: doc check exit 0 (`No behavior-changing files modified`); Node v26.15.1 `tests 320`, `pass 315`, `fail 0`, `skipped 5`, `duration_ms 8638.148561`; stale-claim check exit 1 with zero matches. Full counts and check contract are in [TESTING.md](../../TESTING.md).
