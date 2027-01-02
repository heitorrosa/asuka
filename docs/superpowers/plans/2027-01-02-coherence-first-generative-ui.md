# Coherence-first generative UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a coherence-first, sandboxed HTML preview tool beside the unchanged `ui_preview` tool in the generative-ui plugin, with host semantic tokens, base CSS and prompt guidance as the sole coherence layer.

**Architecture:** `src/tokens.js` owns the 40 T3 Code semantic tokens, `DEFAULT_THEME_CSS`, `BASE_CSS`, `GUIDANCE` and `checkCoherence`; `src/html.js` validates agent HTML, wraps it in an opaque-origin `<iframe sandbox="allow-scripts allow-forms" srcdoc="...">` carrying a meta CSP, writes the wrapper to a content-addressed `/tmp/opencode/generative-ui/previews/<sha256>.html` path, and returns a plain-text fallback plus a sorted-key JSON descriptor; `index.js` registers the new tool beside the byte-stable 18-part `ui_preview`.

**Tech Stack:** Node built-ins only (`node:crypto`, `node:fs`, `node:path`), `node:test` + `node:assert/strict`, ESM, `@opencode/plugin` `Plugin.define` + `ctx.tool.transform(editor => ...)`.

**Spec:** `/home/h/.config/opencode/docs/superpowers/specs/2027-01-02-coherence-first-generative-ui-design.md`

## Global Constraints

- Plugin-scoped under `/home/h/.config/opencode/plugins/generative-ui`; never edit `/home/h/.opencode/bin/opencode`, core schema, `opencode.json`, `cli.json`, `agents/*.md`, or `plugins/board/**`.
- Keep `ui_preview` name, input schema (`outline: string | object`, `additionalProperties: false`), `{ content: string }` result and the 18 `PARTS` byte-stable; v2.7.0 TUI renders no ` ```ui ` fence (`probe.md:11-14`).
- Host semantic tokens and base CSS are the sole coherence layer, not a component whitelist or a general HTML sanitizer; fixed hex/rgb() colors outside `:root` are advisory warnings only.
- 40 host tokens with exact dark/light values from the spec table; `DEFAULT_THEME_CSS` emits `:root{color-scheme:dark;...}@media (prefers-color-scheme:light){:root{color-scheme:light;...}}`; `BASE_CSS` is upstream `base.css:1-35` with the 8px `html` gutter.
- HTML surface runs in an opaque-origin sandbox: `<iframe sandbox="allow-scripts allow-forms" srcdoc="...">` with NO `allow-same-origin`, `allow-top-navigation`, `allow-popups`; `srcdoc` escapes `&`, `"`, `<`, `>`; inner meta CSP is `default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'` with NO `sandbox` directive (CSP3 §6.3.2 ignores it in `<meta>`).
- Reject viewport-height units `[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?[sld]?v(?:h|b|max)`, fixed outer chrome on `html`/`body`/`:root`, `<meta name="viewport">`, `<base>`, `<meta http-equiv>`, external `src`/`href`, `@import`, non-`data:` `url()`, agent `:root` redefinition of any of the 40 tokens, empty input and input over 256 KiB.
- Deterministic output: identical input yields identical wrapper bytes, `<sha256(html)>.html` path, `file_url` and sorted diagnostics JSON; no timestamps, nonces or randomness.
- Every generated UI has a plain-text fallback (scripts/styles/tags stripped) because v2.7.0 TUI renders no `ui` fence.
- Node built-ins only; no new npm dependencies; exact acceptance commands and pass/fail counts for every lane.

## Review Focus

- Agent `<base>`, `<meta http-equiv>`, external `src`/`href`, `@import` or `url(http...)` attempting CSP/origin escape -> Task 2 test `rejects CSP breakout vectors before writing any file`.
- Agent `</iframe>` in `html` breaking out of the `srcdoc` attribute into the host wrapper -> Task 2 test `escapes & " < > in srcdoc and never emits allow-same-origin`.
- Viewport-height units hidden in `<script>` or `style=` while comments/strings/base64 contain `vh` legitimately -> Task 1 test `rejects viewport-height units in <style>, style= and <script>, skipping comments, strings and base64`.
- Light-mode token drift or agent `:root` overrides of the 40 host tokens -> Task 1 tests `exports exactly 40 frozen TOKENS with exact dark and light values` and `rejects agent :root redefinition of any host token`.
- TUI receiving raw HTML, or two identical calls producing different bytes/paths/diagnostics -> Task 2 tests `htmlToText strips tags, scripts, styles and comments` and `produces identical wrapper bytes, path and diagnostics for identical input`.

