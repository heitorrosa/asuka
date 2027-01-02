# Coherence-first generative UI design (2027-01-02)

## Intent and why

v2.7.0 of the installed OpenCode binary renders no ` ```ui ` fence: `probe.md:11-14` records `AddCodeBlock=0`, `genUi=0`, ` ```ui=0 `, and only `latex`/`mermaid` code-block renderers; a live isolated probe showed the fence as literal JSON text. Upstream T3 Code supports arbitrary agent HTML/CSS/JS in a native WebView (`htmlRender.ts`), but that surface is not present in the local binary and cannot be added without editing `/home/h/.opencode/bin/opencode` or core schema (`session-message.ts:208` is a `text|reasoning|tool` union; `catalog.rs:40-59` and `check.rs:100-104` hard-code the 18-part catalog with no new-part hook).

The goal is a coherence-first generative UI layer inside the existing plugin: agents get a free-form HTML/CSS/JS preview surface beyond the static 18-part catalog, while visual coherence comes from **shared host semantic tokens + base CSS + prompt guidance**, not from a component whitelist or an HTML sanitizer. Every tool result carries a plain-text fallback because the v2.7.0 TUI renders no `ui` fence.

Upstream evidence: `github.com/pingdotgg/t3code/main/packages/shared/src/htmlRender.ts` (`htmlRenderTheme`, `rootRule`, `HTML_RENDER_THEME_GUIDE`, `HTML_RENDER_LAYOUT_GUIDE`, `base.css`) and `apps/server/src/mcp/toolkits/html/tools.ts` (`PAGE_RULES`); local evidence: `probe.md`, `README.md`, `src/fence.js`, `src/catalog.js`, `index.js`.

## Frozen surface and scope

- Plugin-scoped under `/home/h/.config/opencode/plugins/generative-ui`. No edits to `/home/h/.opencode/bin/opencode`, core schema, `opencode.json`, `cli.json`, `agents/*.md`, or `plugins/board/**`.
- `ui_preview` keeps its exact name, input schema (`outline` as `string | object`, `additionalProperties: false`), and execute result (`{ content: string }` only). `test/tools.test.mjs:10,32` and all 11 tests in `test/fence.test.mjs` stay green byte-for-byte.
- The 18-part `PARTS` in `src/catalog.js:34-55` and the `CHAT` profile in `src/catalog.js:4-18` stay unchanged.
- Node built-ins only (`node:crypto`, `node:fs`, `node:path`); no npm dependencies, no network calls, no timers or nonces.
- Two tools coexist in `index.js`: `registerTools(editor)` then `registerHtmlTools(editor)`.

## Coherence layer

### 40 host semantic tokens

`src/tokens.js` exports a frozen `TOKENS` object mapping exactly 40 CSS custom-property names to `{ dark, light }`, plus `TOKEN_NAMES = Object.freeze(Object.keys(TOKENS))`. Values are the exact T3 Code `T3_CODE_DARK_THEME_COLORS` / `T3_CODE_LIGHT_THEME_COLORS` / `FIXED_COLORS` mapping from `htmlRenderTheme` (`htmlRender.ts:240-288`), with `--accent` and `--chart-1` equal to `graphicColorOn(colors.accent, colors.canvas)` (both already meet 3:1). Both appearances share `--radius`, `--font-sans`, `--font-mono`.

