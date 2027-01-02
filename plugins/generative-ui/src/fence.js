// Parse and check ```ui outlines against the rune-ui CHAT profile.

import { CHAT, LIMITS, PARTS, SPECS, TONE_WORDS } from "./catalog.js";
import { GUIDANCE } from "./tokens.js";

function editDistance(a, b) {
  const prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    let diag = prev[0];
    prev[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const up = prev[j];
      prev[j] = Math.min(prev[j] + 1, prev[j - 1] + 1, diag + (a[i - 1] === b[j - 1] ? 0 : 1));
      diag = up;
    }
  }
  return prev[b.length];
}

function didYouMean(name) {
  const best = PARTS.map((p) => [p, editDistance(name.toLowerCase(), p)]).sort((a, b) => a[1] - b[1])[0];
  return best && best[1] <= Math.max(2, Math.floor(name.length / 2)) ? `; did you mean \`${best[0]}\`?` : `; parts: ${PARTS.join(", ")}`;
}

function normalize(text) {
  return String(text).replace(/\r\n?/g, "\n").replace(/\n+$/, "");
}

function stripFence(text, errors) {
  const src = normalize(text);
  const open = /^```ui[^\n]*$/m.exec(src);
  if (!open) return src;
  const body = src.slice(open.index + open[0].length + 1);
  if (!/^```[ \t]*$/m.test(body)) {
    errors.push("line 1: the ui fence is never closed");
    return body;
  }
  return normalize(body.replace(/^```[ \t]*$/m, ""));
}

function serializeNodes(nodes, depth = 0) {
  if (typeof nodes === "string") return [nodes];
  if (!Array.isArray(nodes)) throw new Error("nodes must be an array");
  const out = [];
  for (const node of nodes) {
    if (typeof node === "string") {
      out.push("  ".repeat(depth) + node.trim());
      continue;
    }
    if (!node || typeof node !== "object") throw new Error("each node must be a string or object");
    const name = String(node.part ?? node.type ?? node.name ?? "").trim();
    const tone = node.tone ? ` {${String(node.tone).replace(/^\{|\}$/g, "")}}` : "";
    const body = node.text ?? node.label ?? "";
    let line;
    if (name === "kv") {
      line = `${name} ${node.key ?? ""}:${tone}${body ? " " + body : ""}`;
    } else if (name === "say") {
      line = `${name} ${node.who ?? node.speaker ?? node.key ?? ""}${tone}: ${body ?? ""}`;
    } else {
      line = `${name}${tone}${body ? " " + body : ""}`;
    }
    if (node.detail) line += ` · ${node.detail}`;
    out.push("  ".repeat(depth) + line.trimEnd());
    const kids = node.children ?? node.kids ?? node.parts ?? [];
    if (kids.length) out.push(...serializeNodes(kids, depth + 1));
  }
  return out;
}

function fromObject(input) {
  const raw = Array.isArray(input)
    ? input
    : input.outline ?? input.source ?? input.nodes ?? input.parts ?? input.lines;
  if (typeof raw === "string") return normalize(raw);
  if (!Array.isArray(raw)) throw new Error("structured outline needs nodes, parts, lines, or outline");
  return serializeNodes(raw).join("\n");
}

function list(names) {
  return names.map((n) => `\`${n}\``).join(", ");
}

function checkTones(entry, errors) {
  const text = entry.text;
  if (/[{}]/.test(text) && (text.match(/\{/g) || []).length !== (text.match(/\}/g) || []).length) {
    errors.push(`line ${entry.lineNo}: unbalanced \`{tone}\``);
  }
  const tones = [...text.matchAll(/\{([^}]*)\}/g)].map((m) => m[1].trim());
  if (entry.name === "toggle") {
    if (tones.length !== 1 || !["on", "off"].includes(tones[0])) {
      errors.push("line " + entry.lineNo + ": `toggle` needs {on} or {off} before its label");
    }
    return;
  }
  // `say` takes a free-form {how} speaker tag (e.g. {voice}), not a colour tone.
  const check = entry.name === "say" ? tones.slice(1) : tones;
  for (const tone of check) {
    if (!TONE_WORDS.includes(tone)) {
      errors.push(`line ${entry.lineNo}: unknown tone \`{${tone}}\`; tones: ${Object.keys({ done: 1, risk: 1, proposal: 1, working: 1, accent: 1 }).map((t) => "{" + t + "}").join(", ")}`);
    }
  }
}

function checkContent(entry, errors) {
  const rest = entry.text.slice(entry.name.length).trim();
  const words = rest.replace(/\{[^}]*\}/g, "").trim();
  switch (entry.name) {
    case "toggle":
      if (!/^\{(?:on|off)\}\s+\S/.test(rest)) errors.push(`line ${entry.lineNo}: \`toggle\` needs {on} or {off} and a label`);
      break;
    case "say": {
      const match = /^(\S+)(?:\s+\{[^}]*\})?:\s*\S/.exec(rest);
      if (!match) errors.push(`line ${entry.lineNo}: \`say\` needs a speaker and words: \`say Kit: words\``);
      break;
    }
    case "kv":
      if (!/^[^:]+:\s*\S/.test(rest)) errors.push(`line ${entry.lineNo}: \`kv\` is written \`kv Label: value\``);
      break;
    case "item":
    case "title":
    case "text":
    case "from":
    case "tools":
    case "chips":
      if (!words) errors.push(`line ${entry.lineNo}: \`${entry.name}\` needs words after it`);
      break;
    case "button":
      if (!words) errors.push(`line ${entry.lineNo}: \`button\` needs a label`);
      break;
    default:
      break;
  }
}