## Exact File Map

| Path | Responsibility | Owner task |
| --- | --- | --- |
| `plugins/generative-ui/src/tokens.js` | `TOKENS`, `TOKEN_NAMES`, `DEFAULT_THEME_CSS`, `BASE_CSS`, `GUIDANCE`, `checkCoherence` | 1 |
| `plugins/generative-ui/test/tokens.test.mjs` | Token, CSS, guidance and coherence validator tests | 1 |
| `plugins/generative-ui/src/html.js` | `validateHtml`, `buildPreviewDocument`, `buildWrapper`, `htmlToText`, `htmlPreviewTool`, `registerHtmlTools` | 2 |
| `plugins/generative-ui/test/html.test.mjs` | Wrapper, CSP, fallback, descriptor and determinism tests | 2 |
| `plugins/generative-ui/src/fence.js` | Append `GUIDANCE` to `ui_preview` description only | 3 |
| `plugins/generative-ui/index.js` | Call `registerHtmlTools(editor)` after `registerTools(editor)` | 4 |
| `plugins/generative-ui/test/tools.test.mjs` | Registration and end-to-end tests for both tools | 4 |
| `plugins/generative-ui/README.md` | Document `ui_preview_html`, coherence rules and acceptance | 4 |

All commands below run with workdir `/home/h/.config/opencode/plugins/generative-ui`. Every task's steps implicitly include every Global Constraint above.

### Task 1: Shared host tokens, base CSS, guidance and coherence validator

**Files:**
- Create: `plugins/generative-ui/src/tokens.js`
- Create: `plugins/generative-ui/test/tokens.test.mjs`

**Interfaces:**
- Consumes: the exact 40 dark/light token pairs, `DEFAULT_THEME_CSS` shape, `BASE_CSS` and `GUIDANCE` strings in the spec.
- Produces:
  - `TOKENS` (frozen object, 40 names -> `{ dark: string, light: string }`)
  - `TOKEN_NAMES` (frozen array of the 40 names)
  - `DEFAULT_THEME_CSS` (string)
  - `BASE_CSS` (string)
  - `GUIDANCE` (string combining `THEME_GUIDE`, `LAYOUT_GUIDE`, `PAGE_RULES`)
  - `checkCoherence(html: string) -> { ok: boolean, errors: string[], warnings: string[] }` with lexicographically sorted, de-duplicated diagnostics.

- [ ] **Step 1: Write the failing test**