| Token | dark | light |
| --- | --- | --- |
| --background | #0a0a0a | #fcfcfc |
| --foreground | #f5f5f5 | #27272a |
| --muted | #111111 | #fafafa |
| --muted-foreground | #818181 | #71717b |
| --card | #111111 | #ffffff |
| --card-foreground | #f5f5f5 | #27272a |
| --popover | #111111 | #ffffff |
| --popover-foreground | #f5f5f5 | #27272a |
| --secondary | #111111 | #fafafa |
| --secondary-foreground | #f5f5f5 | #27272a |
| --border | #191919 | #e4e4e7 |
| --input | #1e1e1e | #d4d4d8 |
| --ring | #346bf1 | #1b4ed8 |
| --primary | #346bf1 | #1b4ed8 |
| --primary-foreground | #ffffff | #ffffff |
| --accent | #346bf1 | #1b4ed8 |
| --accent-foreground | #ffffff | #ffffff |
| --accent-surface | #141414 | #f4f4f5 |
| --accent-surface-foreground | #f5f5f5 | #18181b |
| --destructive | #fb414a | #fb2c36 |
| --destructive-foreground | #ff6467 | #c10007 |
| --destructive-surface | #301214 | #fcebec |
| --warning | #fe9a00 | #fe9a00 |
| --warning-foreground | #ffb900 | #bb4d00 |
| --warning-surface | #312108 | #fcf4e8 |
| --success | #10b981 | #10b981 |
| --success-foreground | #34d399 | #047857 |
| --info | #3b82f6 | #3b82f6 |
| --info-foreground | #60a5fa | #1d4ed8 |
| --code-background | #111111 | #ffffff |
| --code-foreground | #f5f5f5 | #27272a |
| --chart-1 | #346bf1 | #1b4ed8 |
| --chart-2 | #2dd4bf | #0d9488 |
| --chart-3 | #fbbf24 | #d97706 |
| --chart-4 | #c084fc | #9333ea |
| --chart-5 | #fb7185 | #e11d48 |
| --chart-6 | #a3e635 | #65a30d |
| --radius | 0.625rem | 0.625rem |
| --font-sans | -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif | same |
| --font-mono | "SF Mono", "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace | same |

`DEFAULT_THEME_CSS` is generated deterministically from `TOKENS` in the upstream `rootRule` shape: `:root{color-scheme:dark;<dark declarations>}@media (prefers-color-scheme:light){:root{color-scheme:light;<light declarations>}}`. No runtime appearance detection, no timestamps, no host JS bridge.

### BASE_CSS

`BASE_CSS` is the verbatim upstream `packages/shared/src/htmlRender/base.css:1-35`: `html{box-sizing:border-box;padding:8px;background:var(--background);color:var(--foreground);font-family:var(--font-sans);font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased;-webkit-text-size-adjust:100%;scrollbar-width:none}`, hidden `html::-webkit-scrollbar`, `body{margin:0}`, `code,kbd,pre,samp{font-family:var(--font-mono)}`, `:where(:focus-visible){outline:2px solid var(--ring)}`, `:focus-visible{outline-width:2px !important;outline-offset:-2px !important}`, and `:where(img:not(a[href] img, button img)){cursor:zoom-in}`. The 8px `html` gutter keeps focus rings and shadows inside the frame; host framing stays in control.

### GUIDANCE

`GUIDANCE` combines three upstream strings verbatim in `src/tokens.js`, consumed by both `ui_preview_html` and the `ui_preview` tool description (description-only; no fence grammar change):

- `THEME_GUIDE` (`htmlRender.ts:290-296`): "Use theme CSS variables on :root, not fixed colors: --background, --foreground, --muted, --card, --popover, --secondary, --border, --ring, --primary, --accent, --destructive, --warning, --success, --info, --code-background (most have a matching -foreground; accent, destructive, and warning also have -surface), --chart-1 to --chart-6, --radius, --font-sans, --font-mono. The base sheet sets background, text, and font."
- `LAYOUT_GUIDE` (`htmlRender.ts:298-304`): "Frame width is reply width (728px desktop, ~360px phones), on the thread background. Leave html, body, and the outer element with no background color, no outer card, border, banner title, or side padding. This wins over any rule that sets a page background. T3 adds an overridable 8px html gutter for selection rings and shadows. Use fluid widths; wrap wide tables in overflow-x:auto divs. A box that needs its own background gets 16px padding and var(--radius) corners. Give charts fixed pixel heights. Let content set height; vh or height:100% on html/body is rejected or loops."
- `PAGE_RULES` (`tools.ts:21`): "Self-contained: inline <style> and <script>. Local images as absolute paths are inlined in full-access threads. Remote URLs load as-is. Relative paths do not load; embed fonts and other local files as data: URIs. Let content set height: vh, vb, vmax and their s/d/l variants are rejected; height:100% on html/body loops." The plugin adapts the self-contained clause to data-URI-only images: remote URLs do not load under `connect-src 'none'` / `img-src data:`.

