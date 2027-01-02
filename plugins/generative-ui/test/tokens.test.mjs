import test from "node:test";
import assert from "node:assert/strict";
import { BASE_CSS, DEFAULT_THEME_CSS, GUIDANCE, TOKEN_NAMES, TOKENS, checkCoherence } from "../src/tokens.js";

const VH_ERROR = /viewport-height/i;

test("exports exactly 40 frozen TOKENS with exact dark and light values", () => {
  assert.equal(Object.isFrozen(TOKENS), true);
  assert.equal(Object.isFrozen(TOKEN_NAMES), true);
  assert.equal(TOKEN_NAMES.length, 40);
  assert.deepEqual(Object.keys(TOKENS), Array.from(TOKEN_NAMES));
  assert.equal(TOKENS["--background"].dark, "#0a0a0a");
  assert.equal(TOKENS["--background"].light, "#fcfcfc");
  assert.equal(TOKENS["--foreground"].dark, "#f5f5f5");
  assert.equal(TOKENS["--foreground"].light, "#27272a");
  assert.equal(TOKENS["--accent"].dark, "#346bf1");
  assert.equal(TOKENS["--accent"].light, "#1b4ed8");
  assert.equal(TOKENS["--chart-6"].dark, "#a3e635");
  assert.equal(TOKENS["--chart-6"].light, "#65a30d");
  assert.equal(TOKENS["--radius"].dark, "0.625rem");
  assert.equal(TOKENS["--radius"].light, "0.625rem");
  assert.equal(TOKENS["--font-mono"].dark, '"SF Mono", "SFMono-Regular", Menlo, Consolas, "Liberation Mono", monospace');
  assert.equal(TOKENS["--font-mono"].light, TOKENS["--font-mono"].dark);
});

test("DEFAULT_THEME_CSS emits dark :root and a prefers-color-scheme light override", () => {
  assert.ok(DEFAULT_THEME_CSS.includes(":root{color-scheme:dark;"));
  assert.ok(DEFAULT_THEME_CSS.includes("@media (prefers-color-scheme:light){:root{color-scheme:light;"));
  for (const name of TOKEN_NAMES) {
    assert.equal(DEFAULT_THEME_CSS.split(`${name}:`).length - 1, 2, name);
  }
});

test("BASE_CSS matches upstream base sheet", () => {
  assert.ok(BASE_CSS.includes("padding:8px"));
  assert.ok(BASE_CSS.includes("background:var(--background)"));
  assert.ok(BASE_CSS.includes("color:var(--foreground)"));
  assert.ok(BASE_CSS.includes("font-family:var(--font-sans)"));
  assert.ok(BASE_CSS.includes("scrollbar-width:none"));
  assert.ok(BASE_CSS.includes("body{margin:0}"));
  assert.ok(BASE_CSS.includes("var(--ring)"));
  assert.equal(BASE_CSS.includes("height:100%"), false);
});

test("GUIDANCE contains THEME_GUIDE, LAYOUT_GUIDE and PAGE_RULES", () => {
  assert.ok(GUIDANCE.includes("--chart-1 to --chart-6"));
  assert.ok(GUIDANCE.includes("728px desktop"));
  assert.ok(GUIDANCE.includes("8px html gutter"));
  assert.ok(GUIDANCE.includes("vh, vb, vmax"));
});

test("rejects viewport-height units in <style>, style= and <script>, skipping comments, strings and base64", () => {
  for (const html of ["<style>.a{height:100vh}</style>", '<div style="height:50svh">', '<script>const s="height:10vb"</script>']) {
    assert.ok(checkCoherence(html).errors.some((e) => VH_ERROR.test(e)), html);
  }
  for (const html of [
    "<style>.a{/* 100vh */ color:red}</style>",
    '<style>.a{content:"100vh"}</style>',
    "<style>.a{background:url(data:image/png;base64,AAAAvhBB)}</style>",
  ]) {
    assert.equal(checkCoherence(html).errors.some((e) => VH_ERROR.test(e)), false, html);
  }
});

test("rejects fixed outer chrome on html, body and :root", () => {
  for (const html of [
    "<style>html{background:#000}</style>",
    "<style>body{border:1px solid red}</style>",
    "<style>:root{padding:32px}</style>",
    "<style>html,body{height:100%}</style>",
    "<style>body{position:fixed}</style>",
  ]) {
    assert.ok(checkCoherence(html).errors.length > 0, html);
  }
});

test("rejects agent :root redefinition of any host token", () => {
  for (const html of ["<style>:root{--background:#fff}</style>", "<style>:root{--chart-3:red}</style>"]) {
    assert.ok(checkCoherence(html).errors.some((e) => e.includes("--")), html);
  }
});

test("advisory fixed colors and small inner padding produce warnings only", () => {
  const result = checkCoherence('<div style="color:#ff0000;padding:4px">hi</div>');
  assert.equal(result.ok, true);
  assert.equal(result.errors.length, 0);
  assert.ok(result.warnings.length > 0);
});

test("returns sorted, de-duplicated diagnostics", () => {
  const html = [
    "<style>html{background:#000} body{border:1px solid red} :root{--background:#fff;--accent:red} .x{height:10vh}</style>",
    '<div style="color:#ff0000;color:#ff0000;padding:4px">hi</div>',
  ].join("\n");
  const { errors, warnings } = checkCoherence(html);
  assert.deepEqual(errors, [...new Set(errors)].sort());
  assert.deepEqual(warnings, [...new Set(warnings)].sort());
});

test("checkCoherence is deterministic", () => {
  const html = '<style>:root{--background:#fff} .a{height:50vh;color:#abc}</style><p>hi</p>';
  assert.deepEqual(checkCoherence(html), checkCoherence(html));
  assert.deepEqual(
    JSON.stringify(checkCoherence(html).errors),
    JSON.stringify(checkCoherence(html).errors),
  );
});