Create `test/tokens.test.mjs` with exactly these 10 tests using `node:test` and `node:assert/strict`:
1. `exports exactly 40 frozen TOKENS with exact dark and light values`: assert `Object.isFrozen(TOKENS)`, `TOKEN_NAMES.length === 40`, and spot-check `--background` (`#0a0a0a` / `#fcfcfc`), `--foreground` (`#f5f5f5` / `#27272a`), `--accent` (`#346bf1` / `#1b4ed8`), `--chart-6` (`#a3e635` / `#65a30d`), `--radius` (`0.625rem` both), `--font-mono` (both).
2. `DEFAULT_THEME_CSS emits dark :root and a prefers-color-scheme light override`: assert both `:root{color-scheme:dark;` and `@media (prefers-color-scheme:light){:root{color-scheme:light;` are present and all 40 names appear twice.
3. `BASE_CSS matches upstream base sheet`: assert `padding:8px`, `background:var(--background)`, `color:var(--foreground)`, `font-family:var(--font-sans)`, `scrollbar-width:none`, `body` margin 0, `var(--ring)` focus outline, and no `height:100%`.
4. `GUIDANCE contains THEME_GUIDE, LAYOUT_GUIDE and PAGE_RULES`: assert it includes `--chart-1 to --chart-6`, `728px desktop`, `8px html gutter`, `vh, vb, vmax`.
5. `rejects viewport-height units in <style>, style= and <script>, skipping comments, strings and base64`: assert `checkCoherence` errors for `<style>.a{height:100vh}</style>`, `<div style="height:50svh">`, and `<script>const s="height:10vb"</script>`; assert no viewport-height error for `/* 100vh */`, `content:"100vh"`, and `data:image/png;base64,AAAAvhBB`.
6. `rejects fixed outer chrome on html, body and :root`: assert errors for `html{background:#000}`, `body{border:1px solid red}`, `:root{padding:32px}`, `html,body{height:100%}`, and `body{position:fixed}`.
7. `rejects agent :root redefinition of any host token`: assert errors for `:root{--background:#fff}` and `:root{--chart-3:red}`.
8. `advisory fixed colors and small inner padding produce warnings only`: assert `ok === true`, `errors.length === 0` and `warnings.length > 0` for `<div style="color:#ff0000;padding:4px">hi</div>`.
9. `returns sorted, de-duplicated diagnostics`: assert `errors` and `warnings` equal their own `[...new Set(x)].sort()` for input with several violations.
10. `checkCoherence is deterministic`: assert `deepStrictEqual(checkCoherence(html), checkCoherence(html))` and `deepStrictEqual(JSON.stringify(checkCoherence(a).errors), JSON.stringify(checkCoherence(a).errors))`.

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/tokens.test.mjs`
Expected: FAIL (10 tests fail because `src/tokens.js` does not exist).

- [ ] **Step 3: Implement `src/tokens.js`**

Export frozen `TOKENS`, `TOKEN_NAMES`, `DEFAULT_THEME_CSS`, `BASE_CSS`, `GUIDANCE` and `checkCoherence(html)`. Use the exact spec values; build `DEFAULT_THEME_CSS` from `TOKENS` with `rootRule` shape (`:root{color-scheme:dark;...}@media (prefers-color-scheme:light){:root{color-scheme:light;...}}`); embed upstream `base.css:1-35` verbatim; concatenate the three upstream guidance strings with an adapted self-contained clause. Implement `checkCoherence` with the exact viewport-height regex from Global Constraints applied to `<style>` blocks, `style="..."` attributes and `<script>` bodies after stripping CSS comments, quoted strings and `data:` base64 payloads; outer-chrome checks scoped to `html`, `body`, `:root` selectors; `:root` token-redefinition check for all 40 `TOKEN_NAMES`; advisory `#hex`/`rgb()`/`hsl()` outside `:root` and inner padding below 16px; sorted, de-duplicated `errors` and `warnings`.

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test test/tokens.test.mjs`
Expected: PASS (10 pass, 0 fail, 0 skip).
Run: `node --check src/tokens.js`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add plugins/generative-ui/src/tokens.js plugins/generative-ui/test/tokens.test.mjs
git commit -m "feat(generative-ui): shared host tokens, base CSS, guidance and coherence validator"
```

### Task 2: Sandboxed preview wrapper, CSP, descriptor and plain-text fallback

**Files:**
- Create: `plugins/generative-ui/src/html.js`
- Create: `plugins/generative-ui/test/html.test.mjs`

**Interfaces:**
- Consumes: `TOKEN_NAMES`, `DEFAULT_THEME_CSS`, `BASE_CSS`, `GUIDANCE`, `checkCoherence` from Task 1.
- Produces:
  - `validateHtml(input: unknown) -> { ok: boolean, errors: string[], source: string }`
  - `buildPreviewDocument(html: string, title?: string) -> string`
  - `buildWrapper(doc: string, title?: string) -> string`
  - `htmlToText(html: string) -> string`
  - `htmlPreviewTool() -> { name: "ui_preview_html", description: string, input: object, execute(args): Promise<{ content: string }> }`
  - `registerHtmlTools(editor: { add(tool): void }) -> void`

- [ ] **Step 1: Write the failing test**

