# Swarm Lifecycle Visual design (2026-12-29)

## Intent and why

`README.md:24-64` explains the swarm with a Mermaid flowchart and a copyable tool-call transcript generated from `assets/swarm-run.mmd`. That picture is linear and single-worker: it hides the read-only planning fan-out, parallel worktree-isolated workers, the review gate, the dashed rework path, and the append-only board that carries the whole run. The `board_*` calls also turn a README section into a protocollog instead of a visual explanation.

This design replaces that pair with one animated "life of a swarm" GIF rendered from a single self-contained HTML/SVG source. It is a docs-and-assets change only: no behavior changes, no new dependencies.

## Canvas and layout

One fixed **780x520** light canvas (`#f7f8fa` background, system sans-serif fonts, no CDN, no external assets). Top bar (~40 px) holds the title "Life of a swarm" and the current frame caption.

Left two thirds (`x 0..520`): actors as rounded boxes with labelled arrows.

- **Top row:** `You` (one prompt) → `asuka router` (attach · charter · goal).
- **Fan-out row (four boxes, ~110 px wide each, labelled with its worktree):** two read-only planners (`P1 · planner · wt-p1`, `P2 · planner · wt-p2`, subtitle "read-only") and two parallel workers (`W1 · worker · wt-w1`, `W2 · worker · wt-w2`). Arrows from the router reach all four; planner return arrows point back to the router.
- **Below the fan-out:** `reviewer` box with a review-gate badge; a short **dashed rework arrow** from reviewer back to `W2` appears only in the review frame.
- **Bottom row:** `main` → `origin/main`, with the merge/push arrow lit in the final frames.

Right third (`x 524..780`): vertical **append-only board column** styled as a growing log tape, headed "board · append-only log". Entries appear top to bottom as frames advance; earlier lines never change, move or disappear, and frames reveal only a longer prefix of the list. Entries are short human-readable sentences with a two-digit milestone ordinal (`01`..`07`) or a bullet; **no tool-call syntax** (`board_attach`, `board_post(...)`, `board_verdict(...)`, raw `[t-...;wt-...]` headers) anywhere in the tape.

The tape's full append-only list (10 lines, ~34 px each):

```text
01 · Router attached · charter to all
02 · Expanded goal frozen
03 · Two read-only planners chartered
  · Planner facts, interfaces and risks in
04 · Two workers dispatched in worktrees
05 · STATUS from both · one ASK answered
  · Worker results: checks pass
06 · Review PASS · verdict done with evidence
07 · Merged into main · pushed to origin/main
  · Final report closes the cycle
```

Actor state uses three encodings: idle (white fill, grey stroke), active (blue fill/stroke), done (green fill/stroke). Arrows light up only for the active transition; the rework arrow is dashed.

## Frame index

**12 frames at 700 ms** (8.4 s loop). Frame numbers are 1-based; ordinals `01`..`07` are the board milestones named in the approved design.

| Frame | Actor state / arrows | Board tape reveals | Caption |
| --- | --- | --- | --- |
| 1 | `You` → `asuka router` active; board tape empty | — | One prompt arrives at the router |
| 2 | Router active | `01` | Router attaches and posts the charter |
| 3 | Router active; goal badge | `02` | Expanded goal is attached to the board |
| 4 | Router → `P1`, `P2` active | `03` | Two read-only planners fan out |
| 5 | `P1`, `P2` → router return arrows; planners done | `· Planner facts...` | Planners return evidence without edits |
| 6 | Router → `W1`, `W2` active | `04` | Two workers dispatch into isolated worktrees |
| 7 | `W1`, `W2` active; ASK arrow to router | `05` | Workers run in parallel, posting STATUS and one ASK |
| 8 | `W1`, `W2` light up done | `· Worker results...` | Both workers finish with passing checks |
| 9 | Router → `reviewer` active; review gate open | — | Router verifies envelopes and opens the review gate |
| 10 | Reviewer → router PASS; dashed rework arrow to `W2`; verdict badge | `06` | Reviewer passes with one rework note; router posts verdict |
| 11 | `main` → `origin/main` active | — | Board merge brings the lane into main |
| 12 | `origin/main` done; cycle badge | `07`, `· Final report...` | Push to origin/main; final report closes the cycle |

