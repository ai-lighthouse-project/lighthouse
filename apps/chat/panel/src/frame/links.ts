// LINKS clicked in the pane -- in a message, among a turn's files, in a terminal: what the page's own link routing takes
// (the compositor's features/layout/pane-links.ts) handed to it, as the panel's ui.link: a link to something in an app
// (`ag://<app>/...`), a file's path (one the agent wrote, data-path: an absolute one as a file:// URL, a relative one as
// written -- the page opens it from the agent's executor's folder, on that executor's machine, in an app that shows
// files), a web page (29.6: whatever key is held -- in a Browser of the actor's task, else one of no agent's; a tab of
// its own only where no app takes web pages). Any other click on a link is the browser's. And how a message's pictures of files and its paths are read, from the agent's machine (startFiles:
// @lighthouse/ui's file-refs.ts, through the platform's agents.paths and agents.image_file).
import { setAgentFiles, type PathSeen } from "@lighthouse/ui/file-refs";
import { lighthouse } from "../core/features";
import { allPanes, paneAt } from "./pane";
import { say } from "./shim";

const SCHEME = /^[a-z][a-z0-9+.-]*:/i;

/** A file's path as a file:// URL; a relative one as written (the page's to open from the agent's executor's folder, on
 * its machine); null, not a file's path. */
function fileUrl(href: string): string | null {
  const text = href.trim();
  if (/^file:/i.test(text)) return text;
  if (SCHEME.test(text) || /^(?:\/\/|[#?~])/.test(text)) return null;
  if (!text.startsWith("/")) return text;
  const hash = text.indexOf("#"),
    bare = hash < 0 ? text : text.slice(0, hash),
    part = hash < 0 ? "" : text.slice(hash);
  return `file://${encodeURI(bare.split("?")[0])}${part}`;
}

/** A link to `href` clicked (`path`: one marked as a file's path): handed to the page if it takes it -- true, the click
 * taken. (The page knows which pane: Chat's frame is one pane's.) */
export function linkOpened(href: string, ev: MouseEvent | null, path = false): boolean {
  const text = String(href || "").trim();
  if (!text || (ev && ev.button)) return false;
  let to: string | null = null;
  if (/^ag:\/\//i.test(text)) to = text;
  else if (path || /^file:/i.test(text)) to = fileUrl(text);
  else if (/^https?:\/\//i.test(text)) to = text; // (29.6: a key held too -- never the system's browser)
  if (!to) return false;
  lighthouse.ui.link(to).catch((e: Error) => say(e.message));
  return true;
}

/** How a message's pictures of files and its paths are read from now: for the agent of the pane a box is in, on its
 * machine (module doc). */
export function startFiles(): void {
  setAgentFiles({
    agentOf: (node) => {
      const p = paneAt(node) || (allPanes().length === 1 && node.isConnected ? allPanes()[0] : null);
      return p && p.g && p.c ? { group: p.g, channel: p.c } : null;
    },
    paths: async (a, paths) =>
      ((await lighthouse.system.agents.paths(a.channel, paths, { group: a.group })).paths as unknown as PathSeen[]) ||
      [],
    image: async (a, path) => {
      const got = (await lighthouse.system.agents.imageFile(a.channel, path, { group: a.group })) as unknown as {
        type: string;
        data: Uint8Array;
        path?: string;
      };
      return { type: got.type, data: got.data, path: got.path };
    },
  });
}

/** Links clicked in the pane handed so, from now on. */
export function start(): void {
  document.addEventListener(
    "click",
    (ev) => {
      const a = ev.target instanceof Element ? ev.target.closest("a[href]") : null;
      if (!a || a.hasAttribute("download") || ev.defaultPrevented) return;
      if (!linkOpened(a.getAttribute("href") || "", ev, a.hasAttribute("data-path"))) return;
      ev.preventDefault();
      ev.stopPropagation(); // a link's click: not also its message's
    },
    true,
  );
}
