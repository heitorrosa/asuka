# Memory

Durable knowledge lives in the memo server, not in prompt files and not in the transcript. One memo container owns the SQLite database; it is the single writer, and every read and write goes over the MCP endpoint (`agents/asuka.md:68-70`). The local `opencode-memo` plugin is thin glue over that endpoint and never opens `memo.db` itself (`plugins/opencode-memo/README.md:1-4`).

Memo is not declared in `opencode.json` under `mcp.servers` (`opencode.json:50-65` lists only three remote servers). The plugin's own config sets `MEMO_ENDPOINT` (default `http://localhost:8000/mcp`) and `MEMO_TOKEN` (`plugins/opencode-memo/plugin.js:32-35`, `plugins/opencode-memo/README.md:6-14`).

## Memory layers

The router's prompt defines three layers (`agents/asuka.md:79-140`):

1. **Procedural memory (skills).** A skill is a how-to; a memory is a fact. Skills live at `~/.config/opencode/skills/<name>/SKILL.md`, are discovered natively at session start, listed by name and description in the `<available_skills>` block, loaded in full with the native `skill` tool, and indexed to memo by the plugin's `skill_create` tool transform, which writes the file locally and then pushes it with `skill_put` (`plugins/opencode-memo/hooks.js:296-348`).
2. **Semantic memory (memories).** A memory is a fact with a key and a type: `preference`, `analysis`, `feedback` or `context`. Each is embedded (all-MiniLM-L6-v2, 384 dims), so `memory_search` is semantic, not lexical. The database is the capacity: no char budget, no pruning threshold, no consolidation pass.
3. **The user, as memory.** Identity, preferences and expectations are memories of type `preference` and `context`, not a separate profile file.

## Soul

Behavior corrections and standing rules go to `soul_write`, which is always-on and injected at the front of every session; durable facts go to `memory_save` (`agents/asuka.md:130`). The correction rule (`agents/asuka.md:371-373`): on trigger words such as "no", "actually", "use X instead" or "that is wrong", the router immediately calls `soul_write` with `op: "upsert"`, a short key and the rule, keeping the user's exact words where useful. Corrections are the highest-value signal.

## Memo tools

- `memory_search(query)` - search before answering anything about the user, a project, a preference or a past decision.
- `memory_save(key, type, value, links?)` - persist a durable fact.
- `memory_delete(key)` - retire a fact that is wrong or no longer true.
- `skill_sync`, `skill_get`, `skill_put`, `skill_update`, `skill_install` - the procedural side.
- `soul_write` - standing behavior rules.

Rules: search first, save only what is durable, one writer (never edit the database file), never store a secret or credential, and delete a wrong memory rather than leaving it to compete with the truth.

## What the plugin does

`plugins/opencode-memo` registers five things (`plugins/opencode-memo/plugin.js:39-126`):

- **Tool transform**: registers the harness-side `skill_create` tool, which writes `SKILL.md` locally and then pushes it to memo.
- **Context hook**: injects a frozen orientation block, byte-stable per session and re-pushed on every render so it survives compaction, plus any queued reminders.
- **`execute.before` guards**: record `memory_search` / `skill_put` use, queue at most one reminder when the agent acts without them, and fire a non-blocking drift check on skill use. They never block and never mutate input.
- **Compaction hook**: carries the memory block through compaction.
- **`execute.after`**: on a `**/SKILL.md` write or a native `skill_create` / `skill_update` event, pushes the skill with `skill_put`.

Single truth direction: when a file and a row disagree, the hook overwrites the file, never the row (`plugins/opencode-memo/README.md:30-34`). Memory failure never fails a session: a down server, bad token or expired tunnel produces a warning and a stale view.

## Frozen Goal Headline

The board plugin has a second, separate synchronous context hook (`plugins/board/src/hooks.js`) that pushes a frozen `## Goal (v<version>)` system text item right after the identity-only `<board>` block. Its text comes from `renderGoalBlock(goal)` (`plugins/board/src/digest.js`), which renders `board.goal = { version, headline, constraints, updated_at }` from `<root>.json` as the exact headline plus up to 12 exact `- <constraint>` lines, with no paraphrasing. `renderBoardBlock` stays <=1024 bytes and identity-only; the goal block is cached per `(root, goal.version)` in a bounded Map (cap 64), so repeated renders and goal-amendment-free steps push byte-identical text and preserve the prompt cache. An empty goal pushes nothing, and board read errors fail open. Only `main` can change the goal, via `board_goal_set` / `board_goal_amend` (`plugins/board/src/tools/board.js`).

## How agents use it

- The router searches before a familiar task, before answering about the user or a past decision, and after loading a skill to check for prior work (`agents/asuka.md:451-461`).
- Every milestone feeds the closed learning loop: ACT, OBSERVE, PERSIST, IMPROVE. A correction becomes a feedback memory, an environment fact a context memory, a workflow pattern an analysis memory, and a repeatable procedure a skill (`agents/asuka.md:375-384`).
- Specialists have no memo tools in their permission set; the router persists for the swarm.
- The curator keeps the skill library from bloating: audit on demand, archive stale skills under `skills/.archive/`, never delete (`agents/asuka.md:429-449`).
