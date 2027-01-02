// Shared T3 Code host semantic tokens, base CSS, prompt guidance and coherence checks.

const FONT_SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif';
const FONT_MONO = '"SF Mono", "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace';

export const TOKENS = Object.freeze({
  "--background": { dark: "#0a0a0a", light: "#fcfcfc" },
  "--foreground": { dark: "#f5f5f5", light: "#27272a" },
  "--muted": { dark: "#111111", light: "#fafafa" },
  "--muted-foreground": { dark: "#818181", light: "#71717b" },
  "--card": { dark: "#111111", light: "#ffffff" },
  "--card-foreground": { dark: "#f5f5f5", light: "#27272a" },
  "--popover": { dark: "#111111", light: "#ffffff" },
  "--popover-foreground": { dark: "#f5f5f5", light: "#27272a" },
  "--secondary": { dark: "#111111", light: "#fafafa" },
  "--secondary-foreground": { dark: "#f5f5f5", light: "#27272a" },
  "--border": { dark: "#191919", light: "#e4e4e7" },
  "--input": { dark: "#1e1e1e", light: "#d4d4d8" },
  "--ring": { dark: "#346bf1", light: "#1b4ed8" },
  "--primary": { dark: "#346bf1", light: "#1b4ed8" },
  "--primary-foreground": { dark: "#ffffff", light: "#ffffff" },
  "--accent": { dark: "#346bf1", light: "#1b4ed8" },
  "--accent-foreground": { dark: "#ffffff", light: "#ffffff" },
  "--accent-surface": { dark: "#141414", light: "#f4f4f5" },
  "--accent-surface-foreground": { dark: "#f5f5f5", light: "#18181b" },
  "--destructive": { dark: "#fb414a", light: "#fb2c36" },
  "--destructive-foreground": { dark: "#ff6467", light: "#c10007" },
  "--destructive-surface": { dark: "#301214", light: "#fcebec" },
  "--warning": { dark: "#fe9a00", light: "#fe9a00" },
  "--warning-foreground": { dark: "#ffb900", light: "#bb4d00" },
  "--warning-surface": { dark: "#312108", light: "#fcf4e8" },
  "--success": { dark: "#10b981", light: "#10b981" },
  "--success-foreground": { dark: "#34d399", light: "#047857" },
  "--info": { dark: "#3b82f6", light: "#3b82f6" },
  "--info-foreground": { dark: "#60a5fa", light: "#1d4ed8" },
  "--code-background": { dark: "#111111", light: "#ffffff" },
  "--code-foreground": { dark: "#f5f5f5", light: "#27272a" },
  "--chart-1": { dark: "#346bf1", light: "#1b4ed8" },
  "--chart-2": { dark: "#2dd4bf", light: "#0d9488" },
  "--chart-3": { dark: "#fbbf24", light: "#d97706" },
  "--chart-4": { dark: "#c084fc", light: "#9333ea" },
  "--chart-5": { dark: "#fb7185", light: "#e11d48" },
  "--chart-6": { dark: "#a3e635", light: "#65a30d" },
  "--radius": { dark: "0.625rem", light: "0.625rem" },
  "--font-sans": { dark: FONT_SANS, light: FONT_SANS },
  "--font-mono": { dark: FONT_MONO, light: FONT_MONO },
});

export const TOKEN_NAMES = Object.freeze(Object.keys(TOKENS));

const rootRule = (scheme) =>
  `:root{color-scheme:${scheme};` +
  TOKEN_NAMES.map((name) => `${name}:${TOKENS[name][scheme]}`).join(";") +
  "}";

export const DEFAULT_THEME_CSS =
  rootRule("dark") + "@media (prefers-color-scheme:light){" + rootRule("light") + "}";

