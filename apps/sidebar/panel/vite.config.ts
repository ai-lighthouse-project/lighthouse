// The Sidebar's panel (apps/sidebar: the list of actors, a first party app's panel in the side slot): built into
// dist/, which its manifest's [panel] entry names (dist/index.html) and the server serves on the app's own origin --
// with the panel kit at /_lighthouse/ (lighthouse.js: its `lighthouse`), which no build of this bundles. Its tests (Vitest,
// jsdom) as the page's.
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vitest/config";
import { TOPICS } from "./src/frame/topics.ts";

/** The home's fields the list reads, written into the page's head (index.html), which asks them as the script loads. */
const topics: Plugin = {
  name: "sidebar-topics",
  transformIndexHtml: (html) => html.replace("__SIDEBAR_TOPICS__", JSON.stringify(TOPICS)),
};

// mode "snapshot" (`vite build --mode snapshot`, after the panel's own): the panel for a snapshot (snapshot.html,
// src/snapshot.ts) -- one script and one stylesheet, no chunks, into dist/snapshot/, which a snapshot carries inside it
// (the server's page(snapshot)): a page standing alone has no server to load a chunk from
export default defineConfig(({ mode }) => ({
  plugins: [react(), topics],
  base: "./", // (served at the app's origin's root: its files beside index.html)
  build:
    mode === "snapshot"
      ? {
          outDir: "dist/snapshot",
          emptyOutDir: true,
          rolldownOptions: { input: "snapshot.html", output: { codeSplitting: false } },
        }
      : { outDir: "dist", emptyOutDir: true },
  test: {
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    // a test drawn in jsdom, given 20 s: the default 5 s was missed by real work on a loaded machine (a Patched
    // view test at 5.1 s, load ~124, 2026-12-09); a test that hangs still fails, named
    testTimeout: 20_000,
    setupFiles: ["src/vitest.setup.tsx"], // what the list's mounts draw, rendered without the panel's root
  },
}));
