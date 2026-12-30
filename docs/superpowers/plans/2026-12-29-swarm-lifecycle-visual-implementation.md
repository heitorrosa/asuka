# Swarm Lifecycle Visual Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the README's Mermaid flowchart and tool-call transcript with an animated 12-frame swarm lifecycle GIF rendered from one self-contained HTML/SVG source.

**Architecture:** Three sequential asset steps (author `assets/swarm-run.html` with an explicit frame index → capture 12 frames headlessly with the existing Playwright venv → compose `assets/swarm-run.gif` with Pillow), then a docs step that rewrites `README.md:24-64` and deletes `assets/swarm-run.mmd`. Main performs canonical `board_merge` and push after the build task is done.

**Tech Stack:** Inline SVG + vanilla JS in one HTML file; `/tmp/opencode/m2g-venv/bin/python` (Playwright/Chromium, Pillow 13.0.0); Python stdlib checks; `git`; no new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-29-swarm-lifecycle-visual-design.md`

## Global Constraints

- Canvas: `780x520`, light `#f7f8fa` background, no CDN or external URLs in `assets/swarm-run.html`; works offline from `file://`.
- 12 frames at `700 ms` each; GIF89a, `780x520`, under 3 MB (`< 3_000_000` bytes).
- Board tape is append-only: prefix-monotonic across frames, ordinals `01`..`07` revealed at 1-based frames `2, 3, 4, 6, 7, 10, 12`; **no tool-call syntax** in any tape entry.
- Only docs and assets change (`assets/swarm-run.html`, `assets/swarm-run.gif`, delete `assets/swarm-run.mmd`, `README.md:24-64`); no plugin, agent, script or config edits; no new dependencies.
- Acceptance: 0 broken README relative links, `python3 scripts/check-doc-changes.py` exit 0, `git --no-pager diff --check` empty, canonical merge and push confirmed via `git ls-remote origin HEAD`.

## Review Focus

- **Tool-call leakage in the tape:** a board line slips back into `board_attach(...)`/`board_post(...)`/`[t-...;wt-...]` syntax; pinned by Task 1 Step 3 regex over the render source and Task 2 Step 3 assertion over visible tape text.
- **Board not append-only or milestones misplaced:** an earlier line vanishes/edits or `01`..`07` appear on the wrong frames; pinned by Task 2 Step 3 prefix-monotonic and frame-ordinal assertions.
- **Frame-capture nondeterminism:** default autoplay timers or incremental frame state make two captures of the same frame differ; pinned by Task 2 Step 2 byte-identical repeat capture and `?frame=N` static render.
- **GIF contract failure:** wrong magic header, <12 frames, wrong delay, or >3 MB; pinned by Task 3 Step 2 header/PIL/size assertion.
- **README link or leftover syntax breakage:** a relative link points to the deleted `.mmd`, or the flowchart/transcript survives; pinned by Task 4 Step 3 link-existence check plus README grep.

---

### Task 1: Author the self-contained render source

**Files:**
- Create: `assets/swarm-run.html`

**Interfaces:**
- Consumes: layout, exact 10-line append-only tape, 12-frame index and captions from `docs/superpowers/specs/2026-12-29-swarm-lifecycle-visual-design.md`.
- Produces: inline `<svg viewBox="0 0 780 520" width="780" height="520">` with ids `#actor-you`, `#actor-router`, `#actor-p1`, `#actor-p2`, `#actor-w1`, `#actor-w2`, `#actor-reviewer`, `#actor-main`, `#actor-origin`, `#arrow-rework`; `#frame-caption`; `<g data-tape-line="0..9">` groups; `window.FRAMES` (12 objects) and `window.renderFrame(i)` (0-based, clamps to `0..11`, sets all state from scratch); `?frame=N` static render on load and `?autoplay=1` optional 700 ms loop.

- [ ] **Step 1: Write the static SVG geometry and inline CSS**

  Follow the spec's canvas: top title/caption bar; left two thirds with `You → asuka router`, fan-out row of four worktree-labelled boxes (two read-only planners, two workers), `reviewer` below with `#arrow-rework` dashed back to `W2`, and `main → origin/main` at the bottom; right third with the "board · append-only log" column and the 10 `<g data-tape-line>` rows. Idle/active/done styles are CSS classes driven by `renderFrame`.

