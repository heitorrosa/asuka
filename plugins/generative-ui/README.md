# generative-ui (core)

Validation core and generative UI tools for OpenCode: `ui_preview` (```ui fences)
and `ui_preview_html` (sandboxed HTML previews). Autoloaded from
`plugins/generative-ui/index.js`; no `opencode.json` entry needed. Uses Node
built-ins only.

Registration order in `ctx.tool.transform` is `["ui_preview", "ui_preview_html"]`.
`ui_preview` and its 18-part upstream-safe catalog stay unchanged and backward
compatible; HTML support is additive.

## Tool: `ui_preview`

| Field | Value |
| --- | --- |
| `name` | `ui_preview` |
| `input.outline` | `string` (raw outline or a ```ui fenced block) **or** structured object (`{nodes: [...]}` / `{parts: [...]}` / `{outline: ...}`) |
| `required` | `["outline"]`, `additionalProperties: false` |
| `execute` returns | `{ content: string }` — the ```ui fence plus a plain-text fallback, or `Invalid ui outline:` with line-numbered errors |

Structured nodes use `{ part, tone?, text?|label?, key?|who?, detail?, children?|kids? }`;
container nodes nest via `children`. Its description also carries the shared host
token/layout `GUIDANCE` so agents stay coherent when authoring outlines too.

Example call:

```
ui_preview({ outline: "box Status\n  item {done} Parser · landed" })
```

Returns:

````
```ui
box Status
  item {done} Parser · landed
```

Plain text (TUI fallback):
Status
  Parser · landed
````

## Grammar (CHAT profile)

Source: `skills/rune-ui/SKILL.md` and `crates/rune-parts/src/{catalog,check}.rs`
(`CHAT = { leaf_words: 32, depth: 4, nodes: 120 }`).

- Every non-blank line starts with a part name; children indent 2 spaces (spaces only, no tabs).
- Limits: 120 non-blank lines, 4 nested frames, 32 words per line.
- Tones come only from `{word}` tags in five families: `{done}`, `{risk}`,
  `{proposal}`, `{working}`, `{accent}` (upstream aliases such as `{ship}`, `{fail}`,
  `{primary}` map into these families). `toggle` requires `{on}` or `{off}`;
  `say` allows one free-form `{how}` speaker tag.
- Parts (18, as enumerated in the upstream catalog): `row`, `col`, `box`, `screen`,
  `phone`, `arrow`, `title`, `text`, `item`, `kv`, `say`, `tools`, `from`, `toggle`,
  `button`, `field`, `chips`, `rule`. `row`/`col`/`box`/`screen`/`phone` take any
  children; `say` takes only `tools`; all other parts are leaves.
- Required content is checked for `item`, `title`, `text`, `from`, `tools`, `chips`,
  `kv`, `say`, `toggle`, `button`.

## Tool: `ui_preview_html`

| Field | Value |
| --- | --- |
| `name` | `ui_preview_html` |
| `input.html` | `string`, self-contained HTML/CSS/JS fragment or document (required) |
| `input.title` | optional `string` for the iframe title |
| `required` | `["html"]`, `additionalProperties: false` |
| `execute` returns | `{ content: string }` — plain-text fallback + one sorted-key JSON descriptor, or `Invalid ui_preview_html:` with sorted diagnostics |

The descriptor is `{"bytes":N,"diagnostics":[],"file_url":"file:///tmp/opencode/generative-ui/previews/<sha256(html)>.html","kind":"html","path":"/tmp/opencode/generative-ui/previews/<sha256(html)>.html","sha256":"...","version":1}`.
`file_url` is the browser-openable `file://` form of `path`; both are derived
solely from `sha256(html)` so output is deterministic (no timestamps or nonces).
On validation failure no file is written and `bytes` is `0`.

### Sandbox and CSP

The written file is an outer wrapper with an `<iframe sandbox="allow-scripts allow-forms">`
whose `srcdoc` holds the preview document. There is deliberately **no**
`allow-same-origin` (nor `allow-top-navigation` / `allow-popups`): the iframe gets
an opaque origin. `&`, `"`, `<`, `>` in the document are escaped so agent markup
cannot break out of `srcdoc`.