export const BASE_CSS =
  "html{box-sizing:border-box;padding:8px;background:var(--background);color:var(--foreground);" +
  "font-family:var(--font-sans);font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased;" +
  "-webkit-text-size-adjust:100%;scrollbar-width:none}" +
  "html::-webkit-scrollbar{display:none}" +
  "body{margin:0}" +
  "code,kbd,pre,samp{font-family:var(--font-mono)}" +
  ":where(:focus-visible){outline:2px solid var(--ring)}" +
  ":focus-visible{outline-width:2px !important;outline-offset:-2px !important}" +
  ":where(img:not(a[href] img, button img)){cursor:zoom-in}";

const THEME_GUIDE =
  "Use theme CSS variables on :root, not fixed colors: --background, --foreground, --muted, " +
  "--card, --popover, --secondary, --border, --ring, --primary, --accent, --destructive, " +
  "--warning, --success, --info, --code-background (most have a matching -foreground; accent, " +
  "destructive, and warning also have -surface), --chart-1 to --chart-6, --radius, --font-sans, " +
  "--font-mono. The base sheet sets background, text, and font.";

const LAYOUT_GUIDE =
  "Frame width is reply width (728px desktop, ~360px phones), on the thread background. " +
  "Leave html, body, and the outer element with no background color, no outer card, border, " +
  "banner title, or side padding. This wins over any rule that sets a page background. " +
  "T3 adds an overridable 8px html gutter for selection rings and shadows. Use fluid widths; " +
  "wrap wide tables in overflow-x:auto divs. A box that needs its own background gets 16px " +
  "padding and var(--radius) corners. Give charts fixed pixel heights. Let content set height; " +
  "vh or height:100% on html/body is rejected or loops.";

const PAGE_RULES =
  "Self-contained: inline <style> and <script>. Images and fonts must be data: URIs; remote " +
  "URLs do not load under connect-src 'none' / img-src data:. Relative paths do not load. " +
  "Let content set height: vh, vb, vmax and their s/d/l variants are rejected; height:100% " +
  "on html/body loops.";

export const GUIDANCE = [THEME_GUIDE, LAYOUT_GUIDE, PAGE_RULES].join("\n\n");

