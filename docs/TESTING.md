# Testing

Acceptance commands for this harness, with the measured baseline after the Goal-layer and concurrency lanes landed on `4c49124`.

## Board plugin suite

Dependency-free Node built-in test runner (`node:test` + `node:assert`). Tests import service modules directly, never `src/index.js`, and isolate filesystem state in a temporary `OPENCODE_BOARD_DIR`.

```
cd /home/h/.config/opencode/plugins/board && node --test test/*.test.js
```

Measured on Node v26.15.1 (5 skipped are environment/feature-gated tests):

```
ℹ tests 320
ℹ suites 0
ℹ pass 315
ℹ fail 0
ℹ cancelled 0
ℹ skipped 5
ℹ todo 0
ℹ duration_ms 8638.148561
```

The same suite run from the worktree copy or `plugins/board` gives the same counts. Coverage excludes real `git worktree` creation, OpenCode host hook delivery and cross-process lock contention; see [plugins/board/docs/TESTING.md](../plugins/board/docs/TESTING.md) for the isolation rules and test-file map.

## Documentation lockstep check

```
python3 scripts/check-doc-changes.py
```

On POSIX use `python3`, on Windows `python`. It diffs `HEAD~1..HEAD` and fails when a behavior file (`src/*.ts`, `commands/*.md`, `skills/*/*.md`) changes without a doc update (`README.md`, `INSTALL.md`, `wiki/`, `docs/`). Baseline: exit 0 with `No behavior-changing files modified. Documentation checks not required.`

## Stale-claim check

The exact `rg` check from the brief searches `README.md`, `docs` and `plugins/board/README.md` for four stale markers: an obsolete MCP server, an obsolete local endpoint, a global web-deny claim, and a removed skill path.

Baseline: exit 1, zero matches (the regex itself is not quoted here so the check stays clean).

## Plan document

[Superpowers implementation plan](superpowers/plans/2026-12-27-goal-layer-implementation.md) records the exact files, interfaces, lane boundaries and acceptance commands for this Goal-layer + concurrency work.