- [ ] **Step 2: Write the frame index and `renderFrame(i)`**

  Add `FRAMES` with 12 entries carrying the exact captions, `tapeCount` (`(0,1,2,3,4,5,6,7,7,8,8,10)` for frames 1..12 — cumulative tape length), and active/done/arrow sets from the spec's frame table. `renderFrame(i)` must set visibility/style/caption purely from `FRAMES[i]` (no `+=`, no timers unless `?autoplay=1`), then parse `?frame=N` on load.

- [ ] **Step 3: Verify self-containment and clean tape copy**

  ```bash
  python3 - <<'PY'
  import pathlib, re
  s = pathlib.Path("assets/swarm-run.html").read_text()
  assert not re.search(r'\bboard_[a-z_]+\s*\(', s), "tool-call syntax in render source"
  assert not re.search(r'https?://|cdn\.', s), "external URL in render source"
  print("self-contained, no tool-call syntax")
  PY
  ```

  Expected: `self-contained, no tool-call syntax`.

- [ ] **Step 4: Commit**

  ```bash
  git add assets/swarm-run.html
  git commit -m "add self-contained swarm lifecycle render source"
  ```

### Task 2: Capture and assert all 12 frames

**Files:**
- Temp (not committed): `/tmp/opencode/swarm_capture.py`, `/tmp/opencode/swarm_frames/`
- Modify (only if an assertion fails): `assets/swarm-run.html`

**Interfaces:**
- Consumes: `?frame=N`, `window.renderFrame`, SVG ids and `data-tape-line` groups from Task 1.
- Produces: `/tmp/opencode/swarm_frames/frame_00.png` .. `frame_11.png` at `780x520` for Task 3.

- [ ] **Step 1: Write the capture harness**

  In `/tmp/opencode/swarm_capture.py`, use `/tmp/opencode/m2g-venv/bin/python`, Playwright `chromium.launch(headless=True)`, `browser.new_page(viewport={"width": 780, "height": 520}, device_scale_factor=1)`, `page.goto(f"file://{html_path}?frame={n}")`, `page.wait_for_function("typeof window.renderFrame === 'function'")`, then `page.screenshot(path=...)` for `n = 0..11`.

- [ ] **Step 2: Assert 12 frames and deterministic capture**

  Run the harness and assert 12 PNGs of size `(780, 520)`; capture `frame=7` a second time to a separate path and assert the two PNG byte strings are equal. This pins frame capture against autoplay races and incremental state.

- [ ] **Step 3: Assert append-only tape and review gate**

  In the harness, for each `n`, collect visible `g[data-tape-line]` text via `page.eval_on_selector_all`. Assert: each frame's visible list is a prefix of the next (`tapes[i] == tapes[i+1][:len(tapes[i])]`); milestones `01`..`07` first appear at 1-based frames `2,3,4,6,7,10,12`; no visible line matches `board_[a-z_]+\s*\(`; and `#arrow-rework` is visible only at 1-based frame 10.

- [ ] **Step 4: Visual spot-check and commit any fix**

  Build a contact sheet of 1-based frames `1, 4, 7, 10, 12` in `/tmp/opencode/swarm_frames/` and inspect it (including the worktree labels, board column legibility and rework arrow). If any fix was needed to `assets/swarm-run.html`, re-run Steps 2–3 and commit the fix.

### Task 3: Compose and verify `assets/swarm-run.gif`

**Files:**
- Create: `assets/swarm-run.gif`
- Modify: `/tmp/opencode/swarm_capture.py` (temp, not committed)

**Interfaces:**
- Consumes: `/tmp/opencode/swarm_frames/frame_00.png` .. `frame_11.png` from Task 2.
- Produces: `assets/swarm-run.gif` (`GIF89a`, 12 frames, 700 ms, loop forever).