const VH_UNIT = /[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?[sld]?v(?:h|b|max)/gi;
const CSS_COMMENT = /\/\*[\s\S]*?\*\//g;
const BASE64_URI = /data:[^\s"'()]*;base64,[A-Za-z0-9+/=]+/gi;
const QUOTED = /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g;
const OUTER_SELECTOR = /^(?:html|body|:root)(?:[.:#\[][^\s>+~]*)?$/i;
const FIXED_COLOR = /#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})(?![0-9a-f])|\b(?:rgb|rgba|hsl|hsla)\(\s*[\d.]/gi;
const PADDING_PROP = /^padding(?:-(?:top|right|bottom|left|inline|block))?$/i;
const OUTER_PROP = /^(?:background(?:-color|-image)?|border(?:-(?:top|right|bottom|left|width|style|color|radius))?|box-shadow|padding(?:-(?:top|right|bottom|left|inline|block))?|(?:min-|max-)?height|position)$/i;
const STYLE_ATTR = /\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi;

function styleBlocks(html) {
  return [...html.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style\s*>/gi)].map((m) => m[1]);
}

function scriptBodies(html) {
  return [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script\s*>/gi)].map((m) => m[1]);
}

function styleAttrs(html) {
  return [...html.matchAll(STYLE_ATTR)].map((m) => m[1] ?? m[2] ?? m[3] ?? "");
}

function outerAttrs(html) {
  const out = [];
  for (const tag of html.matchAll(/<(html|body)\b[^>]*>/gi)) {
    for (const attr of tag[0].matchAll(STYLE_ATTR)) {
      out.push({ selector: tag[1].toLowerCase(), css: attr[1] ?? attr[2] ?? attr[3] ?? "" });
    }
  }
  return out;
}

function rules(css) {
  const out = [];
  for (const m of css.replace(CSS_COMMENT, " ").matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    out.push({ selector: m[1].trim(), body: m[2] });
  }
  return out;
}

function declarations(css) {
  return css.replace(CSS_COMMENT, " ").split(/[;{}]/).map((s) => s.trim()).filter(Boolean);
}

function splitSelector(selector) {
  return selector.split(",").map((s) => s.trim());
}

export function checkCoherence(html) {
  const src = typeof html === "string" ? html : String(html ?? "");
  const errors = [];
  const warnings = [];

  if (/<meta\b[^>]*\bname\s*=\s*["']?viewport\b/i.test(src)) {
    errors.push("rejects <meta name=viewport>");
  }
  if (/<base\b/i.test(src)) errors.push("rejects <base> element");
  if (/<meta\b[^>]*\bhttp-equiv\s*=/i.test(src)) errors.push("rejects <meta http-equiv>");

  const cssRegions = [...styleBlocks(src), ...styleAttrs(src)];
  for (const css of cssRegions) {
    const cleaned = css.replace(CSS_COMMENT, " ").replace(BASE64_URI, " ").replace(QUOTED, " ");
    if (VH_UNIT.test(cleaned)) errors.push("rejects viewport-height units (vh, vb, vmax and s/d/l variants)");
    VH_UNIT.lastIndex = 0;
  }
  // Inline JS strings commonly assign CSS heights, so only comments and base64 are skipped there.
  for (const body of scriptBodies(src)) {
    const cleaned = body.replace(CSS_COMMENT, " ").replace(BASE64_URI, " ");
    if (VH_UNIT.test(cleaned)) errors.push("rejects viewport-height units (vh, vb, vmax and s/d/l variants) in <script>");
    VH_UNIT.lastIndex = 0;
  }

  const scopedRules = [
    ...styleBlocks(src).flatMap((css) => rules(css)),
    ...outerAttrs(src).map((a) => ({ selector: a.selector, body: a.css })),
  ];
  const advisoryRules = [
    ...scopedRules,
    ...styleAttrs(src).map((css) => ({ selector: "inline", body: css })),
  ];

  for (const { selector, body } of scopedRules) {
    const parts = splitSelector(selector);
    const outer = parts.some((p) => OUTER_SELECTOR.test(p));
    const root = parts.some((p) => p.toLowerCase() === ":root");
    for (const decl of declarations(body)) {
      const match = /^(-?[-a-z0-9]+)\s*:\s*(.+)$/i.exec(decl);
      if (!match) continue;
      const prop = match[1].toLowerCase();
      const value = match[2];
      if (root && Object.hasOwn(TOKENS, prop)) {
        errors.push(`agent :root redefinition of host token ${prop} rejected`);
      }
      if (outer && OUTER_PROP.test(prop)) {
        const chrome =
          /^background/.test(prop) ||
          /^border|^box-shadow$/.test(prop) ||
          /^padding/.test(prop) ||
          (/height$/.test(prop) && /100\s*%/.test(value)) ||
          (prop === "position" && /^(?:fixed|sticky)$/i.test(value));
        if (chrome) errors.push(`fixed outer chrome rejected on ${selector}: ${prop}`);
      }
    }
  }

  for (const { selector, body } of advisoryRules) {
    if (splitSelector(selector).some((p) => p.toLowerCase() === ":root")) continue;
    if (splitSelector(selector).some((p) => OUTER_SELECTOR.test(p))) continue;
    for (const decl of declarations(body)) {
      const match = /^(-?[-a-z0-9]+)\s*:\s*(.+)$/i.exec(decl);
      if (!match) continue;
      const [, prop, value] = match;
      for (const color of value.match(FIXED_COLOR) ?? []) {
        warnings.push(`advisory fixed color ${color} outside :root; prefer host semantic tokens`);
      }
      if (PADDING_PROP.test(prop)) {
        for (const px of value.matchAll(/(\d+(?:\.\d+)?)px/g)) {
          if (Number(px[1]) < 16) {
            warnings.push(`advisory inner padding ${px[1]}px below 16px; use 16px and var(--radius)`);
          }
        }
      }
    }
  }

  return {
    ok: errors.length === 0,
    errors: [...new Set(errors)].sort(),
    warnings: [...new Set(warnings)].sort(),
  };
}