## Two rendering surfaces

### Tier 1: unchanged upstream-safe ` ```ui ` fence

`ui_preview` continues validating the 18-part CHAT outline and returning `renderFence(source)` = ` ```ui\n...\n```\n\nPlain text (TUI fallback):\n... `. Its description appends `GUIDANCE` so agents using the catalog inherit the same token/layout rules. Output bytes are unchanged for every valid outline.

### Tier 2: sandboxed HTML preview (`ui_preview_html`)

Tool name: `ui_preview_html`. Input schema: `{ type: "object", properties: { html: { type: "string" }, title: { type: "string" } }, required: ["html"], additionalProperties: false }`. Agent input is a self-contained HTML fragment or document; the plugin wraps it in a deterministic preview document and returns `{ content: string }`.

`content` is the plain-text fallback followed by exactly one deterministic sorted-key JSON line:
`{"bytes":N,"diagnostics":[],"file_url":"file:///tmp/opencode/generative-ui/previews/<sha256(html)>.html","kind":"html","path":"/tmp/opencode/generative-ui/previews/<sha256(html)>.html","sha256":"...","version":1}`. On validation failure there is no written file and `diagnostics` holds the sorted error list; the text explains the rejection.

## Document and wrapper contract

Inner `buildPreviewDocument(html, title)`:
1. `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'"><title>escaped title</title><style id="host-tokens">DEFAULT_THEME_CSS</style><style id="host-base">BASE_CSS</style></head><body>agent html</body></html>`.
2. No `sandbox` directive in the meta CSP: CSP3 §6.3.2 and §3.3 ignore it in `<meta>`, and `file://` has no HTTP headers. The meta CSP is the second layer that still blocks network/exfiltration on `file://`.
3. Agent HTML is appended verbatim (after validation) so inline `<style>` and `<script>` run inside the opaque origin.

Outer `buildWrapper(doc)`:
`<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0"><iframe sandbox="allow-scripts allow-forms" srcdoc="ESCAPED_DOC" title="escaped title" style="width:100%;min-height:480px;border:0;display:block"></iframe></body></html>`.
`ESCAPED_DOC` replaces `&`, `"`, `<`, `>` with `&amp;`, `&quot;`, `&lt;`, `&gt;` so an agent's `</iframe>` cannot break out. The iframe `sandbox` attribute with **no** `allow-same-origin`, `allow-top-navigation`, or `allow-popups` is the load-bearing opaque-origin guarantee (HTML browsers.html iframe-embed-object; `about:srcdoc` inherits parent policy container). Both the wrapper and inner document are written byte-for-byte (no timestamps, nonces, or random names) to `/tmp/opencode/generative-ui/previews/<sha256(html)>.html`; `file_url` is the `file://` form. Opening the wrapper in a browser executes the sandboxed iframe; `read_shell` allows only `node --check`, `cat`, `head`, `tail`, so no browser smoke test is available inside the allowlist.

## Validator contract

`checkCoherence(html)` returns `{ ok, errors, warnings }` with strings sorted lexicographically and de-duplicated; `validateHtml(input)` adds structural checks. Both are pure functions of input.

Hard errors (reject, no file written):
- Viewport-height units `[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?[sld]?v(?:h|b|max)` inside `<style>`, `style="..."`, or `<script>`, skipping CSS comments, quoted strings, and base64 data URIs (`htmlRender.ts:118-153,711`).
- Fixed outer chrome on `html`, `body`, `:root`: `background`, `border`, banner/title chrome, side padding overrides of the 8px gutter, `height:100%`, `position:fixed`.
- `<meta name="viewport">`, `<base>`, `<meta http-equiv>` (CSP/refresh redirects), `@import`, external `src`/`href`, `url(...)` with non-`data:` scheme, `data:text/html`, and any `file:`/`http:`/`https:`/`javascript:` resource reference.
- Redefinition of any of the 40 `TOKEN_NAMES` on `:root` by agent CSS (the host owns `:root`).
- Empty input or input exceeding 256 KiB.