## Render source contract

`assets/swarm-run.html` is the sole render source: one file with inline CSS, one inline `<svg viewBox="0 0 780 520" width="780" height="520">`, and one inline frame index `FRAMES` (array of 12 objects: `{ caption, tapeCount, active, done, arrows }`). Requirements:

- `window.renderFrame(i)` takes a 0-based index, clamps to `0..11`, and sets every visible property from scratch (deterministic and idempotent; no incremental accumulation, no timers by default).
- `?frame=N` (0-based) calls `renderFrame(N)` on load so Playwright can capture each frame directly from `file://`. `?autoplay=1` is the only way to enable a 700 ms loop in a browser.
- Each tape line is a `<g data-tape-line="0..9">` shown iff its index is `< frame.tapeCount`; its text comes from the append-only list above.
- No external `<script>`, `<link>`, `<img>`, `@import`, font or CDN URL. Works offline from `file://`.

## GIF render pipeline

The `mermaid-to-gif` skill's script expects Mermaid and FFmpeg; this source is hand-authored SVG/HTML, so the build uses its existing Playwright environment directly:

- Interpreter: `/tmp/opencode/m2g-venv/bin/python` (already has Playwright/Chromium and Pillow 13.0.0; **no new dependencies**).
- Temp capture script under `/tmp/opencode/` (not committed): headless Chromium at viewport `780x520`, `device_scale_factor=1`, load `file://<worktree>/assets/swarm-run.html?frame=N` for `N=0..11`, wait for `window.renderFrame`, screenshot to 12 PNGs.
- Compose PNGs with Pillow into `assets/swarm-run.gif`: `format="GIF"`, `save_all=True`, `append_images`, `duration=700`, `loop=0`, `optimize=True`, `disposal=2`, palette quantized (128 colours) to stay small.
- Target output: `GIF89a`, `780x520`, exactly 12 frames, 700 ms per frame, **under 3 MB** (aim well under 400 KB).

## README and stale asset changes

Replace `README.md:24-64` (the "How the swarm works" Mermaid flowchart and the "Simulated run" transcript) with a single `## Life of a swarm` section:

- One sentence on the flow from prompt to `origin/main` through planners, workers, review gate, verdict, board merge and push.
- `![Life of a swarm: from prompt to origin/main](assets/swarm-run.gif)`
- A short caption plus a link to the render source: `[assets/swarm-run.html](assets/swarm-run.html)`.
- Keep the existing links to `docs/swarm.md` and `docs/board.md` for the full protocol.

Delete `assets/swarm-run.mmd`; nothing in the repo references it once the transcript is gone.

## Constraints and acceptance

- Only docs and assets change (`assets/swarm-run.html`, `assets/swarm-run.gif`, `assets/swarm-run.mmd` deleted, `README.md:24-64`); no plugin, agent, script or config edits; no new dependencies.
- Zero tool-call syntax in board tape entries; board is append-only (prefix-monotonic across frames).
- `GIF89a`, 12+ frames, 700 ms cadence, under 3 MB.
- 0 broken README relative links.
- `python3 scripts/check-doc-changes.py` exit 0; `git --no-pager diff --check` empty.
- Canonical integration is performed by main via `board_merge` and push, confirmed with `git ls-remote origin HEAD` matching main HEAD.

## Non-goals

- No rewrite of `docs/swarm.md`, `docs/board.md`, `docs/README.md` or the protocol itself; the animation illustrates the documented flow, it does not define a new one.
- No committed render script, no Mermaid source, no CDN dependency, no interactive controls beyond frame selection for capture.
