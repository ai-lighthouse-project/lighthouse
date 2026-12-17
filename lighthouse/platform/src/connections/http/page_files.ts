// The page and the files it loads (application_layer/server/api/page.py, server.py's `page`, `asset`; avatars.py's
// `path`, `bare`; api/apps.py's `apps_mark`): its build (static/), the vendored scripts, the avatars, an app's mark,
// and what a browser installs it as an app with (its manifest, its icons) -- each where the page's build puts it beside
// the page (the front end's: frontend/packages/vendor, frontend/packages/ui/avatars, frontend/compositor/public).
//
//   /, /index.html           the page: static/index.html, the vendored scripts inside it (VENDOR, TERMINAL); not
//                            built, a page saying how
//   /assets/<name>           what the page's build made, kept by the browser for good (named by their content)
//   /vendor/<name>           a vendored script or stylesheet the page has inside it, on its own (the page in
//                            development)
//   /manifest.webmanifest    the page as an app; /icons/<name> its icons (APP_ICONS, Safari's TOUCH_ICON)
//   /avatars/<kind>/<name>.svg   an avatar's picture; ?bare=1 without its circle; ?frame=hexagon in a hexagon in its
//                            circle's place (a coordinator agent's, as the page draws one); its scripts never run
//   /apps/mark/<name>.svg    an app's mark (its manifest's `mark`): the badge on an agent it started
import fs from "node:fs";
import path from "node:path";
import type { Built } from "../../shared/build_paths.ts";
import type { InstalledApps } from "../../interfaces/installer.ts";
import { dumps, notFound, send, type Res } from "../../shared/http_answers.ts";
import type { Router } from "./router.ts";

export const COMMAND = "node build.mjs";
export const ASSET_TYPES: Record<string, string> = {
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".map": "application/json",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".woff2": "font/woff2",
};
const VENDOR = ["marked.min.js", "purify.min.js"];
const TERMINAL = ["xterm.js", "addon-fit.js", "addon-webgl.js", "xterm.css"];
const APP_ICONS = [
  "lighthouse-192.png",
  "lighthouse-512.png",
  "lighthouse-maskable-192.png",
  "lighthouse-maskable-512.png",
];
const TOUCH_ICON = "apple-touch-icon.png";
const AVATAR_NAME = /^[a-z0-9_-]+\/[a-z0-9_-]+$/;
const CIRCLE = /<circle cx="32" cy="32" r="32"[^>]*\/>/;
const FILL = /\sfill="([^"]*)"/;
/** The hexagon a coordinator agent's avatar is drawn in, in its circle's place (`framed`): pointed at its top and foot,
 * centred where the circle is, its corners on the circle (rounded by an edge of its own fill), framed by a darker line
 * of its hue -- so the character drawn on the circle sits on it as it did, and it reads as a hexagon at a list's size.
 * The same as @lighthouse/ui's stage/model.ts `hexagonOf`, which frames a snapshot's pictures and draws the hexagon behind
 * a coordinator agent's character at work. */
export const HEXAGON = "M32 2L57.98 17V47L32 62L6.02 47V17Z";
/** The hexagon's markup, filled with `fill`. */
export const hexagonOf = (fill: string): string =>
  `<path d="${HEXAGON}" fill="${fill}" stroke="${fill}" stroke-width="4" stroke-linejoin="round"/>` +
  `<path d="${HEXAGON}" fill="none" stroke="#000" stroke-opacity=".16" stroke-width="2.4" stroke-linejoin="round"/>`;

function read(file: string): Buffer | null {
  try {
    return fs.statSync(file).isFile() ? fs.readFileSync(file) : null;
  } catch {
    return null;
  }
}

/** JavaScript to go inside a <script> of a page (server.py's `_in_script`): nothing in it ends that script early -- a
 * "</script" -- nor keeps the parser from ending it where it ends -- a "<!--", then a "<script" -- each written as
 * JavaScript reads the same characters. */
export function inScript(code: string): string {
  return code.replace(/<\/script/g, "<\\/script").replace(/<(?=!--|script)/gi, "\\x3C");
}

