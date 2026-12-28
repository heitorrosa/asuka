# Agents Markdown Format Standardization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Standardize frontmatter key order across `agents/*.md` and the H2 sequence across the four subagent bodies without changing any permission value or substantive rule, and sync the shifted `path:line` doc citations in the same lane.

**Architecture:** One implementation lane owns `agents/asuka.md`, `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md`, `docs/agents.md` and `docs/configuration.md`. Frontmatter is a pure permutation of existing lines (preserving YAML block scalars and byte-identical `allow`/`deny` values); subagent bodies are a permutation and rename of existing H2 sections (preserving every rule line verbatim); doc citations are recomputed only after both permutations settle. No plugin, config or script changes.

**Tech Stack:** Markdown with YAML frontmatter, pure-stdlib `python3` for verification, `rg` for citation audit, `git` for diff/commit; `python3 scripts/check-doc-changes.py` for the repo doc check. PyYAML is not installed, so frontmatter verification parses the flat `key: value` format with the stdlib only.

**Spec:** `docs/superpowers/specs/2026-12-28-agents-md-standardization-design.md`

## Global Constraints

- Canonical top-level frontmatter keys: `name`, `mode`, `description`, `permission`; `agents/asuka.md` keeps `color` at line 3 between `name` and `mode`.
- Canonical permission key order: `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, `session_*`, `board_*`. Emit only keys already present; preserve relative order inside the `board_*` group from HEAD.
- Every `allow`/`deny` value byte-identical to HEAD; no key added or removed; `description: |` block scalar text and indentation unchanged.
- `agents/asuka.md` frontmatter stays 38 lines (`---` at lines 1 and 38) and its numbered body 1-24 is untouched.
- Canonical H2 sequence for `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md`: `## First action`, `## Workspace`, `## Board protocol`, `## Task protocol`, `## Forbidden`, `## Envelope`, `## Stop rules`; omit sections with no content rather than inventing rules; every existing rule line moves verbatim.
- Only `docs/agents.md` and `docs/configuration.md` doc citations are edited, and only line numbers or ranges, never claims.
- Acceptance: `python3 scripts/check-doc-changes.py` exit 0, `git diff --check` exit 0, clean worktree after commit.

## Review Focus

- **Permission value parity** across all five files: parsed `allow`/`deny` mapping must equal HEAD exactly, including `shell: deny` in `agents/asuka.md:35` and `agents/reviewer.md:19`, `webfetch`/`websearch: allow` in `agents/asuka.md:36-37` and `agents/researcher.md:13-14`, and `session_*: deny` in all four subagents → stdlib frontmatter check in Task 4.
- **`agents/asuka.md` line preservation**: frontmatter exactly 38 lines and body bytes identical to HEAD, so all body citations stay valid → asuka assertion in Task 1 and Task 4.
- **Verbatim body rules** after H2 moves: `No edits.` and `Stop after the RESULT.` in `agents/planner.md`, `Maximum rounds: 5 search rounds before returning Partial.` in `agents/researcher.md`, `[<task-id>;<worktree-id>] REVIEWER DONE <R> for <T>.` and `APPROVED` in `agents/reviewer.md`, and all `## Stop rules` bullets in `agents/worker.md` → exact H2 lists and rule-line diff check in Task 2 and Task 4.
- **Citation drift**: known HEAD citations `docs/agents.md:77` (`agents/researcher.md:13-14`, `agents/reviewer.md:7-22`), `docs/agents.md:95` (`agents/reviewer.md:31`), `docs/configuration.md:32` (`agents/worker.md:8-19`, `agents/reviewer.md:7-22`), plus frontmatter citations `docs/agents.md:16` (`agents/asuka.md:9-37`, `agents/asuka.md:36-37`), `docs/agents.md:40` (`agents/asuka.md:20-21`), `docs/configuration.md:32` (`agents/asuka.md:9-35`) → citation audit in Task 3 and Task 4.

---

