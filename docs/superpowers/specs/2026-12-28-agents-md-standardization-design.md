# Agents Markdown Format Standardization design (2026-12-28)

## Intent and why

The five agent definitions in `agents/*.md` have drifted apart in YAML key order and in body heading vocabulary. `agents/asuka.md`, `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md` and `agents/worker.md` each list `name`, `mode`, `description` and `permission` with different permission key orders; the four subagent bodies use incompatible H2 sets such as `Job`/`Output`, `Research protocol`, `Review gate`/`Review protocol`/`Result` and `Round`. Docs cite exact `path:line` ranges into these files (`docs/agents.md`, `docs/configuration.md`), so an uncoordinated reorder silently invalidates citations.

This design fixes one canonical order for frontmatter keys and permission keys in all five files, one canonical H2 sequence for the four subagent bodies, and one rule for syncing shifted doc citations in the same implementation lane. It is a formatting and citation change only: no permission value and no substantive rule changes.

## Goals

- Canonical top-level frontmatter key order in all five files: `name`, `mode`, `description`, `permission`, with `color` staying in its current position in `agents/asuka.md` (line 3 of the frontmatter).
- Canonical permission key order in all five files: `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, `session_*`, `board_*`. Only keys already present in a file are emitted; relative order inside the `board_*` group is preserved from HEAD.
- Every `allow`/`deny` value byte-identical to current HEAD; no permission added, removed or flipped.
- `agents/asuka.md` keeps its 38-line frontmatter (lines 1-38) and its numbered body sections 1-24 untouched, so body line citations stay valid.
- Canonical H2 sequence for `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md`: `## First action`, `## Workspace`, `## Board protocol`, `## Task protocol`, `## Forbidden`, `## Envelope`, `## Stop rules`. Omit optional sections that have no content in a file rather than inventing rules.
- Move existing rules into canonical sections without adding or deleting substantive rules; prose under each moved section stays verbatim.
- Sync shifted `path:line` citations into subagent files (and shifted frontmatter-only citations into `agents/asuka.md`) in `docs/agents.md` and `docs/configuration.md` in the same implementation lane.

## Non-goals

- No edit to `agents/*.md` in this spec/plan lane; the implementation lane owns those five files plus `docs/agents.md` and `docs/configuration.md`.
- No permission value change, no new permission key, no new body rule, no renumbering or rewriting of the `agents/asuka.md` body.
- No change to plugin code, `opencode.json`, `scripts/check-doc-changes.py`, or any other doc.

## Constraints (current HEAD facts)

- Frontmatter line ranges at HEAD: `agents/asuka.md:1-38` (38 lines), `agents/planner.md:1-27`, `agents/researcher.md:1-21`, `agents/reviewer.md:1-23`, `agents/worker.md:1-20`.
- Current subagent H2 headings at HEAD:
  - `agents/planner.md`: `First action` (:33), `Board protocol` (:37), `Job` (:41), `Output` (:45).
  - `agents/researcher.md`: `First action` (:29), `Workspace` (:37), `Board protocol` (:44), `Research protocol` (:62), `Forbidden` (:79), `Envelope` (:87).
  - `agents/reviewer.md`: `First action` (:33), `Board protocol` (:37), `Review gate` (:47), `Review protocol` (:53), `Result` (:69), `Envelope` (:77).
  - `agents/worker.md`: `First action` (:28), `Workspace` (:36), `Round` (:45), `Board protocol` (:54), `Forbidden` (:75), `Envelope` (:84), `Stop rules` (:97).
- Known citations to subagent files in docs at HEAD:
  - `docs/agents.md:77` -> `agents/researcher.md:13-14`, `agents/reviewer.md:7-22`
  - `docs/agents.md:95` -> `agents/reviewer.md:31`
  - `docs/configuration.md:32` -> `agents/worker.md:8-19`, `agents/reviewer.md:7-22`
  - Also check every hit of `rg -n 'agents/(planner|researcher|reviewer|worker)\.md:[0-9]' docs/` before and after the change.
- Citations into `agents/asuka.md` frontmatter that shift on key reorder even at a fixed 38-line count: `docs/agents.md:16` (`agents/asuka.md:9-37`, `agents/asuka.md:36-37`), `docs/agents.md:40` (`agents/asuka.md:20-21`), `docs/configuration.md:32` (`agents/asuka.md:9-35`). Body citations such as `docs/memory.md:3`, `docs/memory.md:9`, `docs/memory.md:17`, `docs/memory.md:47`, `docs/memory.md:48`, `docs/memory.md:50`, `docs/swarm.md:19`, `docs/development.md:25`, `docs/agents.md:40` (`191`, `227-238`) stay valid because the asuka body is untouched.
- Acceptance: `python3 scripts/check-doc-changes.py` exit 0 and `git diff --check` exit 0.

