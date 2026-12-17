// Lint for the front end's workspace (pnpm-workspace.yaml): `pnpm lint` here, every package (or `eslint .` in one).
//
// THE BOUNDARIES BETWEEN ITS PACKAGES, every package's (the desktop app's too): a module imports its own package's
// modules by a path and any other package by its name, never by a path into it, and only a package its package.json
// names (frontend/lint/imports.mjs: `workspace/imports`); and the packages that run anywhere -- the protocol's core and
// the tokens, which a server in Node uses as a page does -- name no browser API and nothing of Node's but in their tests.
// frontend/lint/imports.test.mjs checks each rule fails what it should.
//
// And the page's (frontend/compositor/) import rules between its folders (application_layer/server/DESIGN.md,
// "Rules"): core/ imports no feature; the compositor's own modules (features/: the layout, the apps' host, the page's
// shell, the notifications, the contributions) import core/ and one another; and the app's own files (main.tsx,
// styles.ts, app/: the App, its one root, what starts the page) put them together.
import js from "@eslint/js";
import boundaries from "eslint-plugin-boundaries";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import { builtinModules } from "node:module";
import tseslint from "typescript-eslint";
import imports from "./frontend/lint/imports.mjs";

const ROOT = import.meta.dirname;
const PAGE = "frontend/compositor";
/** The first party apps' panels (apps/<name>/panel: Chat's, Settings', the Monitor's, the Launcher's), each a package of
 * the workspace. */
const PANELS = "apps/*/panel";
/** What the full lint covers: the page, the packages and the first party apps' panels (the desktop app has its own
 * checks: the boundaries alone), and the backends of the apps Lighthouse ships (apps/chat/backend). */
const BACKENDS = "apps/*/backend/**/*.{ts,mjs}";
/** The platform in TypeScript (lighthouse/platform: DESIGN.md, "Step 15"): its own import rules are its test's
 * (lighthouse/platform/test/imports.test.ts), not the packages' boundaries -- it imports utils/rpc's client and the
 * contracts' data by their paths, as the generated clients do. */
const PLATFORM = "lighthouse/platform/{src,test}/**/*.{ts,mjs}";
const LINTED = [
  `${PAGE}/**/*.{ts,tsx,js,mjs}`,
  "frontend/packages/**/*.{ts,tsx,js,mjs}",
  `${PANELS}/**/*.{ts,tsx,js,mjs}`,
  "frontend/lint/**/*.mjs",
  BACKENDS,
  PLATFORM,
  "lighthouse/platform/build.mjs",
];
/** The packages that run in Node as in a browser: their code, less their tests (the live documents' merge, no I/O of
 * its own, among them). */
const NEUTRAL = [
  "frontend/packages/protocol/src/**/*.ts",
  "frontend/packages/tokens/src/**/*.ts",
];
const ES = new Set(Object.keys(globals.es2025));
const BROWSER_ONLY = Object.keys(globals.browser).filter(
  (g) => !(g in globals.node) && !ES.has(g),
);
const NODE_ONLY = Object.keys(globals.node).filter(
  (g) => !(g in globals.browser) && !ES.has(g),
);