Create `test/html.test.mjs` with exactly these 12 tests:
1. `buildPreviewDocument injects DEFAULT_THEME_CSS, BASE_CSS, CSP meta and agent HTML`: assert all four appear and no timestamp/nonce appears.
2. `CSP meta is exact and omits the ignored sandbox directive`: assert `content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'"` and no `sandbox` in `<meta http-equiv="Content-Security-Policy"`.
3. `escapes & " < > in srcdoc and never emits allow-same-origin`: pass `</iframe><script>alert(1)</script>` through `buildWrapper`; assert `&lt;/iframe&gt;` in output, no raw `</iframe>` inside `srcdoc`, `sandbox="allow-scripts allow-forms"`, and no `allow-same-origin`, `allow-top-navigation`, `allow-popups`, `allow-scripts allow-same-origin`.
4. `rejects CSP breakout vectors before writing any file`: assert `validateHtml` errors for `<base href="https://x/">`, `<meta http-equiv="refresh" content="0;url=https://x/">`, `<script src="https://x/a.js">`, `<link href="https://x/a.css">`, `@import url(https://x/a.css)`, `url(http://x/a.png)`, `url(file:///etc/passwd)`, and `data:text/html,<script>`.
5. `propagates coherence errors and enforces size and emptiness`: assert errors for `<style>html{height:100vh}</style>`, `html{background:#000}`, empty string, and `'a'.repeat(256 * 1024 + 1)`.
6. `htmlToText strips tags, scripts, styles and comments`: assert `<p>Hello <b>world</b></p><script>alert(1)</script><style>body{}</style><!-- x -->` yields `Hello world` and contains no `<` or `alert(1)`.
7. `htmlPreviewTool exposes the frozen ui_preview_html schema`: assert `name === "ui_preview_html"`, `input.required` deep-equals `["html"]`, `input.additionalProperties === false`, and `Object.keys(input.properties)` deep-equals `["html", "title"]`.
8. `execute returns plain-text fallback plus one sorted-key JSON descriptor`: for `<h1>Hello</h1>`, assert `content` includes `Hello`, includes exactly one line matching `/^\{.*\}$/` after trimming, and its parsed keys deep-equal `["bytes","diagnostics","file_url","kind","path","sha256","version"]` in sorted order with `version === 1`, `kind === "html"`, `diagnostics` deep-equal `[]`.
9. `descriptor path and file_url are content-addressed under /tmp/opencode/generative-ui/previews`: assert `path === "/tmp/opencode/generative-ui/previews/" + sha256 + ".html"`, `file_url === "file://" + path`, `sha256` equals `createHash("sha256").update(html,"utf8").digest("hex")`, and `bytes` equals the written wrapper byte length.
10. `written preview file equals buildWrapper(buildPreviewDocument(html, title), title)`: read the written path and compare buffers.
11. `produces identical wrapper bytes, path and diagnostics for identical input`: call `execute` twice with identical input; assert `Buffer.compare(htmlA, htmlB) === 0` and identical descriptor lines.
12. `distinct inputs produce distinct sha256 paths`: assert two different valid HTML strings yield different `sha256` values.

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/html.test.mjs`
Expected: FAIL (12 tests fail because `src/html.js` does not exist).

- [ ] **Step 3: Implement `src/html.js`**

Implement `validateHtml` (call `checkCoherence`, add hard checks for empty/oversize input, `<base>`, `<meta http-equiv>`, external `src`/`href`, `@import`, non-`data:` `url()`, `data:text/html`, and viewport meta; sorted errors). Implement `buildPreviewDocument` and `buildWrapper` exactly per the spec's Document and wrapper contract, escaping `& " < >` in `srcdoc` and `title`. Implement `htmlToText` by removing `<script>`, `<style>`, comments and tags, collapsing whitespace and truncating to 4000 characters. Implement `htmlPreviewTool()` returning `{ content }` with the plain-text fallback and sorted-key JSON descriptor (use `JSON.stringify` with explicitly sorted keys), writing the wrapper to `/tmp/opencode/generative-ui/previews/<sha256(html)>.html` via `node:fs` `mkdirSync(...,{recursive:true})` + `writeFileSync`; on validation failure return the sorted diagnostics and write nothing. Implement `registerHtmlTools(editor)` calling `editor.add(htmlPreviewTool())`.

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test test/html.test.mjs`
Expected: PASS (12 pass, 0 fail, 0 skip).
Run: `node --check src/html.js`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add plugins/generative-ui/src/html.js plugins/generative-ui/test/html.test.mjs
git commit -m "feat(generative-ui): sandboxed HTML preview wrapper and descriptor"
```

### Task 3: Prompt guidance in `ui_preview` description

**Files:**
- Modify: `plugins/generative-ui/src/fence.js`

**Interfaces:**
- Consumes: `GUIDANCE` from Task 1.
- Produces: unchanged `uiPreviewTool()` and `registerTools(editor)` signatures; description only gains `GUIDANCE`.

- [ ] **Step 1: Verify baseline**