## Exact canonical frontmatter order

Top-level sequence: `name`, `mode`, `description`, `permission`; `agents/asuka.md` keeps `color` at line 3 between `name` and `mode`. All `description: |` block scalars keep their exact existing indentation and text.

Permission keys per file in canonical order (group order `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, `session_*`, `board_*`; omit absent keys):

- `agents/asuka.md` (28 keys, total frontmatter 38 lines): `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, then the existing 15 `board_*` keys in their current relative order (`board_attach`, `board_post`, `board_read`, `board_reset`, `board_goal_set`, `board_goal_amend`, `board_task_create`, `board_task_claim`, `board_task_list`, `board_task_metrics`, `board_task_resume`, `board_task_cancel`, `board_worktree_remove`, `board_verdict`, `board_digest`).
- `agents/planner.md` (18 keys, total frontmatter 27 lines): `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, `session_*`.
- `agents/researcher.md` (10 keys, total frontmatter 21 lines): `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `shell`, `session_*`.
- `agents/reviewer.md` (12 keys, total frontmatter 23 lines): `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `shell`, `edit`, `write`, `patch`, `session_*`.
- `agents/worker.md` (13 keys, total frontmatter 20 lines): `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `shell`, `edit`, `write`, `patch`, `session_*`.

Comparison against HEAD must parse YAML frontmatter and compare the `allow`/`deny` mapping by key and value, not by line offset.

## Body section mapping

Each canonical H2 appears at most once per file and follows the canonical sequence `First action`, `Workspace`, `Board protocol`, `Task protocol`, `Forbidden`, `Envelope`, `Stop rules`:

| File | Current H2s (HEAD) | Canonical H2s (result) |
| --- | --- | --- |
| `agents/planner.md` | First action, Board protocol, Job, Output | First action, Board protocol, Task protocol (from Job), Envelope (from Output, including its existing `No edits.` rule) |
| `agents/researcher.md` | First action, Workspace, Board protocol, Research protocol, Forbidden, Envelope | First action, Workspace, Board protocol, Task protocol (renamed from Research protocol), Forbidden, Envelope |
| `agents/reviewer.md` | First action, Board protocol, Review gate, Review protocol, Result, Envelope | First action, Board protocol, Task protocol (Review gate + Review protocol), Envelope (Result + Envelope, including the trailing `CANNOT` rules) |
| `agents/worker.md` | First action, Workspace, Round, Board protocol, Forbidden, Envelope, Stop rules | First action, Workspace, Board protocol, Task protocol (renamed from Round and moved after Board protocol), Forbidden, Envelope, Stop rules |

Omitted optional sections: `Workspace`, `Forbidden`, `Stop rules` in `agents/planner.md`; `Stop rules` in `agents/researcher.md`; `Workspace`, `Forbidden`, `Stop rules` in `agents/reviewer.md`. No rule is invented to fill an omitted section, and no existing paragraph, list item or code block is dropped during a move.

## Citation sync rule

In the same implementation lane, recompute every `path:line` citation into `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md` and every frontmatter-only citation into `agents/asuka.md` in `docs/agents.md` and `docs/configuration.md` against the final files. Keep the cited text/claim semantically identical; update only the line numbers or ranges. Do not alter citations into untouched asuka body lines or into other files.

## Verification contract

- `python3 scripts/check-doc-changes.py` -> exit 0.
- YAML frontmatter parse of all five files -> canonical key order, canonical permission key order, byte-identical `allow`/`deny` values vs HEAD, `agents/asuka.md` frontmatter exactly 38 lines and numbered body unchanged.
- H2 sequence check on the four subagent files -> headings are an exact subsequence (allowing omitted optional sections) of the canonical sequence.
- `rg -n 'agents/(planner|researcher|reviewer|worker)\.md:[0-9]' docs/` -> every cited range points to the intended content in the final files; frontmatter citations into `agents/asuka.md` in `docs/agents.md` and `docs/configuration.md` likewise verified.
- `git diff --check` -> exit 0.

## Risks and edge cases

- Reordering `agents/asuka.md` frontmatter preserves the 38-line count but moves `webfetch`/`websearch` off lines 36-37; `docs/agents.md:16` must be synced even though the body citations remain valid.
- `agents/reviewer.md` merges `Result` into `Envelope`; the required result line `[<task-id>;<worktree-id>] REVIEWER DONE <R> for <T>.` and the `APPROVED` rule must remain verbatim.
- `agents/planner.md` has no `Workspace`/`Forbidden`/`Stop rules` H2; its `No edits.` and `Stop after the RESULT.` lines stay verbatim in the moved `Envelope` section.
- The `description: |` block scalars span multiple lines and must be moved intact so parsed values are byte-identical to HEAD.