export default tseslint.config(
  // (the page's types.gen.ts: generated from the Python server's schema until step 15.12a, over max-lines by far;
  // what is built; the vendored scripts, as their authors built them; and what is no package of the workspace's)
  {
    ignores: [
      "**/node_modules/",
      "**/test-results/",
      "**/playwright-report/",
      "frontend/desktop/{dist,out}/",
      `${PANELS}/dist/`,
      `${PANELS}/src/core/api/types.gen.ts`,
      "apps/*/backend/dist/",
      `${PAGE}/src/core/model/schema.gen.ts`,
      "frontend/packages/ui/src/home/types.gen.ts",
      "frontend/packages/vendor/",
      "{ag,tests/context,agent_layer,application_layer,tests}/",
      "lighthouse/*",
      "!lighthouse/platform/",
      "lighthouse/platform/dist/",
      "lighthouse/platform/static/",
      "lighthouse/platform/panel_kit/",
    ],
  },
  {
    files: LINTED,
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
  },
  {
    files: [
      `${PAGE}/src/**/*.{ts,tsx}`,
      "frontend/packages/ui/src/**/*.{ts,tsx}",
      `${PANELS}/src/**/*.{ts,tsx}`,
    ],
    ...reactHooks.configs.flat["recommended-latest"],
  },
  {
    files: LINTED,
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules: {
      "max-lines": [
        "error",
        { max: 500, skipBlankLines: true, skipComments: true },
      ],
    },
  },
  // what is generated (a *.gen.ts: the protocol's definition.gen.ts, from the interface's definition; @lighthouse/turns'
  // agent_api.gen.ts, from AgentAPI's data) is as long as what it is made from
  {
    files: ["frontend/**/*.gen.ts", "apps/*/backend/src/**/*.gen.ts", "lighthouse/platform/src/**/*.gen.ts"],
    rules: { "max-lines": "off" },
  },
  // (an op of no arguments has its arguments' type all the same: an empty interface, in the generated clients)
  { files: ["lighthouse/platform/src/**/*.gen.ts"], rules: { "@typescript-eslint/no-empty-object-type": "off" } },
  // the boundaries between the packages: every one's modules, the desktop app's and the apps' panels' and backends' too
  {
    files: ["frontend/**/*.{ts,tsx,cts,mts,js,mjs,cjs}", `${PANELS}/**/*.{ts,tsx,cts,mts,js,mjs,cjs}`, BACKENDS],
    languageOptions: { parser: tseslint.parser },
    plugins: { workspace: { rules: { imports } } },
    rules: { "workspace/imports": "error" },
  },
  // what runs anywhere: no browser API, nothing of Node's
  {
    files: NEUTRAL,
    ignores: ["**/*.test.ts"],
    rules: {
      "no-restricted-globals": [
        "error",
        ...BROWSER_ONLY.map((name) => ({
          name,
          message: "A browser's: this package runs in Node as in a browser.",
        })),
        ...NODE_ONLY.map((name) => ({
          name,
          message: "Node's: this package runs in a browser as in Node.",
        })),
      ],
      "no-restricted-imports": [
        "error",
        {
          patterns: [
            {
              regex: "^node:",
              message: "Node's: this package runs in a browser as in Node.",
            },
          ],
          paths: builtinModules.map((name) => ({
            name,
            message: "Node's: this package runs in a browser as in Node.",
          })),
        },
      ],
    },
  },
  // One React root in the page (src/main.tsx): every other part React draws is a mount of it (core/ui/mounts.tsx). A
  // test's own root may be made where the test needs one.
  {
    files: [`${PAGE}/src/**/*.{ts,tsx}`],
    ignores: [
      `${PAGE}/src/main.tsx`,
      `${PAGE}/src/vitest.setup.tsx`,
      `${PAGE}/src/**/*.test.{ts,tsx}`,
    ],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            {
              name: "react-dom/client",
              message:
                "The page has one React root (src/main.tsx): draw into a node with core/ui/mounts.tsx's mountIn.",
            },
          ],
        },
      ],
    },
  },
  {
    files: [`${PAGE}/src/**/*.{ts,tsx}`],
    plugins: { boundaries },
    settings: {
      "boundaries/root-path": ROOT, // (its patterns from here, wherever ESLint runs)
      "import/resolver": { node: { extensions: [".ts", ".tsx", ".js"] } },
      "boundaries/elements": [
        { type: "core", pattern: `${PAGE}/src/core` },
        // the compositor's own modules (src/features/): one element, which imports one another inside it -- the layout, the
        // apps' host, the page's shell, the notifications, the contributions -- and core/, never the app (step 12, phase 7)
        { type: "feature", pattern: `${PAGE}/src/features` },
        { type: "app", pattern: `${PAGE}/src/*.{ts,tsx}` },
        // the App: the page's one React root, its providers, what starts the page, what it hands down (src/app/)
        { type: "app", pattern: `${PAGE}/src/app` },
      ],
    },
    rules: {
      "boundaries/dependencies": [
        "error",
        {
          default: "disallow",
          policies: [
            {
              from: { element: { type: "core" } },
              allow: { to: { element: { type: "core" } } },
            },
            {
              from: { element: { type: "feature" } },
              allow: { to: { element: { type: "core" } } },
            },
            {
              from: { element: { type: "app" } },
              allow: {
                to: {
                  element: { types: { anyOf: ["core", "feature", "app"] } },
                },
              },
            },
            { allow: { to: { module: { origin: "external" } } } },
          ],
        },
      ],
    },
  },
);
