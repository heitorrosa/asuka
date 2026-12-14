# Configuration

Three config files matter, all at the repo root (installed to `~/.config/opencode/`): `opencode.json`, `cli.json` and `acp.jsonc`.

## opencode.json

The host configuration (`opencode.json:1-70`):

| Field | Value | Why it matters |
| --- | --- | --- |
| `shell` | `bash` | Every shell tool runs bash (present on both platforms); universal `read_shell` verbs need no shell. |
| `plugins` | `superpowers`, `billion-context`, `@dietrichgebert/ponytail` | Registry plugins only; local plugins under `plugins/` autoload and are not listed. |
| `default_agent` | `asuka` | The router is the session's primary agent. |
| `experimental.subagent_depth` | `2` | A subagent may spawn one level further (worker -> reviewer). |
| `agent.build` / `agent.plan` / `agent.explore` | `disable: true` | The built-in build, plan and explore agents are off. |
| `agents.general.permissions` | `external_directory: allow` | `general` is the fallback specialist that may read outside the project. |
| `permissions` | `webfetch: deny`, `websearch: deny` | Web access is denied globally; the researcher agent and the donsetch MCP server are the paths around it. |
| `compaction.auto` | `false` | No automatic compaction; compression is a manual step. |

### MCP servers

`mcp.servers` declares four servers (`opencode.json:50-68`):

- `donsetch` - local, `npx -y donsetch mcp`; web fetch, search, crawl, screenshots.
- `context7` - remote, `https://mcp.context7.com/mcp`; library docs.
- `grep_app` - remote, `https://mcp.grep.app`; GitHub code search.
- `composio` - remote, `https://connect.composio.dev/mcp`.

### Permissions

Permissions are either an object of action -> `allow`/`deny` (agent frontmatter, as in `agents/*.md`) or a list of `{action, resource, effect}` rules (`opencode.json:35-46`). The harness denies by default at the edges and allows narrowly: the router is read-only plus board and `read_shell`, workers get edit and shell, researchers get the web, reviewers get nothing that mutates.

## cli.json

UI preferences only (`cli.json:1-25`): animations, session sidebar mode, scrollbar, submit scroll, thinking display (`hide`), markdown rendering, grouping, verbosity (`low`), tab mode, terminal title, devtools (`false`) and prompt image preview (`false`). None of it changes agent behavior.

## acp.jsonc

Compression settings for the billion-context plugin (`acp.jsonc:1-21`): `maxContextLimit` 55%, `minContextLimit` 20%, nudge growth thresholds, `nudgeFrequency` 9, `iterationNudgeThreshold` 24, `minCompressRange` 3000, `preserveRecentMessages` 5, `preserveRecentTokens` 4000, and `lastSegmentSoftBlock`. `pruneNotification` is off.

## Models

No model is pinned in this repo. The router runs on the session's primary model; a task may carry its own model in the brief only when the charter names it, and a worker never switches model mid-attempt without a board post (`agents/asuka.md:505-507`). Provider credentials and model selection come from the host environment, not from these files.

## Cross-platform notes

The harness is one cross-platform config; Windows and Linux behave the same:

- `read_shell` verbs are universal on both OSes: `ls`, `cat`, `head`, `tail`, `wc`, `stat`, `test -e|-f|-d|-s <path>`, the cmdlet aliases `Get-ChildItem`/`Get-Content`/`Get-Item`/`Test-Path`, `rg`, `node --check <file>` and `git` read subcommands run in-process on Node with `shell:false`. One command per call, 30s timeout, 32 KiB output cap; no pipes, `;`, `&&`, `||`, redirects, write verbs or `tail -f`.
- `shell: bash` where bash exists on either platform.
- Paths default under `os.homedir()`: `<home>/.local/share/opencode/board`, overridden by `BOARD_ADMISSION_LOG` and `BOARD_HOOK_TRACE_LOG`; temp files use `os.tmpdir()`.
- Scripts are Python 3 (`scripts/*.py`, standard library only); run them with `python3` on POSIX and `python` on Windows.