/** The page (server.py's `page()`): its build's index.html, the vendored scripts and stylesheet in it. With
 * `snapshot` (`lighthouse --out`: overview/'s `snapshot`), its data inside it and all it needs in it -- no terminal's
 * scripts (it has none to draw), the Sidebar's panel to draw its list (`sideSnapshot`), the build's script and styles
 * (`inlined`) -- one file, opened with no server. Not built: a page saying how. */
export function page(at: Built, snapshot: Record<string, unknown> | null = null): string {
  let text: string;
  try {
    text = fs.readFileSync(at.index, "utf8");
  } catch {
    return (
      '<!doctype html><meta charset=utf-8><title>Lighthouse</title><p style="font: 14px system-ui; margin: 40px">' +
      `Lighthouse's page is not built here. In the repository, run <code>${COMMAND}</code>, then reload. ` +
      "(A Lighthouse wheel comes with it built.)</p>"
    );
  }
  const scripts: string[] = [];
  for (const name of snapshot === null ? [...VENDOR, ...TERMINAL] : VENDOR) {
    const code = fs.readFileSync(path.join(at.static, "vendor", name), "utf8");
    scripts.push(
      name.endsWith(".css")
        ? `<style>${code.replace(/<\/style/g, "<\\/style")}</style>`
        : `<script>${inScript(code)}</script>`,
    );
  }
  text = text.replace("<!--VENDOR-->", () => scripts.join("\n"));
  if (snapshot === null) return text;
  const side = sideSnapshot(at);
  const carried = side === null ? snapshot : { ...snapshot, side };
  const embedded = dumps(carried).replace(/</g, "\\u003c"); // never ends the script it sits in, nor keeps it from ending
  return inlined(
    at,
    text.replace("/*SNAPSHOT*/null", () => embedded),
  );
}

/** `--out FILE`: the page written to FILE with its data inside it (`page` of overview/'s `snapshot`), as the Python
 * server's __main__.py writes it -- the agent service asked as a client (connections/services/'s `openClient`: called
 * back for nothing,
 * a platform that runs on the home meanwhile left as it is), nothing written but the file -> the exit status. */
export async function writeOut(
  at: Built,
  out: string,
  o: {
    link: { openClient(): Promise<void>; close(): void };
    snapshot: () => Promise<Record<string, unknown>>;
    say: (line: string) => void;
  },
): Promise<number> {
  try {
    await o.link.openClient();
  } catch (err) {
    o.say(`lighthouse: ${(err as Error).message}`);
    return 1;
  }
  try {
    fs.writeFileSync(out, page(at, await o.snapshot()), "utf8");
  } finally {
    o.link.close();
  }
  console.log(`wrote ${path.resolve(out)}`);
  return 0;
}

const SOURCE_MAP = /\n\/\/# sourceMappingURL=\S+\s*$/;

/** The page with its build's script and styles in it, not fetched (server.py's `_inlined`). */
function inlined(at: Built, text: string): string {
  const asset = (name: string) => (read(path.join(at.static, "assets", name)) ?? Buffer.alloc(0)).toString("utf8");
  return text
    .replace(
      /<script type="module" crossorigin src="\/assets\/([\w.-]+)"><\/script>/g,
      (_, name: string) => `<script type="module">${inScript(asset(name).replace(SOURCE_MAP, "\n"))}</script>`,
    )
    .replace(
      /<link rel="stylesheet" crossorigin href="\/assets\/([\w.-]+)">/g,
      (_, name: string) => `<style>${asset(name).replace(/<\/style/g, "<\\/style")}</style>`,
    )
    .replace(/<link rel="modulepreload"[^>]*>/g, "");
}

/** The Sidebar's panel as a snapshot carries it (server.py's `side_snapshot`: apps/sidebar/panel's snapshot build,
 * dist/snapshot/ -- one script, the kit's fake lighthouse in it, and one stylesheet), for the snapshot's page to make the
 * list's frame of: {html: its page, its stylesheet inside it; script: its script, to go inside it as a module} -- or
 * null, not built (the snapshot then draws the page's own list). */
