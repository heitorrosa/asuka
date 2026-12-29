# Configuration

Three config files matter, all at the repo root (installed to `~/.config/opencode/`): `opencode.json`, `cli.json` and `acp.jsonc`.

## opencode.json

The host configuration (`opencode.json:1-66`):

| Field | Value | Why it matters |
| --- | --- | --- |
| `shell` | `bash` | Every shell tool runs bash (present on both platforms); `read_shell` uses in-process `node:fs` verbs and `spawn(shell:false)` for native read binaries. |
| `plugins` | `superpowers`, `billion-context`, `@dietrichgebert/ponytail` | Registry plugins only; local plugins under `plugins/` autoload and are not listed. |
| `default_agent` | `asuka` | The router is the session's primary agent. |
| `experimental.subagent_depth` | `2` | A subagent may spawn one level further (worker -> reviewer). |
| `agent.build` / `agent.plan` / `agent.explore` | `disable: true` | The built-in build, plan and explore agents are off. |
| `agents.general.permissions` | `external_directory: allow` | `general` is the fallback specialist that may read outside the project. |
| `permissions` | `webfetch: allow`, `websearch: allow` | Web access is allowed globally (`opencode.json:35-46`); specialist frontmatters may still narrow it. |
| `compaction.auto` | `false` | No automatic compaction; compression is a manual step. |

### MCP servers

`mcp.servers` declares exactly three remote servers (`opencode.json:50-65`):

- `context7` - remote, `https://mcp.context7.com/mcp`; library docs.
- `grep_app` - remote, `https://mcp.grep.app`; GitHub code search.
- `composio` - remote, `https://connect.composio.dev/mcp`.

Memo is not declared here; it is a local plugin MCP served by `plugins/opencode-memo` (`plugins/opencode-memo/plugin.js:32-35`, default `http://localhost:8000/mcp`, Bearer `MEMO_TOKEN`).

### Permissions

Permissions are either an object of action -> `allow`/`deny` (agent frontmatter, as in `agents/*.md`) or a list of `{action, resource, effect}` rules (`opencode.json:35-46`). The global rule allows `webfetch` and `websearch`; agent frontmatters narrow the rest: the router is read-only plus board, `read_shell` and web access (`agents/asuka.md:9-37`), workers get edit and shell (`agents/worker.md:8-19`), reviewers get nothing that mutates (`agents/reviewer.md:7-22`).

## cli.json

UI preferences only (`cli.json:1-25`): animations, session sidebar mode, scrollbar, submit scroll, thinking display (`hide`), markdown rendering, grouping, verbosity (`low`), tab mode, terminal title, devtools (`false`) and prompt image preview (`false`). None of it changes agent behavior.

## acp.jsonc

Compression settings for the billion-context plugin (`acp.jsonc:1-21`): `maxContextLimit` 55%, `minContextLimit` 20%, nudge growth thresholds, `nudgeFrequency` 9, `iterationNudgeThreshold` 24, `minCompressRange` 3000, `preserveRecentMessages` 5, `preserveRecentTokens` 4000, and `lastSegmentSoftBlock`. `pruneNotification` is off.

## Models

No model is pinned in this repo. The router runs on the session's primary model; a task may carry its own model in the brief only when the charter names it, and a worker never switches model mid-attempt without a board post ("Model" in `agents/asuka.md`). Provider credentials and model selection come from the host environment, not from these files.

## Cross-platform notes

The harness is one cross-platform config; Windows and Linux behave the same:

- `read_shell` splits read-only verbs by platform: `ls`, `cat`, `head`, `tail`, `wc`, `stat`, `test -e|-f|-d|-s <path>` and the cmdlet aliases `Get-ChildItem`/`Get-Content`/`Get-Item`/`Test-Path` run in-process via `node:fs`; native `rg`, `node --check <file>` and `git` read subcommands (`status|diff|log|show|branch|rev-parse|ls-files|grep`) run via `spawn(shell:false)` with an argument array (`plugins/read-shell/allowlist.js:6-9`, `:13-15`, `:17-38`, `:354-407`, `:474-482`). One command per call, 10s default / 30s max timeout, 32 KiB output cap; no pipes, `;`, `&&`, `||`, redirects, write verbs or `tail -f`.
- `shell: bash` where bash exists on either platform.
- Paths default under `os.homedir()`: `<home>/.local/share/opencode/board`, overridden by `OPENCODE_BOARD_DIR` (`plugins/board/README.md:84-86`); `BOARD_ADMISSION_LOG` and `BOARD_HOOK_TRACE_LOG` override the two log paths (`plugins/board/README.md:196-198`); temp files use `os.tmpdir()`.
- Scripts are Python 3 (`scripts/*.py`, standard library only); run them with `python3` on POSIX and `python` on Windows.
