// Chat's panel (apps/chat: every agent's pane, a first party app's panel): built into dist/, which its manifest's
// [panel] entry names (dist/index.html) and the server serves on the app's own origin -- with the panel kit at
// /_lighthouse/ (lighthouse.js: its `lighthouse`), which no build of this bundles -- and the scripts the page vendors
// (frontend/packages/vendor: marked and DOMPurify for Markdown, xterm.js for the Terminal view), copied into
// dist/vendor/: a panel serves its libraries itself. Its tests (Vitest, jsdom) as the page's.
import fs from "node:fs";
import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vitest/config";

const VENDOR = path.resolve(import.meta.dirname, "../../../frontend/packages/vendor");
const VENDORED = ["marked.min.js", "purify.min.js", "xterm.js", "addon-fit.js", "addon-webgl.js", "xterm.css"];

/** The vendored scripts, as the page has them, in the build's vendor/. */
const vendored: Plugin = {
  name: "chat-vendored",
  apply: "build",
  generateBundle() {
    for (const f of VENDORED)
      this.emitFile({ type: "asset", fileName: `vendor/${f}`, source: fs.readFileSync(path.join(VENDOR, f)) });
  },
};

/** KaTeX's styles naming its fonts as woff2 only (the page's vite.config.ts: every browser reads woff2). */
const katexWoff2: Plugin = {
  name: "chat-katex-woff2",
  enforce: "pre",
  transform(code, id) {
    if (!/[\\/]katex[\\/]dist[\\/]katex(\.min)?\.css$/.test(id)) return null;
    return { code: code.replace(/,\s*url\([^)]*\.(?:woff|ttf)\)\s*format\("(?:woff|truetype)"\)/g, ""), map: null };
  },
};

export default defineConfig({
  plugins: [react(), vendored, katexWoff2],
  base: "./", // (served at the app's origin's root: its files beside index.html)
  build: { outDir: "dist", emptyOutDir: true },
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    // a test drawn in jsdom, given 20 s: the default 5 s was missed by real work on a loaded machine (a Patched
    // view test at 5.1 s, load ~124, 2026-12-09); a test that hangs still fails, named
    testTimeout: 20_000,
    passWithNoTests: true,
    setupFiles: ["src/vitest.setup.tsx"],
  },
});