export function sideSnapshot(at: Built): { html: string; script: string } | null {
  const out = path.join(at.shipped, "sidebar", "panel", "dist", "snapshot");
  const html = read(path.join(out, "snapshot.html"));
  if (html === null) return null;
  const asset = (name: string): string => {
    if (!/^[\w.-]+$/.test(name) || name.startsWith(".")) return "";
    return (read(path.join(out, "assets", name)) ?? Buffer.alloc(0)).toString("utf8");
  };
  const scripts: string[] = [];
  const text = html
    .toString("utf8")
    .replace(/\s*<script type="module" crossorigin src="\.\/assets\/([\w.-]+)"><\/script>/g, (_, name: string) => {
      scripts.push(inScript(asset(name).replace(SOURCE_MAP, "\n")));
      return "";
    })
    .replace(
      /<link rel="stylesheet" crossorigin href="\.\/assets\/([\w.-]+)">/g,
      (_, name: string) => `<style>${asset(name).replace(/<\/style/g, "<\\/style")}</style>`,
    )
    .replace(/<link rel="modulepreload"[^>]*>/g, "");
  return scripts.length === 1 ? { html: text, script: scripts[0] } : null;
}

/** An avatar's picture's file ("<kind>/<name>"), or null: no such picture (avatars.py's `path`). */
export function avatarFile(at: Built, name: string): string | null {
  if (!AVATAR_NAME.test(name || "")) return null;
  const file = path.join(at.static, "avatars", `${name}.svg`);
  return read(file) ? file : null;
}

/** The picture without the circle it is drawn on: its character alone. */
export function bare(svg: Buffer): Buffer {
  return Buffer.from(svg.toString("latin1").replace(CIRCLE, ""), "latin1");
}

/** The picture in `frame`: "hexagon", the circle it is drawn on made the hexagon (HEXAGON) of the circle's own hue; any
 * other, as it is. */
export function framed(svg: Buffer, frame: string): Buffer {
  if (frame !== "hexagon") return svg;
  return Buffer.from(
    svg.toString("latin1").replace(CIRCLE, (circle) => hexagonOf(FILL.exec(circle)?.[1] ?? "#000")),
    "latin1",
  );
}

/** The page's files' routes (module doc), on the router of the page's own origin. */
export function addPageFiles(router: Router, at: Built, apps: InstalledApps): void {
  router.add("GET", "/manifest.webmanifest", () => {
    const body = read(path.join(at.static, "manifest.webmanifest"));
    return body ? send(200, body, "application/manifest+json", "max-age=3600") : notFound();
  });
  router.add("GET", "/icons/{name}", (req) => {
    const name = req.params.name;
    if (!APP_ICONS.includes(name) && name !== TOUCH_ICON) return notFound();
    const body = read(path.join(at.static, "icons", name));
    return body ? send(200, body, "image/png", "max-age=3600") : notFound();
  });
  const thePage = (): Res => send(200, page(at), "text/html; charset=utf-8");
  router.add("GET", "/index.html", thePage);
  router.add("GET", "/", thePage);
  router.add("GET", "/assets/{name:path}", (req) => {
    const name = req.params.name;
    if (!/^[\w.-]+$/.test(name) || name.startsWith(".")) return notFound();
    const body = read(path.join(at.static, "assets", name));
    if (!body) return notFound();
    return send(
      200,
      body,
      ASSET_TYPES[path.extname(name)] ?? "application/octet-stream",
      "public, max-age=31536000, immutable",
    );
  });
  router.add("GET", "/vendor/{name}", (req) => {
    const name = req.params.name;
    if (![...VENDOR, ...TERMINAL].includes(name)) return notFound();
    const body = read(path.join(at.static, "vendor", name));
    return body ? send(200, body, ASSET_TYPES[path.extname(name)] ?? "text/plain") : notFound();
  });
  router.add("GET", "/avatars/{name:path}.svg", (req) => {
    const file = avatarFile(at, req.params.name);
    if (!file) return notFound();
    let body: Buffer = fs.readFileSync(file);
    if (req.query.bare) body = bare(body);
    else if (req.query.frame) body = framed(body, String(req.query.frame));
    return send(200, body, "image/svg+xml", "max-age=3600", {
      "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'",
    });
  });
  router.add("GET", "/apps/mark/{name}.svg", (req) => {
    const m = apps.found().apps.get(req.params.name);
    if (!m || !m.mark || !m.folder) return notFound();
    const body = read(path.join(m.folder, m.mark));
    if (!body) return notFound();
    return {
      status: 200,
      headers: {
        "content-type": "image/svg+xml",
        "cache-control": "max-age=300",
        "content-security-policy": "script-src 'none'",
      },
      body,
    };
  });
}