### Task 1: Canonicalize frontmatter in all five agent files

**Files:**
- Modify: `agents/asuka.md`, `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md` (frontmatter lines only)

**Interfaces:**
- Consumes: current frontmatter at HEAD (`agents/asuka.md:1-38`, `agents/planner.md:1-27`, `agents/researcher.md:1-21`, `agents/reviewer.md:1-23`, `agents/worker.md:1-20`).
- Produces: canonical top-level key order and canonical permission key order with identical key sets and `allow`/`deny` values.

- [ ] **Step 1: Reorder `agents/asuka.md` frontmatter lines 2-37**

Keep `---` at lines 1 and 38; keep `name` (:2), `color` (:3), `mode`, `description: |` with its three indented continuation lines, and `permission:` in that top-level order. Order the 28 permission lines as: `read`, `glob`, `grep`, `list`, `external_directory`, `subagent`, `webfetch`, `websearch`, `read_shell`, `shell`, `edit`, `write`, `patch`, then the 15 `board_*` lines in their existing relative order. Do not touch line 39 onward.

- [ ] **Step 2: Reorder frontmatter in the four subagent files**

Apply the same canonical key order and permission key order, emitting only keys already present in each file (exact key sets are listed in the Spec). Preserve every `description: |` block scalar verbatim, including its indentation. Do not touch any line after the closing `---`.

- [ ] **Step 3: Check frontmatter parity and asuka line count**

Run from the worktree root:

```bash
python3 - <<'PY'
import re, subprocess
names = ["asuka", "planner", "researcher", "reviewer", "worker"]
canon_perm = ["read","glob","grep","list","external_directory","subagent",
              "webfetch","websearch","read_shell","shell","edit","write",
              "patch","session_*","board_*"]
def parse(text):
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    keys, perm, in_perm = [], {}, False
    for line in lines[1:end]:
        if not line.strip() or line.startswith(("  ", "\t")):
            continue
        m = re.match(r"^([A-Za-z0-9_*]+):(.*)$", line)
        assert m, line
        key, val = m.group(1), m.group(2).strip()
        keys.append(key)
        if key == "permission":
            in_perm = True
        elif in_perm:
            assert val in ("allow", "deny"), line
            perm[key] = val
    return end + 1, keys, perm, lines[end+1:]
for n in names:
    path = f"agents/{n}.md"
    head = subprocess.check_output(["git", "show", f"HEAD:{path}"], text=True)
    cur = open(path, encoding="utf-8").read()
    h_end, h_keys, h_perm, h_body = parse(head)
    c_end, c_keys, c_perm, c_body = parse(cur)
    expected = ["name", "color", "mode", "description", "permission"] if n == "asuka" else ["name", "mode", "description", "permission"]
    assert c_keys == expected, (path, c_keys)
    assert c_perm == h_perm, (path, "permission key set or value changed")
    board_head = [k for k in h_perm if k.startswith("board_")]
    assert list(c_perm) == [k for k in canon_perm if k in h_perm] + board_head, (path, "permission order")
    assert c_body == h_body, (path, "body changed in frontmatter step")
    if n == "asuka":
        assert c_end == 38 and h_end == 38, c_end
    print(f"{path}: {c_end} frontmatter lines, {len(c_perm)} permission keys OK")
PY
```

Expected: five `OK` lines, exit 0.

- [ ] **Step 4: Commit or continue to Task 2**

Keep this as one lane; Task 2 edits the same five files.

---

### Task 2: Canonicalize subagent H2 sequence without changing rules

**Files:**
- Modify: `agents/planner.md`, `agents/researcher.md`, `agents/reviewer.md`, `agents/worker.md` (body H2 headings and section order only)

**Interfaces:**
- Consumes: current sections listed in the Spec (`Job`/`Output`, `Research protocol`, `Review gate`/`Review protocol`/`Result`, `Round`).
- Produces: canonical H2 sequence as a subsequence with omissions, preserving all prose, bullets and code blocks verbatim.