- [ ] **Step 1: Compose the GIF**

  Extend the temp harness to open the 12 PNGs with Pillow, quantize each to 128 colours (`Image.Quantize.MEDIANCUT`), and call `frames[0].save("assets/swarm-run.gif", format="GIF", save_all=True, append_images=frames[1:], duration=700, loop=0, optimize=True, disposal=2)`.

- [ ] **Step 2: Verify the GIF contract**

  ```bash
  /tmp/opencode/m2g-venv/bin/python - <<'PY'
  import os
  from PIL import Image
  p = "assets/swarm-run.gif"
  head = open(p, "rb").read(6)
  im = Image.open(p)
  delays = []
  for i in range(im.n_frames):
      im.seek(i)
      delays.append(im.info.get("duration"))
  size = os.path.getsize(p)
  print(head, im.size, im.n_frames, delays, size)
  assert head == b"GIF89a" and im.size == (780, 520)
  assert im.n_frames >= 12 and all(d == 700 for d in delays)
  assert size < 3_000_000
  PY
  ```

  Expected: `b'GIF89a' (780, 520) 12 [700, ...] <3000000` and `AssertionError` on any violation. If over budget, reduce palette to 64 colours or compound the light background; do not drop frames or shorten delay.

- [ ] **Step 3: Commit**

  ```bash
  git add assets/swarm-run.gif
  git commit -m "regenerate swarm lifecycle GIF from render source"
  ```

### Task 4: Rewrite README section and remove stale source

**Files:**
- Modify: `README.md` (lines 24–64 only)
- Delete: `assets/swarm-run.mmd`

**Interfaces:**
- Consumes: `assets/swarm-run.gif` and `assets/swarm-run.html` from Tasks 1 and 3.
- Produces: one `## Life of a swarm` README section with no Mermaid block and no tool-call transcript; zero dangling relative links.

- [ ] **Step 1: Replace README.md:24-64**

  Replace the `## How the swarm works` Mermaid flowchart and `## Simulated run` transcript with a single `## Life of a swarm` section: one sentence describing one prompt → router → two read-only planners → two worktree-isolated workers → review gate and verdict → board merge → `origin/main`; `![Life of a swarm: from prompt to origin/main](assets/swarm-run.gif)`; a short caption; `[assets/swarm-run.html](assets/swarm-run.html)` as the render source; and the retained links to `[docs/swarm.md](docs/swarm.md)` and `[docs/board.md](docs/board.md)` for the full protocol. Leave all other sections untouched.

- [ ] **Step 2: Delete the stale Mermaid source**

  ```bash
  git rm assets/swarm-run.mmd
  ```

- [ ] **Step 3: Verify links, no leftover syntax, and doc checks**

  ```bash
  python3 - <<'PY'
  import pathlib, re
  p = pathlib.Path("README.md")
  text = p.read_text()
  refs = [r for r in re.findall(r'(?:\]\(|src=")([^)"\s]+)', text)
          if not r.startswith(("http://", "https://", "mailto:"))]
  broken = [r for r in refs if not (p.parent / r).exists()]
  print("relative refs:", len(refs), "broken:", broken)
  assert not broken
  assert "mermaid" not in text.lower() and "board_post(" not in text
  assert "swarm-run.mmd" not in text
  PY
  python3 scripts/check-doc-changes.py
  git --no-pager diff --check
  ```

  Expected: `broken: []`, no output from `diff --check`, and `check-doc-changes.py` exit 0 (`No behavior-changing files modified. Documentation checks not required.`).

- [ ] **Step 4: Commit**

  ```bash
  git add README.md
  git commit -m "replace swarm flowchart and transcript with lifecycle animation"
  ```

### Task 5: Canonical integration (main only)

**Files:** None in this lane; executed by main via `board_merge`, not by the build worker.

- [ ] **Step 1: Merge, push and confirm origin**

  Use `board_merge` on the done task into the canonical checkout, push, then run `git ls-remote origin HEAD` and confirm it equals canonical `main` HEAD; confirm `assets/swarm-run.gif` and `assets/swarm-run.html` exist on origin and `assets/swarm-run.mmd` is gone.
