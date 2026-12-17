// Lint for apps' panels (README.md, "Panel lint"): browser code outside any build, each panel's loaded by its
// panel/index.html. A panel's page loads plain scripts, in order, and may load one ES module, its entry
// (`<script type="module">`), after them:
// - the plain scripts on a page share one scope: each is given, as globals, what the others on its page declare -- the
//   panel kit's among them (/_lighthouse/lighthouse.js, /_lighthouse/kit.js) -- so a name declared on none of them is still caught;
// - a module, and each module it imports (the panel's own; a library's its backend serves, --served), is linted as
//   one: no names but its own, what it imports, and the libraries' globals -- so a missing import is an undefined
//   name -- and each import must name a module of the panels, and what that module exports. A library a panel bundles as an ES module (its vendor/ folder) is followed for what it exports, but not
//   linted, nor walked for imports of its own.
//
//   node lint_panels.mjs [--app FOLDER ...] [--apps-in FOLDER] [--kit] [--served URL=FOLDER ...] [--modules FOLDER ...]
//     --app FOLDER      an app's folder (its panel/), linted -- `python -m lighthouse.testing.lint_panels`
//                       runs this with --app . from an app's own repository
//     --apps-in FOLDER  each app folder in FOLDER (one holding an app.toml)
//     --kit             Lighthouse's own panel kit too (its build, lighthouse/platform/panel_kit/: kit.js and
//                       lighthouse.js): Lighthouse's run
//     --served URL=FOLDER  a path of the app's origin its backend serves from FOLDER: a library's panel code
//                       (lighthouse-fileedit's, /api/fileedit/=<lighthouse_fileedit.PANEL>) -- a page's scripts and a module's
//                       imports under URL found there, each import checked against what it exports
//     --modules FOLDER  each .js in FOLDER linted as an ES module of a page with the panel kit: a library's panel code,
//                       in its own repository
//
// ESLint, @eslint/js and globals are loaded from where it runs (the working directory's node_modules -- an app's own, or
// Lighthouse's frontend's -- or LIGHTHOUSE_LINT_FROM's), as e2e/pw.ts loads Playwright: an installed Lighthouse has no
// node_modules of its own. The panel kit's files are beside this one, as installed (the platform's panel_kit/, built
// with its page: build.mjs, at the repository's root).
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

const from = createRequire(
  path.join(process.env.LIGHTHOUSE_LINT_FROM || process.cwd(), "package.json"),
);
const load = async (name) => import(pathToFileURL(from.resolve(name)).href);
const pick = (mod, key) => mod[key] ?? mod.default?.[key]; // (a CommonJS module's exports: its default too)
const eslintMod = await load("eslint");
const ESLint = pick(eslintMod, "ESLint"),
  Linter = pick(eslintMod, "Linter");
const js = { configs: pick(await load("@eslint/js"), "configs") };
const globalsMod = await load("globals");
const globals = { browser: pick(globalsMod, "browser") };

const KIT = path.resolve(import.meta.dirname, "..", "platform", "panel_kit"); // the panel kit, as Lighthouse serves it
// what the shared libraries a panel loads before its own code put on window (the panel kit's; the platform's vendor/)
const LIBS = {
  Lighthouse: "readonly",
  agKit: "readonly",
  marked: "readonly",
  DOMPurify: "readonly",
};

// -- what to lint

const args = process.argv.slice(2);
const apps = [];
const served = []; // [URL path, folder]: what the app's backend serves from a folder (--served)
const libraries = []; // folders whose .js are ES modules, linted (--modules)
let kit = false;
for (let i = 0; i < args.length; i++) {
  if (args[i] === "--kit") kit = true;
  else if (args[i] === "--app") apps.push(path.resolve(args[++i]));
  else if (args[i] === "--served") {
    const [url, folder] = (args[++i] || "").split(/=(.*)/s);
    if (!url || !folder) {
      console.error(`lint_panels: --served URL=FOLDER, not ${args[i]}`);
      process.exit(2);
    }
    served.push([url.endsWith("/") ? url : url + "/", path.resolve(folder)]);
  } else if (args[i] === "--modules") libraries.push(path.resolve(args[++i]));
  else if (args[i] === "--apps-in") {
    const root = path.resolve(args[++i]);
    for (const name of fs.readdirSync(root).sort())
      if (fs.existsSync(path.join(root, name, "app.toml")))
        apps.push(path.join(root, name));
  } else {
    console.error(
      `lint_panels: ${args[i]}? (--app FOLDER, --apps-in FOLDER, --kit, --served URL=FOLDER, --modules FOLDER)`,
    );
    process.exit(2);
  }
}
if (!apps.length && !kit && !libraries.length) apps.push(process.cwd());