- [ ] **Step 1: Move and rename sections in `agents/planner.md`**

Keep `## First action` and `## Board protocol` verbatim. Rename `## Job` to `## Task protocol` and keep its paragraph verbatim. Rename `## Output` to `## Envelope` and keep its `Post one RESULT to ALL...` list, `No prose padding. No edits. No code blocks...` line and `Stop after the RESULT.` verbatim. No `Workspace`, `Forbidden` or `Stop rules` H2.

- [ ] **Step 2: Rename section in `agents/researcher.md`**

Rename `## Research protocol` to `## Task protocol` in place. Leave `## First action`, `## Workspace`, `## Board protocol`, `## Forbidden`, `## Envelope` and all body lines verbatim. No `Stop rules` H2.

- [ ] **Step 3: Merge sections in `agents/reviewer.md`**

Keep `## First action` and `## Board protocol` verbatim. Replace `## Review gate`, `## Review protocol` and `## Result` with one `## Task protocol` followed by `## Envelope`: place the Review gate and Review protocol material under `## Task protocol`, and place the `Result` paragraph plus the existing `## Envelope` content (including status definitions and the trailing `CANNOT` lines) under `## Envelope` in their original relative order. No `Workspace`, `Forbidden` or `Stop rules` H2.

- [ ] **Step 4: Reorder section in `agents/worker.md`**

Move `## Round` after `## Board protocol` and rename it to `## Task protocol`. Leave `## First action`, `## Workspace`, `## Board protocol`, `## Forbidden`, `## Envelope`, `## Stop rules` and all body lines verbatim.

- [ ] **Step 5: Check H2 sequence and verbatim rules**

Run from the worktree root:

```bash
python3 - <<'PY'
import subprocess
canon = ["## First action", "## Workspace", "## Board protocol", "## Task protocol",
         "## Forbidden", "## Envelope", "## Stop rules"]
expected = {
    "planner":    ["## First action", "## Board protocol", "## Task protocol", "## Envelope"],
    "researcher": ["## First action", "## Workspace", "## Board protocol", "## Task protocol", "## Forbidden", "## Envelope"],
    "reviewer":   ["## First action", "## Board protocol", "## Task protocol", "## Envelope"],
    "worker":     canon,
}
required = {
    "planner": ["No edits.", "Stop after the RESULT."],
    "researcher": ["Maximum rounds: 5 search rounds before returning Partial."],
    "reviewer": ["[<task-id>;<worktree-id>] REVIEWER DONE <R> for <T>.", "APPROVED"],
    "worker": ["Second failure of the same command: change approach, do not repeat it.",
               "If two lanes conflict, post ASK to main with both task ids and stop that file only."],
}
for name, want in expected.items():
    path = f"agents/{name}.md"
    lines = open(path, encoding="utf-8").read().splitlines()
    heads = [l for l in lines if l.startswith("## ")]
    assert heads == want, (path, heads, want)
    positions = [canon.index(h) for h in heads]
    assert positions == sorted(positions), (path, "H2 order")
    body = "\n".join(lines)
    for rule in required[name]:
        assert rule in body, (path, rule)
    head_lines = subprocess.check_output(["git", "show", f"HEAD:{path}"], text=True).splitlines()
    old_content = [l for l in head_lines if l.startswith("## ") or (l and not l.startswith("#") and l not in ("---",))]
    new_content = [l for l in lines if l.startswith("## ") or (l and not l.startswith("#") and l not in ("---",))]
    old_rules = [l for l in old_content if not l.startswith("## ")]
    new_rules = [l for l in new_content if not l.startswith("## ")]
    assert sorted(old_rules) == sorted(new_rules), (path, "rule lines added or deleted")
    print(f"{path}: {len(heads)} H2 sections, {len(new_rules)} rule lines OK")
PY
```

Expected: four `OK` lines, exit 0, no `rule lines added or deleted` assertion failure.

---

