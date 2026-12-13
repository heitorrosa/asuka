# Configuration

Three config files matter, all at the repo root (installed to `~/.config/opencode/`): `opencode.json`, `cli.json` and `acp.jsonc`.

## opencode.json

The host configuration (`opencode.json:1-96`):

| Field | Value | Why it matters |
| --- | --- | --- |
| `shell` | `pwsh` | Every shell tool runs PowerShell 7, not cmd or bash. |
| `plugins` | `superpowers`, `billion-context`, `@dietrichgebert/ponytail` | Registry plugins only; local plugins under `plugins/` autoload and are not listed. |
| `default_agent` | `asuka` | The router is the session's primary agent. |
| `experimental.subagent_depth` | `2` | A subagent may spawn one level further (worker -> reviewer). |
| `agent.build` / `agent.plan` / `agent.explore` | `disable: true` | The built-in build, plan and explore agents are off. |
| `agents.general.permissions` | `external_directory: allow` | `general` is the fallback specialist that may read outside the project. |
| `permissions` | `webfetch: deny`, `websearch: deny` | Web access is denied globally; the researcher agent and the donsetch MCP server are the paths around it. |
| `compaction.auto` | `false` | No automatic compaction; compression is a manual step. |

### MCP servers

`mcp.servers` declares seven servers (`opencode.json:50-94`):

- `donsetch` - local, `npx -y donsetch mcp`; web fetch, search, crawl, screenshots.
- `context7` - remote, `https://mcp.context7.com/mcp`; library docs.
- `grep_app` - remote, `https://mcp.grep.app`; GitHub code search.
- `composio` - remote, `https://connect.composio.dev/mcp`.
- `mansa` - remote, `http://localhost:8080/stocks/mcp`.
- `memo` - remote, `http://localhost:5000/mcp`, with a bearer `Authorization` header. The token is a secret: never copy it into docs, commits or messages.
- `moonlight-desktop` - local node, with `MOONLIGHT_MCP_DATA_DIR` pointing at its install directory.

### Permissions

Permissions are either an object of action -> `allow`/`deny` (agent frontmatter, as in `agents/*.md`) or a list of `{action, resource, effect}` rules (`opencode.json:35-46`). The harness denies by default at the edges and allows narrowly: the router is read-only plus board and `read_shell`, workers get edit and shell, researchers get the web, reviewers get nothing that mutates.

## cli.json

UI preferences only (`cli.json:1-25`): animations, session sidebar mode, scrollbar, submit scroll, thinking display (`hide`), markdown rendering, grouping, verbosity (`low`), tab mode, terminal title, devtools (`false`) and prompt image preview (`false`). None of it changes agent behavior.

## acp.jsonc

Compression settings for the billion-context plugin (`acp.jsonc:1-21`): `maxContextLimit` 55%, `minContextLimit` 20%, nudge growth thresholds, `nudgeFrequency` 9, `iterationNudgeThreshold` 24, `minCompressRange` 3000, `preserveRecentMessages` 5, `preserveRecentTokens` 4000, and `lastSegmentSoftBlock`. `pruneNotification` is off.

## Models

No model is pinned in this repo. The router runs on the session's primary model; a task may carry its own model in the brief only when the charter names it, and a worker never switches model mid-attempt without a board post (`agents/asuka.md:505-507`). Provider credentials and model selection come from the host environment, not from these files.

## Windows specifics

The harness is Windows-first:

- `shell: pwsh`, so every shell command and every snippet in these docs is PowerShell. No `&&`, no `head`/`tail`/`sed`, no pipes in `read_shell`.
- Absolute Windows paths are the norm: the board state under `C:\Users\Administrator\.local\share\opencode\board`, plugins under `C:\Users\Administrator\.config\opencode\plugins`, the Moonlight node binary under `C:\Program Files\nodejs\node.exe`.
- Log paths default to `C:/Users/Administrator/.local/share/opencode/board`; `BOARD_ADMISSION_LOG` and `BOARD_HOOK_TRACE_LOG` override them.
- Process handling in `orchestrator/windows.py` uses named mutexes, Job Objects and tree termination rather than POSIX signals.
- Scripts ship in pairs (`scripts/*.ps1` and `scripts/*.sh`); the `.ps1` variants are the ones that run natively here.

On Linux most of the configuration still works, but the pwsh shell, the absolute paths, the Windows process model and the `.ps1` scripts would need an overlay.
