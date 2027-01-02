# Setup and verification

## Install

Copy this repository into your OpenCode config directory:

```
cp -r asuka ~/.config/opencode
```

Then restart OpenCode so it picks up the agents, plugins, and skills. Local plugins under `plugins/` autoload; only registry packages are listed in `opencode.json`.

## Config files

All config files live at the repo root and install to `~/.config/opencode/`:

| File | Role |
| --- | --- |
| `opencode.json` | Host config: `shell: bash`, `default_agent: asuka`, `experimental.subagent_depth: 2`, built-in `build`/`plan`/`explore` disabled, global `webfetch`/`websearch` allow, global `opencode_session_create`/`opencode_session_prompt`/`subagent` deny, hidden `board-dispatcher` subagent (`subagent` allow only), `compaction.auto: false`, registry plugins and three remote MCP servers (`context7`, `grep_app`, `composio`). |
| `cli.json` | UI preferences only (animations, sidebar, thinking hidden, verbosity low, devtools off, `session.image_preview: true`, `prompt.image_preview: false`); no agent behavior changes. |
| `billion-context.json` | Compression config, stored at the repo root and symlinked at `~/.config/billion-context/billion-context.json`. `compress` values: `modelContextLimit` 256000, `maxContextLimit` `"27.34%"`, `emergencyThresholdPercent` `"95%"`, `nudgeGrowthTokens` 20000, `minCompressRangeChars` 5000, `preserveRecentMessages` 5, `preserveRecentTokens` 4000. |

Scripts under `scripts/` are Python 3 standard library only: `python3` on POSIX, `python` on Windows.

## Verification

Board plugin suite (Node built-in runner, no dependencies; state isolated in a temporary `OPENCODE_BOARD_DIR`):

```
cd plugins/board && node --test test/*.test.js
```

Measured on the current tree (Node v26.15.1): `tests 363`, `pass 358`, `fail 0`, `cancelled 0`, `skipped 5`, `todo 0`, `duration_ms 26452.622984`. Tests never import `src/index.js` and do not cover real `git worktree` creation, host hook delivery or cross-process lock contention; see `plugins/board/docs/TESTING.md`.

Doc-change lockstep check:

```
python3 scripts/check-doc-changes.py
```

Measured: exit 0 with `No behavior-changing files modified. Documentation checks not required.` It diffs `HEAD~1..HEAD` and fails when a behavior file (`src/*.ts`, `commands/*.md`, `skills/*/*.md`) changes without a doc update (`README.md`, `INSTALL.md`, `wiki/`, `docs/`).

## GUI web viewer

`plugins/gui/web/server.mjs` is a dependency-free Node proxy serving the
standalone read-only board page at `http://127.0.0.1:4317` (`node
plugins/gui/web/server.mjs`). Env vars: `PORT` (default `4317`),
`OPENCODE_URL` (default `http://127.0.0.1:49374`), and `OPENCODE_PASSWORD`
(else read from `~/.config/opencode/service.json`). See
`plugins/gui/README.md#web-viewer`.

For the dispatch protocol and board tools, see [swarm.md](swarm.md) and [board.md](board.md).
