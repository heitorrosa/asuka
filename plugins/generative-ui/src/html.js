// Sandboxed HTML preview wrapper, CSP, descriptor and plain-text fallback.
import { createHash } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";

import { BASE_CSS, DEFAULT_THEME_CSS, GUIDANCE, checkCoherence } from "./tokens.js";

const CSP =
  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
  "img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'; object-src 'none'";
const PREVIEW_DIR = "/tmp/opencode/generative-ui/previews";
const MAX_BYTES = 256 * 1024;
const MAX_TEXT = 4000;

const REF_ATTR = /\b(src|href|action|formaction|xlink:href)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi;
const URL_REF = /\burl\(\s*(['"]?)([^)'"]*)\1\s*\)/gi;
const DATA_HTML = /data:text\/html\b/i;
const IMPORT = /@import\b/i;

const escapeAttr = (value) =>
  String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");

const sortedJson = (obj) =>
  JSON.stringify(Object.fromEntries(Object.entries(obj).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))));

export function validateHtml(input) {
  const source = typeof input === "string" ? input : "";
  const errors = [];
  if (typeof input !== "string") errors.push("html must be a string");
  else if (source.trim() === "") errors.push("html must be a non-empty string");
  if (Buffer.byteLength(source, "utf8") > MAX_BYTES) errors.push("html exceeds 256 KiB");

  errors.push(...checkCoherence(source).errors);
  if (IMPORT.test(source)) errors.push("rejects @import");
  if (DATA_HTML.test(source)) errors.push("rejects data:text/html");

  const isAllowedRef = (value) => {
    const v = value.trim();
    return /^data:/i.test(v) ? !DATA_HTML.test(v) : v.startsWith("#");
  };
  for (const m of source.matchAll(REF_ATTR)) {
    const value = m[2] ?? m[3] ?? m[4] ?? "";
    if (!isAllowedRef(value)) errors.push(`rejects external ${m[1].toLowerCase()} reference`);
  }
  for (const m of source.matchAll(URL_REF)) {
    if (!isAllowedRef(m[2])) errors.push("rejects non-data url() reference");
  }

  return { ok: errors.length === 0, errors: [...new Set(errors)].sort(), source };
}

export function buildPreviewDocument(html, title = "") {
  return (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">' +
    `<meta http-equiv="Content-Security-Policy" content="${CSP}">` +
    `<title>${escapeAttr(title)}</title>` +
    `<style id="host-tokens">${DEFAULT_THEME_CSS}</style>` +
    `<style id="host-base">${BASE_CSS}</style>` +
    `</head><body>${html}</body></html>`
  );
}

export function buildWrapper(doc, title = "") {
  return (
    '<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0">' +
    `<iframe sandbox="allow-scripts allow-forms" srcdoc="${escapeAttr(doc)}" ` +
    `title="${escapeAttr(title)}" style="width:100%;min-height:480px;border:0;display:block">` +
    "</iframe></body></html>"
  );
}

export function htmlToText(html) {
  return String(html ?? "")
    .replace(/<script\b[^>]*>[\s\S]*?<\/script\s*>/gi, " ")
    .replace(/<style\b[^>]*>[\s\S]*?<\/style\s*>/gi, " ")
    .replace(/<!--[\s\S]*?-->/g, " ")
    .replace(/<[^>]*>/g, " ")
    .replace(/[<>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_TEXT);
}

export function htmlPreviewTool() {
  return {
    name: "ui_preview_html",
    description:
      "Validate self-contained agent HTML/CSS/JS and write a sandboxed opaque-origin iframe preview " +
      "file with a plain-text fallback for TUI. " +
      GUIDANCE,
    input: Object.freeze({
      type: "object",
      properties: Object.freeze({
        html: Object.freeze({ type: "string" }),
        title: Object.freeze({ type: "string" }),
      }),
      required: Object.freeze(["html"]),
      additionalProperties: false,
    }),
    async execute(args) {
      const validation = validateHtml(args && args.html);
      const title = typeof args?.title === "string" ? args.title : "";
      const sha256 = createHash("sha256").update(validation.source, "utf8").digest("hex");
      const path = `${PREVIEW_DIR}/${sha256}.html`;
      const base = {
        diagnostics: validation.errors,
        file_url: `file://${path}`,
        kind: "html",
        path,
        sha256,
        version: 1,
      };
      if (!validation.ok) {
        const content = "Invalid ui_preview_html:\n" + validation.errors.join("\n") + "\n" + sortedJson({ ...base, bytes: 0 });
        return { content };
      }
      const wrapper = buildWrapper(buildPreviewDocument(validation.source, title), title);
      mkdirSync(PREVIEW_DIR, { recursive: true });
      writeFileSync(path, wrapper, "utf8");
      const fallback = htmlToText(validation.source);
      const content = (fallback ? fallback + "\n" : "") + sortedJson({ ...base, bytes: Buffer.byteLength(wrapper, "utf8") });
      return { content };
    },
  };
}

export function registerHtmlTools(editor) {
  editor.add(htmlPreviewTool());
}
