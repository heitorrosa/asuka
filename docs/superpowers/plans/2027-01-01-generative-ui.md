# Generative UI Plugin + OpenTUI LaTeX/Image Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a separate `generative-ui` plugin under `/home/h/.config/opencode/plugins` that emits upstream `ui`-fence style generative output, and decide with measured evidence whether native LaTeX and image rendering should be enabled in OpenTUI under Kitty on Linux.

**Architecture:** Four disjoint lanes. Lane 1 probes the installed v2.7.0 host read-only and records verdicts in `probe.md`; Lane 2 implements the `ui_preview` tool, 19-part fence validator, renderer and tests using the local `Plugin.define` + `ctx.tool.transform` registration pattern; Lane 3 adds an optional, feature-detected GUI `AddCodeBlock("ui")` seam that degrades to a no-op when host APIs are absent; Lane 4 evaluates OpenTUI LaTeX/image enablement and records the go/no-go decision without editing config. Autoload of every `plugins/*` directory needs no `opencode.json` change.

**Tech Stack:** Node.js v26.15.1 built-ins only (`node:test`, `node:assert/strict`), plain JS (`Plugin.define` / `ctx.tool.transform`, upstream `ctx.AddCodeBlock` / `ui.genUi`), upstream ```ui fence grammar (rune-parts CHAT profile), Kitty graphics protocol; no npm dependencies or build step.

**Spec:** `/home/h/.local/share/opencode/board/briefs/ses_d2d091c3effetwLMWiTXre71iV/t-mydsp5qu-302d.md` (synthesized planner facts); upstream seam `/packages/desktop/plugins/rune-ui/init.js:1-15`, grammar `/skills/rune-ui/SKILL.md:1-120`, checker `/crates/rune-parts/src/check.rs:14,26`, consumer `/crates/session-view/src/genui/mod.rs:1,105`.

## Global Constraints

- Host is OpenCode v2.7.0 at `/home/h/.opencode/bin/opencode`; it embeds `genui.6b93b676902b.wasm` and `rune-ui.psbcpack` but has **no** plain-text `ui.markdown`, `defineWindow`, `ui.genUi` or `rune-parts` strings. Local GUI plugin contract is 1.22 (`/home/h/.config/opencode/plugins/gui/gui/plugin.toml:1-12`, `gui/init.ts:5`, `gui/app.ts:3`, `gui/src/index.ts:88-101` `ctx.rpc.register`); upstream `AddCodeBlock` contract is 1.0. Treat the `ui` fence render path as **unverified** until Lane 1's live probe returns `SUPPORTED`.
- Registration pattern (exact): `Plugin.define({ id, async setup(ctx) { await ctx.tool.transform(editor => editor.add(spec)) } })`, mirroring `/home/h/.config/opencode/plugins/read-shell/index.js:29-57` and `/home/h/.config/opencode/plugins/board/src/index.js:68-70,215-228`; tool specs return `{ content: string }` (`/home/h/.config/opencode/plugins/board/src/tools/board.js:67-95`). Autoload: `/home/h/.config/opencode/docs/setup.md:11` and `/home/h/.local/share/opencode/log/opencode.log:36-41` load every `plugins/*` dir.
- Fence grammar (exact): ```ui, 19 parts `row,col,box,screen,phone,arrow,title,text,item,kv,say,tools,from,toggle,button,field,chips,rule`; 2-space indent; spaces only (no tabs); <=120 lines; <=4 frames; <=32 words/line; tones `{done}`, `{risk}`, `{proposal}`, `{working}`, `{accent}`; checker `/crates/rune-parts/src/check.rs:14,26` CHAT profile; `genui::split(body, streaming)` `/crates/session-view/src/genui/mod.rs:1,105` consumes assistant reply text.
- LaTeX is ON by default in v2.7.0: builtin `opencode.latex` @192117372 registers `latex`/`math` code-block and inline math renderers, enabled by reconciler @188588000, disable via `plugins:["-opencode.latex"]`; `extensions=["math"]` @188853657/@188853816 gated by `conceal`=`session.markdown==="rendered"` @188970790; `/home/h/.config/opencode/cli.json:9` already sets `markdown:"rendered"`. TUI math renders KaTeX AST to text cells @192093921/@192081960 (never raster); web renders KaTeX DOM. No `extensions:["math"]` setting exists.
- Images: `/home/h/.config/opencode/cli.json:12` `session.image_preview:true`, `:23` `prompt.image_preview:false`; Kitty compiled in (`OPENTUI_GRAPHICS`, `OPENTUI_IMAGE_PROTOCOL` @176267451,@176948186; probe `ESC_Ga=T,t=f,f=100,q=2;` @16232094-16232336; `kittyImageTransport` raw|zlib|file @176941453/@176956950); transcript images gated by `rich_media` (`E0()=MDH("rich_media",...)` @188476497, `im()` @188476602, `Lz` @189052600 max 3). Live PIDs 5278, 104606, 85393 have `TERM=xterm-kitty`, `COLORTERM=truecolor`, no `OPENTUI_*` overrides. Forcing `OPENTUI_IMAGE_PROTOCOL=kitty` outside Kitty prints raw escapes.
- Verification baseline Node v26.15.1: board suite 363 tests / 358 pass / 0 fail / 5 skip (`node --test test/*.test.js` in `plugins/board`), gui 22/22 (`node --test test/*.test.mjs` in `plugins/gui`), read-shell 15/15 (`node --test test/*.test.js` in `plugins/read-shell`). `read_shell` allows node only `node --check <file>`, so test runners must use the worker's full shell.
- Hard no-touch list for all lanes: `opencode.json`, `cli.json`, `plugins/board/**`, `plugins/gui/**`, `plugins/read-shell/**`, `plugins/reload/**`, `plugins/sessions/**`, `agents/**`, live PIDs 5278/104606/85393, and any `opencode service restart` / reload trigger. `plugins/reload/src/index.js:43-51,61-91` kills the running session via a detached restart with a 30 s lock.
- No new dependencies; test style is dependency-free `node:test` + `node:assert/strict` (`plugins/board/docs/TESTING.md:3-5,13,32,73`) and `*.test.mjs` for ESM plugin entrypoints (`plugins/gui/test/window-v2.test.mjs:8-48`, `rpc-snapshot.test.mjs:7-26`).

## Review Focus

- **Fence grammar violation accepted or falsely rejected:** tabs, >120 lines, >4 frames, >32 words/line, bad indent, unknown part, unknown tone; pinned by Lane 2 Step 2 (`test/fence.test.mjs` asserts each limit is rejected and a canonical 19-part outline is accepted).
- **Tool registration contract mismatch:** wrong plugin id, missing `ctx.tool.transform`, or a spec that does not return `{content: string}`; pinned by Lane 2 Step 4 (`test/tools.test.mjs` fake `editor.add` registry from `plugins/board/test/tools.test.js:72-78`).
- **GUI seam crash on a host without upstream APIs:** calling `ctx.AddCodeBlock` or `ui.genUi` when either is absent; pinned by Lane 3 Step 3 (`test/window-seam.test.mjs` asserts registration with both APIs and clean no-op with either missing).
- **Upstream `ui` fence misread as working in v2.7.0:** embedded wasm/psbcpack mistaken for a live renderer, so plain-text fences are shipped as "generative UI"; pinned by Lane 1 Step 3 (measured binary + isolated host probe verdicts) and Lane 3 Step 3 guard.
- **Unsafe LaTeX/image enablement or baseline regression:** raw Kitty escapes outside Kitty, `rich_media`/`conceal` assumptions, or edits breaking existing suites; pinned by Lane 4 Step 3 (evidence-to-verdict assertions, no config mutation) and Lane 4 Step 4 (three baseline suite commands unchanged).

## Exact File Map (disjoint ownership)

| Lane | Task ID | Creates / owns (only these files) | No edits to |
| --- | --- | --- | --- |
| 1 — Runtime probe | `t-mydsp5rb-689c` | `/home/h/.config/opencode/plugins/generative-ui/probe.md` | everything else |
| 2 — Plugin core | `t-mydsp5ry-3d80` | `/home/h/.config/opencode/plugins/generative-ui/{index.js,src/catalog.js,src/fence.js,test/fence.test.mjs,test/tools.test.mjs,README.md}` | everything else |
| 3 — GUI window seam | `t-mydsp5s9-dd39` | `/home/h/.config/opencode/plugins/generative-ui/{gui/plugin.toml,gui/init.js,test/window-seam.test.mjs}` | everything else |
| 4 — OpenTUI eval + gate | new task after plan review | `/home/h/.config/opencode/plugins/generative-ui/opentui-eval.md` | everything else including `cli.json`, `opencode.json` |

No lane writes to `/home/h/.config/opencode/docs/superpowers/plans/2027-01-01-generative-ui.md` (this plan). Every lane commits only inside its own file list; main integrates via `board_merge`.

---

### Lane 1 (Task 1): Read-only runtime probe of v2.7.0 seams

**Files:**
- Create: `/home/h/.config/opencode/plugins/generative-ui/probe.md`
- Test: none (evidence document; exact commands recorded verbatim)

**Interfaces:**
- Consumes: `/home/h/.opencode/bin/opencode`, `/home/h/.config/opencode/cli.json`, `/proc/5278/environ`, `/proc/104606/environ`, `/proc/85393/environ`, `/home/h/.local/share/opencode/log/opencode.log`.
- Produces: three `SUPPORTED` / `UNSUPPORTED` / `UNRESOLVED` verdicts with measured command + output in `probe.md`:
  1. `ui_fence_render`: does installed v2.7.0 render a ```ui fence?
  2. `opentui_math`: what does OpenTUI render for `$$\int_0^1 x^2 dx$$` and fenced ```latex under current `cli.json`?
  3. `kitty_images`: is `rich_media` required for transcript images, and is `OPENTUI_IMAGE_PROTOCOL=kitty` safe only inside Kitty?

- [ ] **Step 1: Binary and config evidence (read-only)**

  ```bash
  strings /home/h/.opencode/bin/opencode | grep -E 'AddCodeBlock|genUi|ui\.markdown|rune-ui|opencode\.latex|genui\..*\.wasm'
  opencode debug config
  opencode debug paths
  for p in 5278 104606 85393; do tr '\0' '\n' < /proc/$p/environ | grep -E '^(TERM|COLORTERM|OPENTUI_|KITTY_)'; done
  ```

  Capture stdout/exit codes verbatim in `probe.md`. Do not call `opencode` in a way that mutates config or triggers a service restart.

- [ ] **Step 2: Isolated host probe (no live session disturbance)**

  If feasible without touching the main server, run an isolated `OPENCODE_CONFIG_DIR` (and `--standalone` if supported) with a scratch ```ui fence and verify whether output is rendered or plain text. Record the exact command and observed bytes; if isolation is not possible, record `UNRESOLVED` with the reason rather than guessing.

- [ ] **Step 3: Verdict table**

  Write `probe.md` with the three verdicts plus a Kitty graphics query result (`ESC_Ga=T,t=f,f=100,q=2;` reply if available, and the `Protocol: kitty · ...` line from the media viewer when visible). Assert each verdict has its supporting command and output:

  ```bash
  grep -cE 'SUPPORTED|UNSUPPORTED|UNRESOLVED' /home/h/.config/opencode/plugins/generative-ui/probe.md
  ```

  Expected: >= 3 (one per question).

- [ ] **Step 4: Commit**

  ```bash
  cd /home/h/.config/opencode && git add plugins/generative-ui/probe.md && git commit -m "probe v2.7.0 ui fence, math and Kitty image seams"
  ```

### Lane 2 (Task 2): `generative-ui` plugin core and `ui_preview` tool

**Files:**
- Create: `/home/h/.config/opencode/plugins/generative-ui/index.js`
- Create: `/home/h/.config/opencode/plugins/generative-ui/src/catalog.js`
- Create: `/home/h/.config/opencode/plugins/generative-ui/src/fence.js`
- Test: `/home/h/.config/opencode/plugins/generative-ui/test/fence.test.mjs`, `/home/h/.config/opencode/plugins/generative-ui/test/tools.test.mjs`
- Create: `/home/h/.config/opencode/plugins/generative-ui/README.md`

**Interfaces:**
- Consumes: `Plugin.define` / `ctx.tool.transform` / `{content: string}` tool-spec shape from `/home/h/.config/opencode/plugins/read-shell/index.js:29-57` and `/home/h/.config/opencode/plugins/board/src/tools/board.js:67-95`; 19-part grammar and limits from `/skills/rune-ui/SKILL.md:1-120`.
- Produces:
  - `src/catalog.js`: `PARTS` (the 19 part names), `TONES` (`done`, `risk`, `proposal`, `working`, `accent`), `LIMITS` (`maxLines: 120`, `maxFrames: 4`, `maxWordsPerLine: 32`, `indent: 2`).
  - `src/fence.js`: `validateOutline(input: string | object) -> { ok: boolean, errors: string[], source: string }` and `renderFence(source: string) -> string` returning the ```ui fenced block plus a plain-text fallback for TUI hosts that do not render `ui` fences.
  - `index.js`: `Plugin.define({ id: "generative-ui", async setup(ctx) { ... } })` registering tool `ui_preview`, whose spec returns `{ content: string }` with the validated fence text or validation errors.
  - `README.md`: tool usage, grammar summary, and TUI plain-text degradation note.

- [ ] **Step 1: Write the failing fence tests**

  In `test/fence.test.mjs` import `validateOutline` and `renderFence` from `../src/fence.js`. Assert: a canonical outline using all 19 parts and all 5 tones passes with `ok === true` and `source` preserved; each of these is rejected (`ok === false`, `errors.length > 0`): a tab character, >120 lines, >4 frames, >32 words on one line, 4-space indent, unknown part name, unknown tone. Assert `renderFence(valid.source)` starts with `` ```ui ``, ends with `` ``` ``, and includes the source plus a plain-text fallback section.

- [ ] **Step 2: Run tests to verify they fail**

  ```bash
  cd /home/h/.config/opencode/plugins/generative-ui && node --test test/fence.test.mjs
  ```

  Expected: FAIL (`ERR_MODULE_NOT_FOUND` for `../src/fence.js`).

- [ ] **Step 3: Implement `src/catalog.js` and `src/fence.js`**

  `src/catalog.js` exports the exact `PARTS`, `TONES`, `LIMITS` values above. `validateOutline` accepts either a string outline or a structured object serialized to 2-space-indented lines; validates spaces-only indentation in 2-space multiples, no tabs, line/frame/word limits, part names against `PARTS`, and tones against `TONES`. `renderFence` wraps `source` in `` ```ui\n...\n``` `` and appends a readable plain-text fallback. No external packages.

- [ ] **Step 4: Write and run the registration test, then implement `index.js`**

  In `test/tools.test.mjs`, stub `@opencode/plugin` with a fake `editor.add` registry following `/home/h/.config/opencode/plugins/board/test/tools.test.js:72-78`, load `index.js`, and assert: plugin id is `"generative-ui"`, `setup(ctx)` calls `ctx.tool.transform`, the registered spec is named `ui_preview`, and invoking its handler with a valid outline returns `{ content: string }` containing `` ```ui `` while an invalid outline returns `{ content: string }` containing the validation error.

  Run: `node --test test/*.test.mjs`
  Expected: PASS (all fence + registration tests, 0 fail).

- [ ] **Step 5: Document and syntax-check, then commit**

  Write `README.md` (usage of `ui_preview`, grammar constraints, plain-text TUI fallback, pointer to `probe.md` for host support). Run:

  ```bash
  cd /home/h/.config/opencode/plugins/generative-ui && node --check index.js && node --check src/catalog.js && node --check src/fence.js
  cd /home/h/.config/opencode && git add plugins/generative-ui && git commit -m "add generative-ui plugin core and ui_preview tool"
  ```

  Stage only this lane's files.

### Lane 3 (Task 3): Optional GUI `AddCodeBlock("ui")` window seam

**Files:**
- Create: `/home/h/.config/opencode/plugins/generative-ui/gui/plugin.toml`
- Create: `/home/h/.config/opencode/plugins/generative-ui/gui/init.js`
- Test: `/home/h/.config/opencode/plugins/generative-ui/test/window-seam.test.mjs`

**Interfaces:**
- Consumes: Lane 1 `ui_fence_render` verdict from `probe.md`; upstream seam `/packages/desktop/plugins/rune-ui/init.js:1-15`: `ctx.AddCodeBlock({id:"outline", languages:["ui"], render(_view,props){ return ui.genUi({source:props.code, streaming:props.streaming}) }})` (contract 1.0); local test stub pattern `/home/h/.config/opencode/plugins/gui/test/window-v2.test.mjs:8-48` (`registerHooks` + `stripTypeScriptTypes` stubs of `@opencode/plugin`, `/rpc`, `/ui`) and `/home/h/.config/opencode/plugins/gui/gui/plugin.toml:1-12` (contract 1.22, `capabilities=["server-rpc"]`).
- Produces: `gui/plugin.toml` (minimal contract/capability metadata) and `gui/init.js` (plain JS, no build/deps) that calls `ctx.AddCodeBlock({id:"outline", languages:["ui"], render(_view, props) { return ui.genUi({ source: props.code, streaming: props.streaming }) }})` **only** when both `ctx.AddCodeBlock` and `ui.genUi` are functions; otherwise no-op with the one-line comment `shortcut: local host contract may not expose AddCodeBlock/ui.genUi, upgrade when v2.7.0 GUI contract confirms`.

- [ ] **Step 1: Write the failing seam tests**

  In `test/window-seam.test.mjs`, stub `@opencode/plugin` using `registerHooks` + `stripTypeScriptTypes` and load `gui/init.js`. Assert: (a) with both `ctx.AddCodeBlock` and `ui.genUi` present, `AddCodeBlock` is called once with `languages:["ui"]` and its `render` passes `{source: props.code, streaming: props.streaming}` to `ui.genUi`; (b) with `ui.genUi` missing, no call and no throw; (c) with `ctx.AddCodeBlock` missing, no call and no throw.

- [ ] **Step 2: Run tests to verify they fail**

  ```bash
  cd /home/h/.config/opencode/plugins/generative-ui && node --test test/window-seam.test.mjs
  ```

  Expected: FAIL (`ERR_MODULE_NOT_FOUND` for `gui/init.js`).

- [ ] **Step 3: Implement `gui/plugin.toml` and `gui/init.js`**

  Minimal TOML metadata plus the guarded `AddCodeBlock` registration above. Do not import from `@opencode/ui` at module top level when it may be absent; obtain `ui.genUi` only inside the guard/render path.

- [ ] **Step 4: Run tests and syntax-check, then commit**

  ```bash
  cd /home/h/.config/opencode/plugins/generative-ui && node --test test/window-seam.test.mjs && node --check gui/init.js
  cd /home/h/.config/opencode && git add plugins/generative-ui/gui/plugin.toml plugins/generative-ui/gui/init.js plugins/generative-ui/test/window-seam.test.mjs && git commit -m "add guarded gui ui-fence seam"
  ```

  Expected: PASS (3 assertions, 0 fail; `node --check` exit 0).

### Lane 4 (Task 4): OpenTUI LaTeX and image enablement evaluation

**Files:**
- Create: `/home/h/.config/opencode/plugins/generative-ui/opentui-eval.md`
- Test: assertion command below plus the three baseline suites (read-only regressions)

**Interfaces:**
- Consumes: Lane 1 `opentui_math` and `kitty_images` verdicts and measured command output in `probe.md`; `/home/h/.config/opencode/cli.json:9,12,23`; LaTeX builtin facts @192117372, @188588000, @188853657, @188853816, @188970790, @192093921, @192081960; Kitty facts @176267451, @176948186, @16232094-16232336, @176941453, @176956950, @188476497, @188476602, @189052600.
- Produces: `opentui-eval.md` with two explicit decisions (`latex: ENABLE-AS-IS | DISABLE | NO-CHANGE`, `images: ENABLE | NO-CHANGE`), each justified by the measured evidence, the exact env/config conditions under which it holds, and the explicit statement that no `cli.json` or `opencode.json` edit was made. Decision rule: LaTeX already ON and gated on `session.markdown:"rendered"` → default `NO-CHANGE` (document builtin `opencode.latex` and the `plugins:["-opencode.latex"]` disable switch); images → `NO-CHANGE` unless Lane 1 proves an actual Kitty graphics reply and the `rich_media` gate is satisfied, since forcing `OPENTUI_IMAGE_PROTOCOL=kitty` outside Kitty prints raw escapes.

- [ ] **Step 1: Record the evidence-to-decision matrix**

  Copy the exact commands and outputs from Lane 1 `probe.md` for `$$\int_0^1 x^2 dx$$`, fenced ```latex, Kitty query reply, and transcript image / `rich_media` behavior. Map each to the binary facts above (reconciler, `conceal`, `kittyImageTransport`, `Lz` max 3).

- [ ] **Step 2: Write the verdict file and assert its contract**

  Write `opentui-eval.md` with `latex:` and `images:` decision lines, conditions, and `config edits: none`. Verify:

  ```bash
  grep -cE '^(latex|images): (ENABLE-AS-IS|DISABLE|ENABLE|NO-CHANGE)' /home/h/.config/opencode/plugins/generative-ui/opentui-eval.md
  ```

  Expected: 2.

- [ ] **Step 3: Regression check against baseline suites**

  ```bash
  cd /home/h/.config/opencode/plugins/board && node --test test/*.test.js
  cd /home/h/.config/opencode/plugins/gui && node --test test/*.test.mjs
  cd /home/h/.config/opencode/plugins/read-shell && node --test test/*.test.js
  ```

  Expected: board 363 tests / 358 pass / 0 fail / 5 skipped; gui 22 pass / 0 fail; read-shell 15 pass / 0 fail. Use the worker's full shell, not `read_shell` (which allows node only `node --check <file>`).

- [ ] **Step 4: Commit**

  ```bash
  cd /home/h/.config/opencode && git add plugins/generative-ui/opentui-eval.md && git commit -m "record OpenTUI LaTeX and Kitty image evaluation"
  ```

## Final Combined Acceptance

```bash
cd /home/h/.config/opencode/plugins/generative-ui && node --test test/*.test.mjs && node --check index.js && node --check src/catalog.js && node --check src/fence.js && node --check gui/init.js
```

Expected: all Lane 2 and Lane 3 tests PASS, 0 fail, `node --check` exit 0 for all four JS files; `probe.md` has >= 3 verdicts; `opentui-eval.md` has 2 decisions; the three baseline suites from Lane 4 Step 3 are unchanged. Main runs `board_merge` for each done lane and does not restart the live service while the board session is active.
