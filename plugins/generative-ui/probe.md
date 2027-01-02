# OpenCode v2.7.0 render probe (read-only runtime probe)

Target binary: `/home/h/.opencode/bin/opencode` (`opencode v2.7.0`, 274725040 bytes).
Live config: `/home/h/.config/opencode/cli.json` = `{"animations":true,"session":{"sidebar":"auto","scrollbar":false,"submit_scroll":"bottom","thinking":"hide","markdown":"rendered","grouping":"auto","verbosity":"low","image_preview":true},"tabs":{"mode":"auto"},"terminal":{"title":true},"debug":{"devtools":false},"prompt":{"image_preview":false}}`.
All live probes ran in an isolated copy of `cli.json` under `OPENCODE_CONFIG_DIR=/tmp/opencode/probe/cfg`, an isolated server on 127.0.0.1:18999, and isolated Kitty windows (`kitty --config=NONE -o allow_remote_control=yes --listen-on=unix:/tmp/opencode/probe/k.sock`). Live PIDs 5278 / 104606 / 85393 were not touched.

## Verdicts

| # | Question | Verdict |
|---|---|---|
| 1 | Does v2.7.0 render a ```ui fence? | **UNSUPPORTED** |
| 2 | What does OpenTUI render for `$$\int_0^1 x^2 dx$$` and fenced ```latex under live `cli.json`? | **SUPPORTED** (math rendered; Kitty graphics measured). The media-viewer `Protocol: kitty · ...` *details line* was **UNRESOLVED** visually (details overlay did not toggle), but its exact format was recovered from the binary. |
| 3 | Is `rich_media` required for transcript images; is `OPENTUI_IMAGE_PROTOCOL=kitty` Kitty-only? | **UNSUPPORTED** (`rich_media` not required) + **CONFIRMED** Kitty-only constraint |

## Q1 — ```ui fence: UNSUPPORTED

Exact command:
```
B=/home/h/.opencode/bin/opencode; for s in AddCodeBlock genUi 'ui.markdown' '```ui' 'ui fence' rune-ui opencode.latex 'opencode.merman' latex rich_media OPENTUI_IMAGE_PROTOCOL; do printf '%-26s %s\n' "$s" "$(strings -a "$B" | grep -F -c -- "$s")"; done
```
Output:
```
AddCodeBlock               0
genUi                      0
ui.markdown                0
```ui                      0
ui fence                   0
rune-ui                    1
opencode.latex             2
opencode.merman            1
latex                      19
rich_media                 5
OPENTUI_IMAGE_PROTOCOL     4
```
`rune-ui` count 1 is only the embedded asset manifest (`"plugins/rune-ui.psbcpack":[17107449,391]` alongside `"genui.6b93b676902b.wasm":[12688808,28085]`, `"math/katex-fonts.pack.deflate":[15832256,267717]`, `"math/ratex-math.wasm.deflate":[16099973,293979]`); there is no code-block renderer registered for `ui`. Binary registration (offset 192117368):
```
var As=hd({id:"opencode.latex",setup(e){let t=Is(e.renderer,()=>({text:e.theme.text.base,subdued:e.theme.text.muted}));e.markdown.registerCodeBlockRenderer("latex",t),e.markdown.registerCodeBlockRenderer("math",t),e.markdown.registerInlineMathRenderer(ps)}});
```
and `var Kl=hd({id:"opencode.merman",setup(e){e.markdown.registerCodeBlockRenderer("mermaid",Ul(...))}})` in `var cB=[...Kl,As,...]`. `registerCodeBlockRenderer` (offset 188579002) only registers named languages; no `ui` handler exists.