const jsIn = (dir) =>
  fs.existsSync(dir)
    ? fs
        .readdirSync(dir)
        .filter((f) => f.endsWith(".js"))
        .sort()
        .map((f) => path.join(dir, f))
    : [];
// the files linted: each app's panel/*.js, the libraries' (--modules), and the kit's own (--kit): kit.js, as written --
// lighthouse.js is built (frontend/packages/kit/build.mjs) of modules the workspace's ESLint lints
const LINTED = [
  ...apps.flatMap((app) => jsIn(path.join(app, "panel"))),
  ...libraries.flatMap(jsIn),
  ...(kit ? [path.join(KIT, "kit.js")] : []),
];

/** A served script's file: the panel kit, agKit, a library's the backend serves (--served), or the panel's own; null
 * for a vendored library or one from elsewhere. */
function fileOf(app, src) {
  if (src === "/_lighthouse/lighthouse.js") return path.join(KIT, "lighthouse.js");
  if (src === "/_lighthouse/kit.js") return path.join(KIT, "kit.js");
  const lib = served.find(([url]) => src.startsWith(url));
  if (lib)
    return src.endsWith(".js")
      ? path.join(lib[1], src.slice(lib[0].length))
      : null;
  if (src.startsWith("/") || /^https?:/.test(src)) return null;
  return path.join(app, "panel", src);
}

/** The file a module's import names, as the page's origin serves it; null: none such. */
function imported(fromFile, spec) {
  let file = null;
  if (spec.startsWith("./") || spec.startsWith("../"))
    file = path.join(path.dirname(fromFile), spec);
  else if (served.some(([url]) => spec.startsWith(url)))
    file = fileOf("", spec);
  return file && fs.existsSync(file) ? file : null;
}

const linter = new Linter({ configType: "flat" });
/** What `visit` finds walking a file's syntax tree, parsed as a script or a module. */
function scan(file, sourceType, visit) {
  const found = [];
  const plugin = { rules: { scan: { create: (ctx) => visit(ctx, found) } } };
  linter.verify(fs.readFileSync(file, "utf8"), [
    {
      languageOptions: { ecmaVersion: "latest", sourceType },
      plugins: { plugin },
      rules: { "plugin/scan": "error" },
    },
  ]);
  return found;
}
/** The names `file` declares in the scope its page's scripts share. */
const declared = (file) =>
  scan(file, "script", (ctx, found) => ({
    "Program:exit": (node) =>
      found.push(...ctx.sourceCode.getScope(node).variables.map((v) => v.name)),
  }));
/** The modules a module imports from (and exports from). */
const importsOf = (file) =>
  scan(file, "module", (_ctx, found) => {
    const add = (node) => node.source && found.push(node.source.value);
    return {
      ImportDeclaration: add,
      ExportNamedDeclaration: add,
      ExportAllDeclaration: add,
    };
  });
/** The names a module exports ("default": its default). */
const exportsOf = (file) =>
  new Set(
    scan(file, "module", (_ctx, found) => ({
      ExportNamedDeclaration(node) {
        const d = node.declaration;
        if (d && d.id) found.push(d.id.name);
        for (const v of (d && d.declarations) || [])
          if (v.id.type === "Identifier") found.push(v.id.name);
        for (const s of node.specifiers)
          found.push(s.exported.name ?? s.exported.value);
      },
      ExportDefaultDeclaration: () => found.push("default"),
      ExportAllDeclaration: (node) =>
        node.exported && found.push(node.exported.name ?? node.exported.value),
    })),
  );

/** Each panel's page: its plain scripts, in the order it loads them, and its modules (its entry, and what it imports). */
function pages() {
  const out = [];
  for (const app of apps) {
    const html = path.join(app, "panel", "index.html");
    if (!fs.existsSync(html)) continue;
    const page = { scripts: [], modules: new Set() };
    for (const [tag, src] of fs
      .readFileSync(html, "utf8")
      .matchAll(/<script\b[^>]*\bsrc="([^"]+)"[^>]*>/g)) {
      const file = fileOf(app, src);
      if (!file || !fs.existsSync(file)) continue;
      if (/\btype="module"/.test(tag)) page.modules.add(file);
      else page.scripts.push(file);
    }
    // what the modules import, walked as it is found (a Set: each module once, those it adds after it)
    const vendored = (file) => file.split(path.sep).includes("vendor");
    for (const file of page.modules)
      for (const spec of vendored(file) ? [] : importsOf(file)) {
        const got = imported(file, spec);
        if (got) page.modules.add(got);
      }
    out.push(page);
  }
  // the kit's own page: its two plain scripts -- with each library's modules (--modules), an ES module in each file
  if (kit || libraries.length)
    out.push({
      scripts: [path.join(KIT, "kit.js"), path.join(KIT, "lighthouse.js")],
      modules: new Set(libraries.flatMap(jsIn)),
    });
  return out;
}