Run: `node --test test/fence.test.mjs`
Expected: PASS (11 pass, 0 fail, 0 skip).

- [ ] **Step 2: Append `GUIDANCE` to the `ui_preview` description**

In `uiPreviewTool()` (`src/fence.js:234-256`), import `GUIDANCE` from `./tokens.js` and append it to the existing `description` string. Do not change `name`, `input`, `validateOutline`, `plainText`, `renderFence`, or the returned object shape.

- [ ] **Step 3: Verify fence stability**

Run: `node --test test/fence.test.mjs`
Expected: PASS (11 pass, 0 fail, 0 skip).
Run: `node --check src/fence.js`
Expected: exit 0.

- [ ] **Step 4: Commit**

```bash
git add plugins/generative-ui/src/fence.js
git commit -m "docs(generative-ui): share host guidance in ui_preview description"
```

### Task 4: Tool registration, README and combined acceptance

**Files:**
- Modify: `plugins/generative-ui/index.js`
- Modify: `plugins/generative-ui/README.md`
- Modify: `plugins/generative-ui/test/tools.test.mjs`

**Interfaces:**
- Consumes: `registerTools` from `src/fence.js`, `registerHtmlTools` and `htmlPreviewTool` from Task 2, `GUIDANCE` from Task 1.
- Produces: `index.js` registering both tools in order (`["ui_preview", "ui_preview_html"]`); 7 passing tests in `test/tools.test.mjs`; updated README acceptance.

- [ ] **Step 1: Write the 4 failing tests**

Extend `test/tools.test.mjs` (keep its 3 existing tests unchanged) with:
1. `registerTools and registerHtmlTools register ["ui_preview", "ui_preview_html"] in order`: collect added tool names on a mock editor.
2. `ui_preview description carries GUIDANCE and output keys stay ["content"]`: assert description includes `--chart-1 to --chart-6` and `Object.keys(result)` deep-equals `["content"]`.
3. `ui_preview_html executes valid HTML with descriptor and plain-text fallback`: call `htmlPreviewTool().execute({ html: "<p>Coherence</p>", title: "Demo" })`, assert fallback text, sorted-key JSON line, `version === 1`, `kind === "html"`, and file exists at descriptor `path`.
4. `ui_preview_html rejects unsafe HTML without writing a file`: call with `<style>body{height:100vh}</style>`, assert diagnostics include a viewport-height error and `diagnostics` is sorted; no new preview file written.

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test test/tools.test.mjs`
Expected: FAIL (4 new tests fail; 3 existing pass).

- [ ] **Step 3: Wire `registerHtmlTools` and update README**

In `index.js`, import `registerHtmlTools` from `./src/html.js` and call `registerHtmlTools(editor)` immediately after `registerTools(editor)` inside `ctx.tool.transform`. In `README.md`, document `ui_preview_html` (sandbox, meta CSP, token coherence, plain-text fallback, `file_url` descriptor), note that `ui_preview` and the 18-part catalog stay unchanged, and replace the acceptance section with the Final Combined Acceptance commands and counts.

- [ ] **Step 4: Run test to verify it passes**

Run: `node --test test/tools.test.mjs`
Expected: PASS (7 pass, 0 fail, 0 skip).
Run: `node --check index.js`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add plugins/generative-ui/index.js plugins/generative-ui/README.md plugins/generative-ui/test/tools.test.mjs
git commit -m "feat(generative-ui): register sandboxed HTML preview tool and update docs"
```

## Final Combined Acceptance

Run with workdir `/home/h/.config/opencode/plugins/generative-ui`:

1. `node --test test/*.test.mjs` -> **40 pass / 0 fail / 0 skip** (tokens 10 + html 12 + fence 11 + tools 7).
2. `node --check index.js && node --check src/catalog.js && node --check src/fence.js && node --check src/tokens.js && node --check src/html.js` -> **5 checks, 5 exit 0**.
3. Determinism is asserted inside `test/html.test.mjs` (`Buffer.compare(htmlA, htmlB) === 0` and identical sorted diagnostics JSON) — no separate `node -e` command, because `read_shell` permits `node` only as `node --check <file>`.
4. Scoped tree check from `/home/h/.config/opencode`: `git status --short` shows only the files in the Exact File Map (plus any unrelated pre-existing modifications outside `plugins/generative-ui`), and `git diff --check` exits 0 for the lane's changes.