The inner document carries `<meta http-equiv="Content-Security-Policy"
content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline';
img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none';
object-src 'none'">`. `<meta>` CSP ignores the `sandbox` directive, so the iframe
attribute is the load-bearing isolation and the meta CSP is the second layer that
blocks network exfiltration on `file://`. Rejected before writing: `<base>`,
`<meta http-equiv>`, `@import`, `data:text/html`, external `src`/`href`/`action`/
`formaction`/`xlink:href` and non-`data:` `url()` references, plus inputs over
256 KiB or empty.

### Token coherence

Host semantic tokens (`--background`, `--foreground`, `--card`, `--primary`,
`--chart-1` to `--chart-6`, `--radius`, `--font-sans`, `--font-mono`, etc.) and the
base CSS are injected into every preview document; they are the sole coherence
layer, not a component whitelist. `GUIDANCE` is shared with `ui_preview`'s
description. Validation rejects agent `:root` token redefinitions, viewport-height
units (`vh`, `vb`, `vmax` and `s/d/l` variants in CSS and inline JS), `<meta
name=viewport>`, and fixed outer chrome (background, border, box-shadow, padding,
`height:100%`, `position:fixed|sticky` on `html`/`body`/`:root`). Fixed colors and
inner padding under 16px are advisory warnings only. Frame width stays host reply
width so the host controls framing.

### Plain-text fallback

Because OpenCode v2.7.0 TUI renders no `ui` fence and cannot display HTML,
`execute` always prefixes the descriptor with `htmlToText`: stripped of
`<script>`, `<style>`, comments and tags, whitespace-collapsed and capped at
4000 characters.

## Modules

- `src/catalog.js` — `CHAT`, `LIMITS`, `TONES`, `TONE_WORDS`, `SPECS`, `PARTS`.
- `src/fence.js` — `validateOutline(input)` → `{ok, errors, source}`,
  `renderFence(source)` → fenced block + plain-text fallback, `plainText(source)`,
  `uiPreviewTool()`, `registerTools(editor)`.
- `src/tokens.js` — `TOKENS`, `TOKEN_NAMES`, `DEFAULT_THEME_CSS`, `BASE_CSS`,
  `GUIDANCE`, `checkCoherence(html)` → `{ok, errors, warnings}`.
- `src/html.js` — `validateHtml(input)`, `buildPreviewDocument(html, title)`,
  `buildWrapper(doc, title)`, `htmlToText(html)`, `htmlPreviewTool()`,
  `registerHtmlTools(editor)`.
- `index.js` — the only module importing `@opencode/plugin`; calls
  `ctx.tool.transform` → `registerTools(editor)` then `registerHtmlTools(editor)`.

## TUI degradation

Terminal UIs cannot draw native rune frames or HTML. `renderFence` always appends a
`Plain text (TUI fallback):` section built by `plainText`: it strips part
keywords and `{tone}` tags, maps `arrow` to `→` and `rule` to `---`, and keeps
the 2-space nesting so the outline stays readable as plain text.
`ui_preview_html` returns its own `htmlToText` fallback ahead of the descriptor.

## Final Combined Acceptance

Workdir: `/home/h/.config/opencode/plugins/generative-ui`

```
node --test test/*.test.mjs
node --check index.js && node --check src/catalog.js && node --check src/fence.js && node --check src/tokens.js && node --check src/html.js
```

Expected: **40 pass / 0 fail / 0 skip** (tokens 10 + html 12 + fence 11 + tools 7),
and **5 checks, 5 exit 0**. Determinism is asserted inside `test/html.test.mjs`
(`Buffer.compare(htmlA, htmlB) === 0` and identical sorted diagnostics JSON).
From `/home/h/.config/opencode`, `git status --short` shows only the files in the
Exact File Map (plus unrelated pre-existing modifications outside
`plugins/generative-ui`), and `git diff --check` exits 0 for the lane's changes.