### Task 3: Sync shifted doc citations in `docs/agents.md` and `docs/configuration.md`

**Files:**
- Modify: `docs/agents.md`, `docs/configuration.md` (line numbers and ranges only)

**Interfaces:**
- Consumes: final line numbers of `agents/asuka.md` frontmatter keys and of the four subagent frontmatters and moved sections.
- Produces: citations whose ranges point at the same claims as at HEAD.

- [ ] **Step 1: Enumerate all affected citations**

Run from the worktree root:

```bash
rg -n 'agents/(planner|researcher|reviewer|worker)\.md:[0-9]' docs/
rg -n 'agents/asuka\.md:(9|20|21|36|37)\b|agents/asuka\.md:9-35|agents/asuka\.md:9-37|agents/asuka\.md:36-37' docs/agents.md docs/configuration.md
```

Expected: hits at `docs/agents.md:77`, `docs/agents.md:95`, `docs/configuration.md:32` for subagent files, plus the asuka frontmatter citations at `docs/agents.md:16`, `docs/agents.md:40`, `docs/configuration.md:32`.

- [ ] **Step 2: Recompute each range against the final agent files**

For every citation from Step 1, inspect the lines it names in the final `agents/*.md` and update only the numbers so the cited text still supports the sentence. Specifically check: `agents/researcher.md` webfetch/websearch `allow` lines (cited at `docs/agents.md:77`), `agents/reviewer.md` frontmatter range and `board_task_attach` role line (cited at `docs/agents.md:77`, `docs/agents.md:95`, `docs/configuration.md:32`), `agents/worker.md` frontmatter range (cited at `docs/configuration.md:32`), and `agents/asuka.md` permission frontmatter and `webfetch`/`websearch` lines (cited at `docs/agents.md:16`, `docs/configuration.md:32`). Keep asuka body citations (`docs/agents.md:40` `191`, `227-238` and all `docs/memory.md`, `docs/swarm.md`, `docs/development.md` citations) unchanged.

- [ ] **Step 3: Re-run citation enumeration and spot-check**

Re-run both `rg` commands from Step 1 and confirm every emitted citation matches the intended lines in the final files. Expected: no citation left pointing at a blank line or a different key/section.

---

### Task 4: Full verification, commit and integration

**Files:**
- Verify: all seven modified files from Tasks 1-3; no other files.

**Interfaces:**
- Consumes: `python3 scripts/check-doc-changes.py`, `git diff --check`, `git diff --name-only HEAD~1`.
- Produces: one clean commit in the worktree, integrated via `board_merge` and pushed to `origin/main` by main.

- [ ] **Step 1: Run the strict full verification**

Run from the worktree root:

```bash
python3 scripts/check-doc-changes.py
git diff --check
git diff --stat
```

Expected: `check-doc-changes.py` prints `No behavior-changing files modified. Documentation checks not required.` and exits 0; `git diff --check` exits 0 with no output; `git diff --stat` lists only the five `agents/*.md` files plus `docs/agents.md` and `docs/configuration.md`.

- [ ] **Step 2: Re-run frontmatter and H2 assertions from Tasks 1 and 2**

Run both stdlib `python3 - <<'PY' ... PY` checks from Task 1 Step 3 and Task 2 Step 5 plus the citation `rg` commands from Task 3 Step 1.

Expected: five frontmatter `OK` lines, four H2 `OK` lines, all citations verified, exit 0 throughout.

- [ ] **Step 3: Commit in the worktree**

Run `git status --short` (expect only the seven declared files), then `git add` those files and `git commit -m "docs: standardize agents/*.md frontmatter and subagent H2 order"` inside the worktree. Never commit to the shared branch and never merge from the lane.

- [ ] **Step 4: Report and integrate**

Post the 300-word envelope (Status / Mutations / Edge-Cases / Deliverables) to `ALL` with the exact commands, exit codes and commit sha. Main verifies with `python3 scripts/check-doc-changes.py`, `board_merge`, and pushes `origin/main`.
