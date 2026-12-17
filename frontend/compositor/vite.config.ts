// The platform's front end (application_layer/server/DESIGN.md). Its build goes to lighthouse/platform/static/, which the server serves
// and the Python package ships -- with what the platform serves beside the page (besideThePage, and public/: the icons
// and the PWA manifest); `vite` alone serves it in development, the platform's own routes passed through to the
// platform at LIGHTHOUSE_PLATFORM_URL (default: the one ag runs, http://127.0.0.1:4200).
import fs from "node:fs";
import path from "node:path";
import react from "@vitejs/plugin-react";
import { runnerImport } from "vite";
import { defineConfig, type Plugin } from "vitest/config";

const platform = process.env.LIGHTHOUSE_PLATFORM_URL || "http://127.0.0.1:4200";
const VENDOR = ["marked.min.js", "purify.min.js", "xterm.js", "addon-fit.js", "addon-webgl.js"];

/** In development, the vendored scripts the platform puts where index.html says <!--VENDOR--> (server.py's page()). */
const vendorInDev: Plugin = {
  name: "ag-vendor-in-dev",
  apply: "serve",
  transformIndexHtml: (html) =>
    html.replace(
      "<!--VENDOR-->",
      VENDOR.map((f) => `<script src="/vendor/${f}"></script>`).join("\n") +
        '\n<link rel="stylesheet" href="/vendor/xterm.css">',
    ),
};

/** What the platform serves beside the page, put in its build (DESIGN.md, step 15, section 3: the page's assets are the
 * front end's): the vendored scripts (@lighthouse/vendor: those index.html has inside it where it says <!--VENDOR-->,
 * which /vendor/<name> serves too, each with its licence) into vendor/, and the avatars' pictures and what they say
 * (@lighthouse/ui's avatars/: each <kind>/<name>.svg, and hello.toml) into avatars/ -- the platform's avatars.py gives
 * its actors those found there, and serves them at /avatars/<kind>/<name>.svg. (The icons and the PWA manifest are
 * public/'s, which Vite copies as they are.) */
const PACKAGES = path.resolve(import.meta.dirname, "../packages");
const besideThePage: Plugin = {
  name: "lighthouse-beside-the-page",
  apply: "build",
  generateBundle() {
    const put = (fileName: string, file: string) =>
      this.emitFile({ type: "asset", fileName, source: fs.readFileSync(file) });
    const vendor = path.join(PACKAGES, "vendor");
    for (const f of fs.readdirSync(vendor).sort())
      if (f !== "package.json" && fs.statSync(path.join(vendor, f)).isFile()) put(`vendor/${f}`, path.join(vendor, f));
    const avatars = path.join(PACKAGES, "ui", "avatars");
    put("avatars/hello.toml", path.join(avatars, "hello.toml"));
    for (const kind of fs.readdirSync(avatars).sort()) {
      const folder = path.join(avatars, kind);
      if (!fs.statSync(folder).isDirectory()) continue;
      for (const f of fs.readdirSync(folder).sort())
        if (f.endsWith(".svg")) put(`avatars/${kind}/${f}`, path.join(folder, f));
    }
  },
};

/** KaTeX's styles (@lighthouse/ui's katex.ts) naming its fonts as woff2 only: every browser the page runs in reads woff2, so the
 * woff and ttf copies they also name (40 more files) are left out of the build. Before Vite's own CSS step, which
 * builds in each file a stylesheet names. */
const katexWoff2: Plugin = {
  name: "ag-katex-woff2",
  enforce: "pre",
  transform(code, id) {
    if (!/[\\/]katex[\\/]dist[\\/]katex(\.min)?\.css$/.test(id)) return null;
    return { code: code.replace(/,\s*url\([^)]*\.(?:woff|ttf)\)\s*format\("(?:woff|truetype)"\)/g, ""), map: null };
  },
};

/** The page's own parts drawn into index.html where it says <!--CHROME--> (src/app/server.tsx: src/app/Chrome.tsx's
 * components, rendered in Node), so the browser's parser draws them before the page's script runs and the script finds
 * them there (the App drawing what changes into them: src/app/Live.tsx) -- in the build, and as `vite` serves the page.
 * Drawn from the components at each build, they never part; and a part the App draws into missing from them is an error
 * of the page's (Chrome.tsx's chromePart), which every browser test fails on. */
const CHROME = "<!--CHROME-->";
const chromeInHtml: Plugin = {
  name: "lighthouse-chrome-in-html",
  async transformIndexHtml(html, ctx) {
    if (!html.includes(CHROME)) throw new Error(`index.html: no ${CHROME} to draw the page's own parts at`);
    const entry = "/src/app/server.tsx";
    const { render } = (
      ctx.server
        ? await ctx.server.ssrLoadModule(entry)
        : (await runnerImport(`.${entry}`, { configFile: false, logLevel: "error", root: import.meta.dirname })).module
    ) as { render: () => string };
    return html.replace(CHROME, render());
  },
};

export default defineConfig({
  plugins: [react(), vendorInDev, besideThePage, katexWoff2, chromeInHtml],
  build: { outDir: "../../lighthouse/platform/static", emptyOutDir: true },
  server: {
    host: "127.0.0.1", // as the platform's own address
    proxy: Object.fromEntries(
      // the Host kept as the page's, as the platform's own-page check (server.py's own_page) expects
      ["/api", "/avatars", "/icons", "/manifest.webmanifest", "/vendor", "/views", "/apps", "/_lighthouse"].map((p) => [
        p,
        // ws: the page's own connection, /_lighthouse/ws (core/lighthouse/lighthouse.ts)
        { target: platform, changeOrigin: false, ws: true },
      ]),
    ),
  },
  test: {
    // (and the browser tests' helpers' own: e2e/*.test.ts -- Playwright's specs are e2e/*.spec.ts)
    include: ["src/**/*.test.{ts,tsx}", "e2e/*.test.ts"],
    environment: "jsdom",
    // a test drawn in jsdom, given 20 s: the default 5 s was missed by real work on a loaded machine (a Patched
    // view test at 5.1 s, load ~124, 2026-12-09); a test that hangs still fails, named
    testTimeout: 20_000,
    passWithNoTests: true,
    setupFiles: ["src/vitest.setup.tsx"], // what the features' mounts draw, rendered without the App
  },
});
