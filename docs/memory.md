# Memory

Durable knowledge lives in the memo server, not in prompt files and not in the transcript. One memo container owns the SQLite database; it is the single writer, and every read and write goes over the MCP endpoint (`agents/asuka.md:70-87`). The local `opencode-memo` plugin is thin glue over that endpoint and never opens `memo.db` itself (`plugins/opencode-memo/README.md:1-4`).

Memo is not declared in `opencode.json` under `mcp.servers` (`opencode.json:50-65` lists only `context7`, `grep_app`, `composio`). The plugin's own config sets `MEMO_ENDPOINT` (default `http://localhost:8000/mcp`) and `MEMO_TOKEN` (Bearer) (`plugins/opencode-memo/plugin.js:32-35`, `plugins/opencode-memo/hooks.js:12-13`, `plugins/opencode-memo/hooks.js:52-64`).

## Memory layers

The router's prompt defines three layers (`agents/asuka.md:89-150`):

1. **Procedural memory (skills).** A skill is a how-to; a memory is a fact. Skills live at `~/.config/opencode/skills/<name>/SKILL.md`, are discovered natively at session start, listed by name and description in the `<available_skills>` block, loaded in full with the native `skill` tool, and indexed to memo by the plugin's `skill_create` tool transform, which writes the file locally and then pushes it with `skill_put` (`plugins/opencode-memo/hooks.js:296-348`).
2. **Semantic memory (memories).** A memory is a fact with a key and a type: `preference`, `analysis`, `feedback` or `context`. Each is embedded (all-MiniLM-L6-v2, 384 dims), so `memory_search` is semantic, not lexical. The database is the capacity: no char budget, no pruning threshold, no consolidation pass.
3. **The user, as memory.** Identity, preferences and expectations are memories of type `preference` and `context`, not a separate profile file.

## Invoking memo MCP

With the local server attached, `execute` → `search({query:"memo"})` exposes the 8 memo MCP tools as `tools.memo_<tool>` (`optimization/harness/memo_stub.py:24-33`, `plugins/opencode-memo/hooks.js:355-359`, `docs/architecture.md:96`):

- `tools.memo_memory_search(query)` - search before answering anything about the user, a project, a preference or a past decision.
- `tools.memo_memory_save(key, type, value, links?)` - persist a durable fact.
- `tools.memo_memory_delete(key)` - retire a fact that is wrong or no longer true.
- `tools.memo_skill_sync`, `tools.memo_skill_get`, `tools.memo_skill_put`, `tools.memo_skill_update`, `tools.memo_skill_install` - the procedural side.

`tools.skill_create({name,description,body})` is harness-side, registered by the plugin (`plugins/opencode-memo/plugin.js:70-74`, `plugins/opencode-memo/hooks.js:296-348`). It writes `~/.config/opencode/skills/<name>/SKILL.md` locally, then pushes it with `skill_put`, and defers the push with a warning when offline (`plugins/opencode-memo/hooks.js:327-346`).

When the local server is not running or the token is rejected, `onSessionStart` warns and returns `{stale:true,warning}`, while `transform` still renders the frozen orientation block from `templates/hermes-block.md` plus queued reminders (`plugins/opencode-memo/hooks.js:273-289`, `plugins/opencode-memo/hooks.js:260-269`, `plugins/opencode-memo/hooks.js:446-454`, `plugins/opencode-memo/plugin.js:49-55`, `plugins/opencode-memo/plugin.js:76-83`). This is fail open: the session continues with a frozen, byte-stable orientation block, but persistent reads/writes and `skill_sync` are unavailable until the server starts. Memo remains the valid durable store, not retired, and scratch files are never a substitute.

## Corrections

Behavior corrections and standing rules go to `tools.memo_memory_save(type="feedback")` with the user's exact words; durable facts use `preference`, `analysis` or `context` (`agents/asuka.md:136-142`, `agents/asuka.md:394-396`, `optimization/MISSION.md:74`). On trigger words such as "no", "actually", "use X instead" or "that is wrong", the router stops and saves the correction immediately, without finishing the current thought. Privacy and one-writer rules still apply.

Rules: search first, save only what is durable, one writer (never edit the database file), never store a secret or credential, and delete a wrong memory rather than leaving it to compete with the truth.

## What the plugin does

`plugins/opencode-memo` registers five things (`plugins/opencode-memo/plugin.js:39-120`):

- **Tool transform**: registers the harness-side `skill_create` tool, which writes `SKILL.md` locally and then pushes it to memo (`plugins/opencode-memo/hooks.js:296-348`).
- **Context hook**: injects a frozen orientation block, byte-stable per session and re-pushed on every render so it survives compaction, plus any reminders queued by the guard (`plugins/opencode-memo/plugin.js:42-55`, `plugins/opencode-memo/plugin.js:76-83`, `plugins/opencode-memo/hooks.js:446-454`).
- **`execute.before` guards**: record `memory_search` or `memory_save` use (`searched`) and `skill_put` or `skill_create` use (`put`); queue at most one `REMIND_SEARCH` or `REMIND_SKILL` reminder and fire a non-blocking drift check on skill use. They never block and never mutate input (`plugins/opencode-memo/hooks.js:36-44`, `plugins/opencode-memo/hooks.js:421-444`).
- **Compaction hook**: carries the frozen orientation block through compaction (`plugins/opencode-memo/plugin.js:92-104`).
- **`execute.after`**: on a `**/SKILL.md` write or a native `skill_create` / `skill_update` event, pushes the skill with `skill_put` (`plugins/opencode-memo/plugin.js:106-119`).

Single truth direction: when a file and a row disagree, the hook overwrites the file, never the row (`plugins/opencode-memo/README.md:41-47`). Memory failure never fails a session: a down server, bad token or expired tunnel produces a warning and a frozen orientation block (`plugins/opencode-memo/hooks.js:273-289`).

## Frozen Goal Headline

The board plugin has a second, separate synchronous context hook (`plugins/board/src/hooks.js`) that pushes a frozen `## Goal (v<version>)` system text item right after the identity-only `<board>` block. Its text comes from `renderGoalBlock(goal)` (`plugins/board/src/digest.js:101-113`), which renders `board.goal = { version, headline, constraints, updated_at }` from `<root>.json` as the exact headline plus up to 12 exact `- <constraint>` lines, with no paraphrasing. `renderBoardBlock` stays <=1024 bytes and identity-only; the goal block is cached per `(root, goal.version)` in a bounded Map (cap 64), so repeated renders and goal-amendment-free steps push byte-identical text and preserve the prompt cache. An empty goal pushes nothing, and board read errors fail open. Only `main` can change the goal, via `board_goal_set` / `board_goal_amend` (`plugins/board/src/tools/board.js`).

## How agents use it

- The router searches before a familiar task, before answering about the user or a past decision, and after loading a skill to check for prior work (`agents/asuka.md:474-483`).
- Every milestone feeds the closed learning loop: ACT, OBSERVE, PERSIST, IMPROVE. A correction becomes a feedback memory, an environment fact a context memory, a workflow pattern an analysis memory, and a repeatable procedure a skill (`agents/asuka.md:398-407`).
- Specialists have no memo tools in their permission set; the router persists for the swarm.
- The curator keeps the skill library from bloating: audit on demand, read only for Asuka, delegate or document filesystem moves, never delete (`agents/asuka.md:452-472`).