export function validateOutline(input) {
  const errors = [];
  let source;
  if (typeof input === "string") {
    source = stripFence(input, errors);
  } else if (input && typeof input === "object") {
    try {
      source = fromObject(input);
    } catch (err) {
      return { ok: false, errors: [err.message], source: "" };
    }
  } else {
    return { ok: false, errors: ["outline must be a string or a structured object"], source: "" };
  }

  const lines = source.split("\n");
  const entries = [];
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    if (!raw.trim()) continue;
    const indent = /^ */.exec(raw)[0].length;
    const lineNo = i + 1;
    if (/^[ \t]*\t/.test(raw) || raw.startsWith("\t")) {
      errors.push(`line ${lineNo}: indent with spaces, not tabs`);
    } else if (indent % LIMITS.indent === 1) {
      errors.push(`line ${lineNo}: indent by two spaces a level`);
    }
    entries.push({ lineNo, indent, text: raw.trim(), kids: [], parent: null, spec: null, name: "" });
  }
  if (!entries.length) errors.push("line 1: the ui fence is empty");
  if (entries.length > LIMITS.maxLines) {
    errors.push(`line 1: ${entries.length} lines; the most is ${LIMITS.maxLines}. Split it or show less`);
  }

  const stack = [];
  for (const entry of entries) {
    while (stack.length && stack[stack.length - 1].indent >= entry.indent) stack.pop();
    const parent = stack[stack.length - 1] ?? null;
    entry.parent = parent;
    if (parent) parent.kids.push(entry);
    stack.push(entry);
    const want = parent ? parent.indent + LIMITS.indent : 0;
    if (entry.indent % LIMITS.indent === 0 && entry.indent !== want) {
      errors.push(parent
        ? `line ${entry.lineNo}: indent two spaces under \`${parent.name}\` (line ${parent.lineNo})`
        : `line ${entry.lineNo}: the first line of an outline isn't indented`);
    }
    entry.name = entry.text.split(/\s+/, 1)[0];
    entry.spec = SPECS[entry.name] ?? null;
  }

  for (const entry of entries) {
    const at = `line ${entry.lineNo}:`;
    const words = entry.text.split(/\s+/).length;
    if (words > LIMITS.maxWordsPerLine) {
      errors.push(`${at} ${words} words on one line; the most is ${LIMITS.maxWordsPerLine}`);
    }
    if (!entry.spec) {
      errors.push(`${at} unknown part \`${entry.name}\`${didYouMean(entry.name)}`);
      continue;
    }
    const parent = entry.parent?.spec;
    if (parent && parent.kids !== "any" && !parent.kids.includes(entry.name)) {
      errors.push(`${at} \`${entry.parent.name}\` takes only ${list(parent.kids)} under it`);
    }
    if (Array.isArray(entry.spec.kids) && entry.spec.kids.length === 0 && entry.kids.length) {
      errors.push(`${at} \`${entry.name}\` takes nothing under it; put the indented lines in a \`box\``);
    }
    let depth = 0;
    for (let p = entry; p; p = p.parent) if (p.spec?.container) depth++;
    if (entry.spec.container && depth > LIMITS.maxDepth) {
      errors.push(`${at} frames nested ${depth} deep; the most is ${LIMITS.maxDepth}`);
    }
    checkTones(entry, errors);
    checkContent(entry, errors);
  }

  errors.sort((a, b) => Number(/^line (\d+):/.exec(a)?.[1] ?? 0) - Number(/^line (\d+):/.exec(b)?.[1] ?? 0));
  return { ok: errors.length === 0, errors, source };
}

export function plainText(source) {
  return normalize(source).split("\n").filter((l) => l.trim()).map((l) => {
    const indent = "  ".repeat(Math.floor(/^ */.exec(l)[0].length / LIMITS.indent));
    const trimmed = l.trim();
    let body = trimmed
      .replace(new RegExp(`^(?:${PARTS.join("|")})\\b\\s*`), "")
      .replace(/\{[^}]*\}/g, "")
      .replace(/\s{2,}/g, " ")
      .trim();
    if (!body) body = trimmed === "arrow" ? "→" : trimmed === "rule" ? "---" : "";
    return indent + body;
  }).filter(Boolean).join("\n");
}

export function renderFence(source) {
  const body = normalize(source);
  return "```ui\n" + body + "\n```\n\nPlain text (TUI fallback):\n" + plainText(body);
}

export function uiPreviewTool() {
  return {
    name: "ui_preview",
    description:
      "Validate a generative-ui outline and return a ```ui fence for native rendering plus a plain-text fallback for TUI.\n\n" +
      GUIDANCE,
    input: {
      type: "object",
      properties: {
        outline: {
          description: "Outline text (raw or inside a ```ui fence) or a structured {nodes: [...]} object.",
          anyOf: [{ type: "string" }, { type: "object" }],
        },
      },
      required: ["outline"],
      additionalProperties: false,
    },
    async execute(args) {
      const result = validateOutline(args && args.outline);
      if (!result.ok) return { content: "Invalid ui outline:\n" + result.errors.join("\n") };
      return { content: renderFence(result.source) };
    },
  };
}

export function registerTools(editor) {
  editor.add(uiPreviewTool());
}

export { CHAT };