Advisory warnings (do not reject): fixed `#hex`/`rgb()`/`hsl()` colors outside `:root` (legitimate chart/brand colors, matching upstream), unused theme variables, inner boxes with padding below 16px. This is a coherence advisor, not a component whitelist or a general HTML sanitizer.

## Determinism, size and fallback

`sha256` is computed over the raw agent `html` string with `node:crypto`. Identical input produces identical `sha256`, identical wrapper bytes, and identical sorted diagnostics JSON. `htmlToText(html)` strips `<script>`, `<style>`, comments and tags, collapses whitespace, and truncates to 4000 characters so the v2.7.0 TUI never displays raw HTML or executable text.

## Security boundary and known limits

- Opaque origin + CSP `default-src 'none'` prevents cookies/localStorage, same-origin reads, network exfiltration, form submission, popups, top navigation, and base-tag hijack.
- `srcdoc` attribute escaping prevents outer-document breakout via `</iframe>`.
- Known limits: inline JS can spin an infinite loop inside the iframe (no headless timeout available); agent CSS inside inner scopes can deliberately override host tokens (advisory only); `file://` origin variance means the attribute `sandbox` is essential and the meta CSP is a second layer, not a substitute; no browser runtime smoke test on installed Chrome/Firefox was performed.

## File map and lane ownership

| Path | Responsibility | Owner lane |
| --- | --- | --- |
| `plugins/generative-ui/src/tokens.js` | `TOKENS`, `TOKEN_NAMES`, `DEFAULT_THEME_CSS`, `BASE_CSS`, `GUIDANCE`, `checkCoherence` | 1 |
| `plugins/generative-ui/test/tokens.test.mjs` | Token table, CSS, guidance, coherence diagnostics tests | 1 |
| `plugins/generative-ui/src/html.js` | `validateHtml`, `buildPreviewDocument`, `buildWrapper`, `htmlToText`, `htmlPreviewTool`, `registerHtmlTools` | 2 |
| `plugins/generative-ui/test/html.test.mjs` | Wrapper/CSP/fallback/descriptor/determinism tests | 2 |
| `plugins/generative-ui/src/fence.js` | `ui_preview` description gains `GUIDANCE`; output unchanged | 3 |
| `plugins/generative-ui/index.js` | Call `registerHtmlTools(editor)` after `registerTools(editor)` | 4 |
| `plugins/generative-ui/test/tools.test.mjs` | Registration and both tools' end-to-end tests | 4 |
| `plugins/generative-ui/README.md` | Document `ui_preview_html`, coherence rules and acceptance | 4 |

## Acceptance

Baseline: `node --test test/*.test.mjs` in `plugins/generative-ui` = 14 pass / 0 fail / 0 skip; `node --check index.js && node --check src/catalog.js && node --check src/fence.js` = 3 / 3 exit 0.

Target per-lane exact commands and counts (all run with workdir `/home/h/.config/opencode/plugins/generative-ui`):
1. `node --test test/tokens.test.mjs` -> 10 pass / 0 fail / 0 skip; `node --check src/tokens.js` -> exit 0.
2. `node --test test/html.test.mjs` -> 12 pass / 0 fail / 0 skip; `node --check src/html.js` -> exit 0.
3. `node --test test/fence.test.mjs` -> 11 pass / 0 fail / 0 skip; `node --check src/fence.js` -> exit 0.
4. `node --test test/tools.test.mjs` -> 7 pass / 0 fail / 0 skip; `node --check index.js` -> exit 0.
Combined: `node --test test/*.test.mjs` -> 40 pass / 0 fail / 0 skip; `node --check index.js && node --check src/catalog.js && node --check src/fence.js && node --check src/tokens.js && node --check src/html.js` -> 5 / 5 exit 0. Determinism is proven by test assertions comparing `Buffer.compare(htmlA, htmlB) === 0` and identical sorted diagnostics JSON.