const shared = new Map(); // a plain script: what the other scripts on its pages declare
const modules = new Set();
for (const page of pages()) {
  for (const file of page.modules) modules.add(file);
  for (const file of page.scripts) {
    const got = shared.get(file) || {};
    for (const other of page.scripts)
      if (other !== file) for (const n of declared(other)) got[n] = "writable";
    shared.set(file, got);
  }
}
for (const file of modules)
  if (shared.has(file))
    throw new Error(`${file}: loaded as a plain script and as a module`);

// Each import (and export from another module) names a module of the panels, and what that module exports.
const panels = {
  rules: {
    imports: {
      meta: { type: "problem" },
      create(ctx) {
        const nameOf = (s) =>
          s.type === "ImportDefaultSpecifier"
            ? "default"
            : s.type === "ImportSpecifier"
              ? (s.imported.name ?? s.imported.value)
              : s.type === "ExportSpecifier"
                ? (s.local.name ?? s.local.value)
                : null; // `* as x`: the module, whatever it exports
        const check = (node) => {
          if (!node.source) return;
          const file = imported(ctx.filename, node.source.value);
          if (!file)
            return ctx.report({
              node: node.source,
              message: `No module of the panels at ${node.source.value}.`,
            });
          const names = exportsOf(file);
          for (const s of node.specifiers || [])
            if (nameOf(s) && !names.has(nameOf(s)))
              ctx.report({
                node: s,
                message: `${path.basename(file)} exports no ${nameOf(s)}.`,
              });
        };
        return {
          ImportDeclaration: check,
          ExportNamedDeclaration: check,
          ExportAllDeclaration: check,
        };
      },
    },
  },
};

// ESLint looks only under its folder: the one that holds every file linted (an app's own; Lighthouse's root for its run)
const common = (files) =>
  files.map(path.dirname).reduce((a, b) => {
    while (b !== a && !b.startsWith(a + path.sep)) a = path.dirname(a);
    return a;
  });
const CWD = LINTED.length ? common(LINTED) : process.cwd();
const rel = (file) => path.relative(CWD, file).split(path.sep).join("/");
const inside = (file) => !path.relative(CWD, file).startsWith("..");
const FILES = LINTED.map(rel);

const eslint = new ESLint({
  cwd: CWD,
  overrideConfigFile: true,
  overrideConfig: [
    { ignores: ["**/vendor/**", "**/assets/**", "**/node_modules/**"] },
    {
      files: FILES,
      ...js.configs.recommended,
      languageOptions: {
        ecmaVersion: "latest",
        sourceType: "script",
        globals: { ...globals.browser, ...LIBS },
      },
    },
    {
      files: FILES,
      rules: {
        // a catch that only goes on, keys left out of a copy (`_x`), a value only some calls pass on
        "no-unused-vars": [
          "error",
          {
            vars: "local",
            caughtErrors: "none",
            ignoreRestSiblings: true,
            varsIgnorePattern: "^_",
            argsIgnorePattern: "^_",
          },
        ],
      },
    },
    ...[...modules].filter(inside).map((file) => ({
      files: [rel(file)],
      languageOptions: { sourceType: "module" },
      plugins: { panels },
      rules: { "panels/imports": "error" },
    })),
    ...[...shared]
      .filter(([file]) => inside(file))
      .map(([file, names]) => ({
        files: [rel(file)],
        languageOptions: { globals: names },
      })),
  ],
});
const results = FILES.length ? await eslint.lintFiles(FILES) : [];
const out = (await eslint.loadFormatter("stylish")).format(results);
if (out) console.log(out);
console.error(
  `lint_panels: ${FILES.length} file${FILES.length === 1 ? "" : "s"} of ${apps.length} app${apps.length === 1 ? "" : "s"}${libraries.length ? ` and ${libraries.length} librar${libraries.length === 1 ? "y" : "ies"}` : ""}${kit ? " and the panel kit" : ""}`,
);
process.exitCode = results.some((r) => r.errorCount) ? 1 : 0;