Live isolated probe: imported a session with a user message containing a ```ui fence (`{"type":"card","children":[{"type":"text","content":"hello from ui fence"}]}`) plus math blocks, started TUI with `--standalone --session ses_probe_render_01` under isolated `OPENCODE_CONFIG_DIR`; screenshot `/tmp/opencode/probe/screen.png` showed the literal ` ```ui ` fence and raw JSON text `{"type":"card","children":[{"type":"text","content":"hello from ui fence"}]}` — no card/genUI rendering. Note: user message text parts are rendered as plain text (`Tz`, `s("text")`), so a second session (`ses_probe_render_02`) put the same markdown into an **assistant** text part to test the markdown renderer; screenshot `/tmp/opencode/probe/screen2.png` again showed the ```ui body as literal JSON text, with no card or widget.

## Q2 — Math / image rendering under live `cli.json`: SUPPORTED (Protocol line UNRESOLVED visually)

Read-only env/config audit commands:
```
/home/h/.opencode/bin/opencode debug config
/home/h/.opencode/bin/opencode debug paths
for p in 5278 104606 85393; do echo "--- $p ---"; tr '\0' '\n' < /proc/$p/environ | grep -E '^(TERM|COLORTERM|DISPLAY|XDG_SESSION_TYPE|OPENTUI_|KITTY_)'; done
```
Results: `debug config` -> config directories `/home/h/.config/opencode`, `/home/h/.opencode`; `experimental: {"subagent_depth":2}`; `debug paths` -> config `/home/h/.config/opencode`, data `/home/h/.local/share/opencode`, cache `/home/h/.cache/opencode`, state `/home/h/.local/state/opencode`, tmp `/tmp/opencode`, db `/home/h/.local/share/opencode/opencode.db`. All three live PIDs: `TERM=xterm-kitty`, `COLORTERM=truecolor`, `DISPLAY=:0`, `XDG_SESSION_TYPE=x11`; **no** `OPENTUI_*` or `KITTY_*` env vars set. My shell had `TERM=dumb` and no `COLORTERM`, hence the isolated Kitty window.

Isolated live render (assistant message part, `markdown:"rendered"`, `session.image_preview:true`):
```
kitty @ --to unix:/tmp/opencode/probe/k.sock screenshot -m id:2 /tmp/opencode/probe/screen2.png
```
Observed in `/tmp/opencode/probe/screen2.png`:
- `$$\int_0^1 x^2 dx$$` -> inline Unicode math `∫₀¹ x²dx`.
- fenced ```latex `\int_0^1 x^2 dx = \frac{1}{3}` -> display math with stacked fraction `∫₀¹ x²dx = 1/3`.
- fenced ```ui -> literal JSON text (see Q1).
Renderer path: `opencode.latex` registers `latex`/`math` code-block renderers and an inline-math renderer; assistant text uses `s("markdown")` with `conceal = markdownMode()==="rendered"` (default `"rendered"` at binary offset 189118218/188988478).

Kitty graphics in isolated Kitty (`/tmp/opencode/probe/typescript3`, `typescript4`, 2027-01-01):
- Capability query emitted: `\x1b_Gi=31337,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\` and OSC `\x1b]1337;Capabilities`.
- Exact Kitty reply measured directly in an isolated Kitty window (`/tmp/opencode/probe/query-kitty.sh`, `/tmp/opencode/probe/kittyreply2.txt`): `\x1b_Gi=31337;OK\x1b\\`.
- Inline image transfer succeeded: `\x1b_Ga=t,f=24,s=108,v=120,i=...,m=1,q=2;...` + `\x1b_Gm=1,q=2;...` chunks (16 `_G` in `typescript3`, 104 in `typescript4`); `/tmp/opencode/probe/screen3.png` shows the inline image thumbnail. Clicking it (`kitty @ ... send-text --match id:3 $'\e[<0;10;7M\e[<0;10;7m'`) opened the fullscreen media viewer (`Image 1 of 1`, `/tmp/opencode/probe/screen3i.png`).
- Media-viewer `Protocol:` line: **UNRESOLVED visually** — pressing `i` (Media details) / `?` (Keys) in the viewer did not show the Details panel in screenshots `screen3j.png`–`screen3n.png`, `screen4.png`–`screen4c.png`. Its exact source at binary offset 188762443 is:
  `["Protocol",o.protocol()==="kitty"?\`kitty \xB7 ${ut()==="ready"?"file":ut()==="probing"?"probing":"raw"}\`:o.protocol()]`
  where `ut()` reads `c.kittyImageTransportStatus.fileState` (states `disabled`, `probing`, `ready`, `unsupported`, `timeout`, `io-error`, `cancelled`), polled via `nativeSession.pollKittyImageTransport()`. Our traces contain `\x1b_Ga=t` raw chunks and no `\x1b]1337;File=` transport, so `raw` (not `file`) applies to these runs; the literal rendered line was not observed.

## Q3 — `rich_media` not required; forced Kitty protocol is Kitty-only

Exact source (binary offset 188476888):
```
function MDH(n,o,a){return CDH(n,o,a).enabled}
function CDH(n,o,a){return xJ({entries:[{type:"document",info:{experimental:o}}],channel:a,overrides:process.env.OPENCODE_FLAGS})[n]}
function E0(){let n=Jr(),o=qm();return()=>MDH("rich_media",n.data.experimental,o.channel)}
function im(){let n=Jr(),o=E0();return()=>o()?n.data.session?.image_preview!==!1:n.data.session?.image_preview===!0}
...
omitToolFileData:()=>!a()
BH(W$(a,(b)=>{if(b)u.session.message.restoreFiles()},{defer:!0}))
```
`session.image_preview:true` makes `im()` true regardless of `rich_media`; `rich_media` only widens the default (`image_preview` defaults true when `rich_media` on, per settings metadata at 189118789). Installed build channel is `"latest"` (`var Fi="2.7.0",Hc="latest",OB="cli"` at 176004217), so `rich_media` defaults OFF here (`xJ` default `!QdH.has(o) && (channel==="local"||channel==="dev")`) while `image_preview:true` in live `cli.json` still enables transcript images. Measured: isolated session with only copied `cli.json` (no `rich_media` flag) displayed and transferred inline transcript images via Kitty graphics. Therefore `rich_media` is **not required** for transcript images.

Protocol override source (176267606): `sL({name:"OPENTUI_IMAGE_PROTOCOL",description:"Override image rendering protocol: auto, kitty, sixel, or blocks",type:"string",default:"auto"})`, also included in terminal-capability fingerprint `E5` (176948205); Kitty image file-transport status is tracked via `c.kittyImageTransportStatus.fileState`.

Measured non-Kitty comparison (same isolated server, `/tmp/opencode/probe/typescript-nonkitty`, `typescript-auto-nonkitty`):
```
XDG_DATA_HOME=/tmp/opencode/probe/data XDG_CACHE_HOME=/tmp/opencode/probe/cache XDG_STATE_HOME=/tmp/opencode/probe/state OPENCODE_CONFIG_DIR=/tmp/opencode/probe/cfg TERM=xterm-256color timeout 6 /usr/bin/script -q -f -c 'OPENTUI_IMAGE_PROTOCOL=kitty /home/h/.opencode/bin/opencode --standalone --session ses_probe_media_03' /tmp/opencode/probe/typescript-nonkitty
XDG_DATA_HOME=/tmp/opencode/probe/data XDG_CACHE_HOME=/tmp/opencode/probe/cache XDG_STATE_HOME=/tmp/opencode/probe/state OPENCODE_CONFIG_DIR=/tmp/opencode/probe/cfg TERM=xterm-256color timeout 6 /usr/bin/script -q -f -c '/home/h/.opencode/bin/opencode --standalone --session ses_probe_media_03' /tmp/opencode/probe/typescript-auto-nonkitty
```
Counted `_G` / `_Ga=t` / `]1337` escapes:
```
forced kitty in TERM=xterm-256color: 53093 bytes, _G=14, _Ga=t=1, OSC1337=1 (raw \x1b_Ga=t,f=100,... image APC chunks emitted)
auto     in TERM=xterm-256color: 16337 bytes, _G=1,  _Ga=t=0, OSC1337=1 (only capability query; no image upload)
auto     in Kitty (typescript4):  420462 bytes, _G=104, _Ga=t=2, OSC1337=1
```
Forcing `OPENTUI_IMAGE_PROTOCOL=kitty` emits Kitty APC image payloads even in `TERM=xterm-256color`, which non-Kitty terminals cannot display; leave it unset/`auto` outside Kitty. **Safe only inside Kitty (or a Kitty-graphics-capable terminal) is CONFIRMED.**
