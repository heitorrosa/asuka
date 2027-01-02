// Upstream rune-ui fence grammar: skills/rune-ui/SKILL.md and
// crates/rune-parts/src/{catalog,check}.rs (CHAT budget profile).

export const CHAT = Object.freeze({
  name: "CHAT",
  words: null,
  leaf_words: 32,
  depth: 4,
  nodes: 120,
  indent: 2,
});

export const LIMITS = Object.freeze({
  maxLines: CHAT.nodes,
  maxDepth: CHAT.depth,
  maxWordsPerLine: CHAT.leaf_words,
  indent: CHAT.indent,
});

// The five tone families from catalog.rs; each maps to its accepted {word} spellings.
export const TONES = Object.freeze({
  done: Object.freeze(["done", "ship", "shipped", "merged", "after", "works", "pass", "passed", "fixed", "live", "landed", "built", "ok", "yes", "on"]),
  risk: Object.freeze(["risk", "blocked", "broken", "bug", "bugs", "fail", "failed", "error", "warning", "danger", "revert", "no"]),
  proposal: Object.freeze(["proposal", "proposed", "hold", "draft", "plan", "next", "pending", "waiting", "todo", "review", "decide"]),
  working: Object.freeze(["working", "running", "in progress", "building"]),
  accent: Object.freeze(["accent", "primary", "pick", "recommended"]),
});

export const TONE_WORDS = Object.freeze(Object.values(TONES).flat());

const ANY = "any";
const NONE = Object.freeze([]);

export const SPECS = Object.freeze({
  row: Object.freeze({ syntax: "row", kids: ANY, container: true, about: "kids side by side; stacks on a narrow screen" }),
  col: Object.freeze({ syntax: "col", kids: ANY, container: true, about: "kids stacked, as one column of a row" }),
  box: Object.freeze({ syntax: "box [Title]", kids: ANY, container: true, about: "a quiet filled frame, its title a faint label" }),
  screen: Object.freeze({ syntax: "screen [Title]", kids: ANY, container: true, about: "a desktop window around its kids" }),
  phone: Object.freeze({ syntax: "phone [Title]", kids: ANY, container: true, about: "an iPhone-shaped frame around its kids" }),
  arrow: Object.freeze({ syntax: "arrow", kids: NONE, container: false, about: "points from the kid before to the next" }),
  title: Object.freeze({ syntax: "title Words", kids: NONE, container: false, about: "a short heading inside a frame" }),
  text: Object.freeze({ syntax: "text Words", kids: NONE, container: false, about: "a sentence; Markdown, PRs and cards draw as chips" }),
  item: Object.freeze({ syntax: "item [{tone}] Label [· detail]", kids: NONE, container: false, about: "a row with a status mark and a quiet detail" }),
  kv: Object.freeze({ syntax: "kv Label: [{tone}] value [· detail]", kids: NONE, container: false, about: "a label and its value, ruled like facts" }),
  say: Object.freeze({ syntax: "say Who [{how}]: words", kids: Object.freeze(["tools"]), container: false, about: "a chat line: you on the right, others left" }),
  tools: Object.freeze({ syntax: "tools a, b", kids: NONE, container: false, about: "the tools the chat line above used" }),
  from: Object.freeze({ syntax: "from Name", kids: NONE, container: false, about: "who a phone thread is from, as its header" }),
  toggle: Object.freeze({ syntax: "toggle {on|off} Label", kids: NONE, container: false, about: "a switch, right-aligned beside its label" }),
  button: Object.freeze({ syntax: "button [{primary}] Label", kids: NONE, container: false, about: "a pill button" }),
  field: Object.freeze({ syntax: "field [Placeholder]", kids: NONE, container: false, about: "a text field with its placeholder" }),
  chips: Object.freeze({ syntax: "chips a, b, c", kids: NONE, container: false, about: "small labels in a row" }),
  rule: Object.freeze({ syntax: "rule", kids: NONE, container: false, about: "a hairline between kids" }),
});

export const PARTS = Object.freeze(Object.keys(SPECS));
