// The boundaries between the workspace's packages (pnpm-workspace.yaml), as an ESLint rule (eslint.config.mjs's
// `workspace/imports`): what a module imports -- `import`, `export ... from`, `import()`, a type's `import("...")`,
// `require` -- is
//   - relative ("./x", "../y"), and inside the module's own package: another package is imported by its name, never by
//     a path into it (but for ALLOWED_OUTSIDE: what the Python package ships, which is no package of the workspace's);
//   - Node's own (`node:fs`, `path`); or
//   - a package its package.json names (dependencies, devDependencies, peerDependencies, optionalDependencies), or the
//     package itself.
import fs from "node:fs";
import { builtinModules } from "node:module";
import path from "node:path";

const ROOT = path.resolve(import.meta.dirname, "../..");
/** The workspace's packages' folders, as pnpm-workspace.yaml lists them (a pattern's "*": each folder in it). */
function packageDirs() {
  const yaml = fs.readFileSync(path.join(ROOT, "pnpm-workspace.yaml"), "utf8");
  const listed = [...yaml.matchAll(/^\s+-\s+(\S+)\s*$/gm)].map((m) => m[1].replace(/^["']|["']$/g, ""));
  return listed.flatMap((p) =>
    p.endsWith("/*")
      ? fs
          .readdirSync(path.join(ROOT, p.slice(0, -2)), { withFileTypes: true })
          .filter((d) => d.isDirectory() && fs.existsSync(path.join(ROOT, p.slice(0, -2), d.name, "package.json")))
          .map((d) => path.join(ROOT, p.slice(0, -2), d.name))
      : [path.join(ROOT, p)],
  );
}
/** Folders outside every package a relative import may still reach, and why. */
export const ALLOWED_OUTSIDE = {
  [path.join(ROOT, "lighthouse/testing/e2e")]:
    "Lighthouse's Playwright helpers, shipped in the Python package for apps' own tests, which the page's re-export",
};

let packages = null;
/** Each package: its folder, its name, and every package it names. */
function workspace() {
  if (packages) return packages;
  packages = packageDirs()
    .map((dir) => {
      const manifest = JSON.parse(fs.readFileSync(path.join(dir, "package.json"), "utf8"));
      const named = new Set([manifest.name]);
      for (const key of ["dependencies", "devDependencies", "peerDependencies", "optionalDependencies"])
        for (const dep of Object.keys(manifest[key] || {})) named.add(dep);
      return { dir, name: manifest.name, named };
    })
    .sort((a, b) => b.dir.length - a.dir.length); // (the innermost first)
  return packages;
}
const inside = (dir, file) => file === dir || file.startsWith(dir + path.sep);
const NODE = new Set(builtinModules);
/** The package a bare specifier names: "@scope/name" or "name", less any path in it. */
const packageOf = (spec) => (spec.startsWith("@") ? spec.split("/").slice(0, 2).join("/") : spec.split("/")[0]);

export default {
  meta: {
    type: "problem",
    docs: { description: "an import stays inside its package, or names a package its package.json names" },
    schema: [],
  },
  create(context) {
    const file = path.resolve(context.filename);
    const own = workspace().find((p) => inside(p.dir, file));
    if (!own) return {};
    const check = (node, spec) => {
      if (typeof spec !== "string" || !spec) return;
      if (spec.startsWith(".")) {
        const target = path.resolve(path.dirname(file), spec);
        if (inside(own.dir, target) || Object.keys(ALLOWED_OUTSIDE).some((d) => inside(d, target))) return;
        const there = workspace().find((p) => inside(p.dir, target));
        return context.report({
          node,
          message: there
            ? `"${spec}" reaches into ${there.name}: import it by its name ("${there.name}"), as its package.json exports it.`
            : `"${spec}" reaches out of ${own.name} (${path.relative(ROOT, target)}): a package's modules import only its own by a path.`,
        });
      }
      if (spec.startsWith("/") || /^[a-z]+:/.test(spec)) {
        if (spec.startsWith("node:")) return;
        return; // a URL's or a bundler's own (virtual:...), not a package's
      }
      const name = packageOf(spec);
      if (NODE.has(name) || own.named.has(name)) return;
      context.report({
        node,
        message: `${own.name} imports ${name}, which its package.json does not name: add it to its dependencies (or devDependencies).`,
      });
    };
    const source = (node) => node.source && check(node.source, node.source.value);
    return {
      ImportDeclaration: source,
      ExportAllDeclaration: source,
      ExportNamedDeclaration: source,
      ImportExpression: (node) => node.source.type === "Literal" && check(node.source, node.source.value),
      TSImportType: (node) => {
        const arg = node.source || (node.argument && (node.argument.literal || node.argument));
        if (arg && arg.type === "Literal") check(arg, arg.value);
      },
      TSExternalModuleReference: (node) =>
        node.expression.type === "Literal" && check(node.expression, node.expression.value),
      CallExpression: (node) => {
        if (
          node.callee.type === "Identifier" &&
          node.callee.name === "require" &&
          node.arguments[0]?.type === "Literal"
        )
          check(node.arguments[0], node.arguments[0].value);
      },
    };
  },
};
