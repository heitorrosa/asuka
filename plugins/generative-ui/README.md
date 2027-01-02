# generative-ui (core)

Validation core and `ui_preview` tool for OpenCode's ```ui generative fences.
Autoloaded from `plugins/generative-ui/index.js`; no `opencode.json` entry needed.
Uses Node built-ins only.

## Tool: `ui_preview`

| Field | Value |
| --- | --- |
| `name` | `ui_preview` |
| `input.outline` | `string` (raw outline or a ```ui fenced block) **or** structured object (`{nodes: [...]}` / `{parts: [...]}` / `{outline: ...}`) |
| `required` | `["outline"]`, `additionalProperties: false` |
| `execute` returns | `{ content: string }` — the ```ui fence plus a plain-text fallback, or `Invalid ui outline:` with line-numbered errors |

Structured nodes use `{ part, tone?, text?|label?, key?|who?, detail?, children?|kids? }`;
container nodes nest via `children`.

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

## Modules

- `src/catalog.js` — `CHAT`, `LIMITS`, `TONES`, `TONE_WORDS`, `SPECS`, `PARTS`.
- `src/fence.js` — `validateOutline(input)` → `{ok, errors, source}`,
  `renderFence(source)` → fenced block + plain-text fallback, `plainText(source)`,
  `uiPreviewTool()`, `registerTools(editor)`.
- `index.js` — the only module importing `@opencode/plugin`; calls
  `ctx.tool.transform` → `registerTools(editor)`.

## TUI degradation

Terminal UIs cannot draw native rune frames. `renderFence` always appends a
`Plain text (TUI fallback):` section built by `plainText`: it strips part
keywords and `{tone}` tags, maps `arrow` to `→` and `rule` to `---`, and keeps
the 2-space nesting so the outline stays readable as plain text.

## Tests

```
cd /home/h/.config/opencode/plugins/generative-ui
node --test test/*.test.mjs
node --check index.js && node --check src/catalog.js && node --check src/fence.js
```

14 tests cover the catalog, valid outlines and all five tones, structured
objects, every CHAT limit (lines, frame depth, words per line, indent, tabs),
unknown parts with did-you-mean, unknown tones, kids/required-word rules,
fence rendering, and the exact `ui_preview` registration shape via a fake
`editor.add` registry.
