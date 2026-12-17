// LINKS clicked in an actor's pane -- in a message, in its terminal. A link to a web page opened in the app that takes the
// open-url intent (lighthouse_interface's INTENTS: the first whose manifest [[handles]] it), in that actor's task: the
// instance attached to the actor -- the one whose panel shows, if several are; with none, a new one in the actor's
// folder, put in its task (an actor alone made a task with it: task_links.py), told the link. Its panel shown above,
// selected; the actor's task entered first, if another is shown. (29.6) A web page is never the system's browser's
// while an app here takes open-url: a click with a key held (⌘, Ctrl, Shift, ⌥) is opened so too, and where there is no
// actor's task to give the app -- a coordinator agent's pane, an actor not known here yet, a pane of no actor -- in one
// of no agent's (linkLoose: one shown, else the group's of no task, else a new one in no task), where the reader's
// choice for the app says, as a link to something in an app opens (shownHanded); a page the desktop
// app is asked to open away from this page -- a popup, a navigation: a live HTML block's link, an app panel's link to a
// tab of its own, a middle click -- handed here (its preload's onOpenUrl: webPageAsked) and opened as a click on it in
// the pane its frame is in, else in one of no agent's. Left as they were, the browser's own to open: a link to this
// platform or to no web page (mailto:, file:), a click with another button, Google's OAuth consent (link-rules.ts's
// googleConsent: an app's sign-in to Google, finished on its backend's machine, in the user's Google session), and any
// link when no app installed takes open-url. A link to something in an app (ag://) or to a file opened in the app there
// (openAppLink, openFileLink); a link to an actor (ag://actors/<id>) shows that actor (openActorLink); a link to a folder
// of the list (ag://platform/folder/<path>) shows that folder in the list (openFolderLink).
// WHERE AN APP'S PANEL OPENS for a link (step 29.4: `linksOpen`, the reader's choice for the app, Settings' Apps page):
// shown in this window already (or kept for one of its tabs), there; another window of the desktop app's showing or
// holding it, that window in front, handed the link there; else "window", in a window of its own (only in the desktop
// app: in a browser, as "here"), handed the link there; "tab", as a click on its row shows it -- its task's tab, else a
// tab of its own; "here", above what is shown (or, of another task, that task shown).
import { actorId, folderPath, isAgentsLink, PLATFORM } from "@lighthouse/protocol";
import { listViews, type TreeFolder } from "@lighthouse/ui/home/list";
import { lighthouse } from "../../core/features";
import { key } from "../../core/model/keys";
import { paneNote } from "./heads";
import { frames, snap, state, gathererNamed } from "./common";
import { googleConsent, webLink } from "./link-rules";
import { openRemoteLinkApp, requireReachableLinkInstance, writtenLinkInstance } from "./link-destination";
import { selectAppPane, selectedTask, taskKey } from "./open";
import { instOf, showAppPanel } from "./app-panels";
import { cwdOf } from "@lighthouse/ui/start-rules";
import { executorOf, LOCAL, machineTrouble } from "@lighthouse/ui/home/executors";
import { peerFilesOn, peerLaunch } from "@lighthouse/ui/home/instances";
import { isExecutor } from "./agent-own";
import { SETTINGS, showSettings } from "./settings-page";
import { canOpenWindows, hasHere, openAppInWindow, viaWindows } from "./windows";
import type { Hand } from "../../core/model/layout-window";
import { openOverlayAt } from "./slots";
import { openAgentDraft } from "./new-tab";
import { foldersToOpen } from "./shown";
import type { Actor, AppManifest, AppPanel, Gatherer, Instance, Pane } from "./types";
import * as H from "./home";
import * as I from "./items";
import * as paneView from "./pane-view";
import * as pageData from "./page-data";
import * as appHost from "../apps/host";
import * as appLinks from "../apps/links";

const LINK_INTENT = "open-url"; // what an app takes a web page by
const linkOpening = new Map<string, Promise<unknown>>(), // per actor: its links, opened one after another; the instance
  linkMade = new Map<string, string>(); // a link made it (attachedTo's read may be a second old)
const appLink = (href: string) => appLinks.isAppHref(href);
const fileLink = (href: string) => !!appLinks.filePath(href); // a file's path (openFileLink)

/** (29.4) Where a link to something in an app opens: a new window, a screen tab, here (module doc). */
export type LinksOpen = "window" | "tab" | "here";

export async function openDockAction(group: string, name: string, label: string): Promise<void> {
  await appHost.loaded();
  const app = appHost.named(name);
  const action = app?.dock_actions?.find((item) => item.label === label);
  if (!app || app.failed || app.first_party || !action) throw new Error("That Dock action is no longer available");
  if (!gathererNamed(group)) throw new Error("That group is no longer available");
  const href = "ag://" + app.name + "/" + action.path + (action.new ? "?new=1" : "");
  const where = action.where === "window" && !canOpenWindows() ? "tab" : action.where;
  await openAppLink(group, null, href, {}, where);
}
/** Where a link to something in `app` opens: the reader's choice, as the platform lists it -- else (a platform older
 * than 29.4) its default: a new window for an app every agent of the group uses, else here. */
export const linksOpen = (app: AppManifest): LinksOpen =>
  app.links_open === "window" || app.links_open === "tab" || app.links_open === "here"
    ? app.links_open
    : app.access === "group"
      ? "window"
      : "here";
/** Instance `inst` of group `g`, shown nowhere here, opened elsewhere as `where` says, handed `hand` there
 * (none: shown as it is):
 * another window that shows or holds it, in front; else, "window", in a window of its own -> whether it was (nothing
 * more to do here). This window having it already (a tab's): never. */
async function openedElsewhere(g: string, inst: Instance, hand: Hand | null, where: LinksOpen): Promise<boolean> {
  const item = H.appItem(inst.id);
  if (hasHere(g, item)) return false;
  if (await viaWindows(taskKey(g, item), null, item, hand)) return true;
  return where === "window" && canOpenWindows() && (await openAppInWindow(g, inst, hand));
}

/** Whether the page takes a click on a link to `href` shown with the actor of pane `p` (the one clicked in; this page's
 * own, by default). A link to something in an app (ag://, openAppLink), or to a file -- file://, or a path in what an
 * agent wrote (`path`: one Chat drew from its words, @lighthouse/ui's md.ts's data-path; not one of the platform's own, as
 * /api/image?…): openFileLink -- always, whatever key is held: never the browser's to open. */
export function linkClicked(href: string, ev: MouseEvent | null, path = false, p: Pane | null = null): boolean {
  const pane = p || paneView.paneAt(ev?.target as Node | null | undefined) || frames.here,
    sel = pane.g && pane.c ? [pane.g, pane.c] : [];
  if (appLink(href) || (fileLink(href) && (path || /^file:/i.test(String(href).trim())))) {
    if (ev && ev.button) return true; // another button: nothing opened (nor by the browser)
    openLink(sel[0] || state.home?.gatherers[0]?.name || "", sel[1] || null, String(href).trim());
    return true;
  }
  const url = webLink(href, location.href);
  if (!url || (ev && ev.button) || snap()) return false; // (29.6: a key held too)
  return openLink(sel[0] || "", sel[1] || null, url);
}
/** (29.6) `url`, a web page the desktop app was asked to open away from this page (module doc): opened as a click on it
 * in the pane whose frame has the focus -- the one it came from -- else in one of no agent's, of the group of the app's
 * panel it came from (else of the pane in focus) -> whether an app here takes it (false: the desktop app opens it in the
 * system's browser, as before). */
function webPageAsked(url: string): boolean {
  if (!webLink(url, location.href) || snap() || !appHost.handlers(LINK_INTENT).length) return false;
  const at = document.activeElement,
    pane = paneView.paneAt(at);
  if (pane?.g) return openLink(pane.g, pane.c || null, url);
  const panel = at ? frames.apps.find((q) => q.node.contains(at)) : undefined;
  return openLink(panel?.instance.gatherer || frames.here.g || "", null, url);
}
/** `url` opened for actor `c` of `gname`, if an app that takes web pages can be given it: false, nothing done (a link to
 * something in an app: opened there; a file's path: in an app that shows files). */
function openLink(gname: string, c: string | null, url: string): boolean {
  if (appLink(url)) {
    openAppLink(gname, c, url, {}, null, true).catch((e: Error) => paneNote(e.message));
    return true;
  }
  if (fileLink(url)) {
    openFileLink(gname, c, url).catch((e: Error) => paneNote(e.message));
    return true;
  }
  const g = gathererNamed(gname);
  const a = g && c ? H.actorOf(g, c) : null;
  const app = appHost.handlers(LINK_INTENT)[0];
  if (!app || googleConsent(url)) return false; // (29.6: Google's OAuth consent, the system's browser's: link-rules.ts)
  // (29.6) no actor's task to give the app: in one of no agent's, never the system's browser
  const loose = !g || !a || H.isCoordinator(a);
  const into = g?.name || state.home?.gatherers[0]?.name || "";
  const k = loose ? key(into, "") : key(gname, (a as Actor).channel);
  const next = (linkOpening.get(k) || Promise.resolve())
    .then(() => {
      if (a?.instance) {
        const target = new URLSearchParams({ url });
        return openAppLink(into, a.channel, `ag://${app.name}/?${target}`);
      }
      return loose ? linkLoose(into, app, url) : linkInApp(g as Gatherer, a as Actor, app, url);
    })
    .catch((e: Error) => paneNote(`${app.label}: ${e.message}`));
  linkOpening.set(k, next);
  return true;
}
/** (29.6) Web page `url` opened where there is no actor's task to give the app (module doc): in a `app` of group
 * `gname`'s -- one whose panel is shown, else one of no task (a link opened before, its panel closed since), else a new
 * one, in no task, no agent attached -- shown where the reader's choice for the app says (shownHanded). */
async function linkLoose(gname: string, app: AppManifest, url: string): Promise<void> {
  if (!gname) throw new Error("no group here to open it in");
  const there = frames.apps.find((q) => !q.held && q.app.name === app.name && q.instance.gatherer === gname);
  let inst: Instance | null = there?.instance || null;
  if (!inst) {
    await H.readApps(gname, true);
    inst = instOf(H.gathererApps(gname).find((o) => o.app.name === app.name && H.appTaskOf(o.id) === null));
  }
  const fresh = !inst;
  inst ||= await appHost.open(app.name, gname, null);
  await shownHanded(gname, app, inst, fresh, linksOpen(app), { intent: LINK_INTENT, data: { url } }, false);
}
async function linkInApp(g: Gatherer, a: Actor, app: AppManifest, url: string): Promise<void> {
  const where = linksOpen(app);
  if (where !== "window") await I.showItemsTask(g, a.channel);
  const k = key(g.name, a.channel),
    made = linkMade.get(k);
  const had = (await appHost.attachedTo(g.name, a.channel)).filter((i) => i.app === app.name);
  const shown = (id: string | undefined) => frames.apps.find((p) => !p.held && p.instance.id === id);
  let inst: Instance | null = had.find((i) => shown(i.id)) || (made && shown(made)?.instance) || had[0] || null;
  if (!inst) {
    const was = selectedTask();
    inst = await appHost.open(app.name, g.name, cwdOf(a) || null, a.channel);
    linkMade.set(k, inst.id);
    await H.readApps(g.name, true); // the task it made, as the server has it now
    I.retask(was);
  }
  // (29.4) its panel shown nowhere here: another window's, or (the reader's choice) a window of its own
  if (!shown(inst.id) && (await openedElsewhere(g.name, inst, { intent: LINK_INTENT, data: { url } }, where))) return;
  if (where === "window") await I.showItemsTask(g, a.channel); // (in a browser, or this window has it: here)
  const p = showAppPanel(app, inst);
  selectAppPane(p);
  p?.panel.intent(LINK_INTENT, { url }); // held by the panel's host until a new panel has connected
}

/** `href` -- a link to something in an app (`ag://`) -- opened as a click on it in the pane in focus opens it: what a
 * command's answer names (features/contributions/points.ts). Not opened: said. */
export function openLinkHere(href: string): void {
  const p = frames.here;
  openAppLink(p.g || state.home?.gatherers[0]?.name || "", p.g ? p.c || null : null, href).catch((e: Error) =>
    paneNote(e.message),
  );
}

// A LINK TO SOMETHING IN AN APP (`ag://<app>/<path>[?instance=<id>][#<part>]`, lighthouse_interface's links.py) -- clicked
// in an actor's pane (`c`, the actor whose message it is in), or opened by a panel (its lighthouse.ui.link; `from`: its
// instance's folder and item) -- opened in the app: its panel shown, selected, and handed the link (its `link` handler:
// its lighthouse.links.onOpen), which takes it there. An empty path shows the app's panel. `new=1` asks to open an
// instance under the app's own instance policy. An optional `url` uses its open-url intent, instead of a link path.
// A LINK AN AGENT WROTE (`written`: one clicked in its pane, openLink's) opens only where it says: the instance it names,
// or (`new=1&machine=<name>`) a new one on that machine -- link-destination.ts's writtenLinkInstance. One that says
// neither, or a new one with no machine, opens nothing, saying why: none of the steps below is tried for it.
// THE INSTANCE (any other link: a panel's, a Dock action's, a command's answer's, a file's path), the first of:
//   1. the one the link names, if it is still open in the gatherer;
//   2. for an actor's link, one of its task's (one attached to it: the one whose panel shows, of several);
//   3. one whose panel is shown;
//   4. one open in the gatherer -- one that opens here (in no task, or in this one) before one of another task, and of
//      those one on the actor's folder (the panel's) first;
//   5. open for the gatherer and folder, under the app's instance policy. `new=1` goes straight to this step.
// WHERE: its panel shown, it is selected there; else, an instance of another task, that task shown as a click on the
// app's row shows it (the list's selectApp) -- as a notification of the app's is opened; else its panel opened above what
// is shown. A click calls no tool and attaches no agent: the user only looks. What can't be opened: an error saying why.
// AN APP OF THE OVERLAY (its manifest's [panel] slot: one instance, the home's own): the overlay opened on it, its panel
// handed the link (slots.ts's openOverlayAt) -- whatever the group, as Settings' own tab is.
// ON A MACHINE (`from.machine`: a file's link, openFileLink's -- the machine the agent's files are on): 2-4 only an
// instance on that machine ("local": this one), 5 one opened there at `from.folder` (refused, saying so, where the app
// isn't placed on it).
export async function openAppLink(
  gname: string,
  c: string | null,
  href: string,
  from: { folder?: string | null; item?: string; machine?: string | null } = {},
  how: LinksOpen | null = null,
  written = false,
): Promise<void> {
  const h = appLinks.parseHref(href);
  if (!h) throw new Error(`Not a link to anything in an app: ${href}`);
  const query = new URL(h.href).searchParams;
  if (isAgentsLink(h.app)) {
    if (h.path === "new" && !h.instance && !h.part) return openAgentDraft(query.get("prompt") ?? "");
    return openActorLink(href);
  }
  if (h.app === PLATFORM) return openFolderLink(gname, href);
  const app = appHost.named(h.app);
  if (!app || app.failed) throw new Error(`No app called ${h.app} here, to open ${href}`);
  const make = query.get("new") === "1";
  if (make && h.instance) throw new Error(`${app.label}: choose a new instance or name an existing one`);
  const m = appLinks.matchPath(app.links, h.path);
  if (h.path && !m) throw new Error(`${app.label}: no such place to open (${h.path})`);
  const target = h.path ? null : query.get("url");
  const url = target === null ? null : webLink(target, location.href);
  if (target !== null && (!url || googleConsent(url) || !app.handles.some((h) => h.intent === LINK_INTENT)))
    throw new Error(`${app.label}: cannot open that web address`);
  if (app.slot && app.slot !== "panel" && (make || url))
    throw new Error(`${app.label}: its panel is managed by Lighthouse`);
  if (app.name === SETTINGS) return showSettings(href);
  const linked = m ? { href: h.href, path: h.path, part: h.part, values: m.values, form: m.form } : null;
  const isFile = m?.form === appLinks.FILE_FORM;
  const isFilePlace = isFile || m?.form === appLinks.FOLDER_FORM;
  const pinned = isFilePlace ? query.get("machine") || null : null;
  if (app.slot === "overlay") {
    if (!(await openOverlayAt(app.name, linked))) throw new Error(`${app.label} isn't here yet: it has not started`);
    return;
  }
  if ((app.slot && app.slot !== "panel") || !app.panel) throw new Error(`${app.label}: no app panel to open`);
  const g = gname ? gathererNamed(gname) : state.home?.gatherers[0];
  if (!g || snap()) return;
  gname = g.name;
  const a = c ? H.actorOf(g, c) : null;
  const here = a ? taskKey(gname, a.channel) : from.item ? taskKey(gname, from.item) : selectedTask();
  const localNew = !!a?.instance && app.remote_links === "local-new";
  const hand = url ? { intent: LINK_INTENT, data: { url } } : linked ? { intent: "link", data: linked } : null;
  const shown = (id: string) => frames.apps.find((q) => !q.held && q.instance.id === id);
  const elsewhere = (id: string) => H.appTaskOf(id) !== null && taskKey(gname, H.appItem(id)) !== here;
  if (written && a) {
    // (a link actor `a` wrote: the instance it names, or a new one on the machine it names -- nothing else tried)
    const path = linked && isFilePlace ? `/${linked.values.path.replace(/^\/+/, "")}` : null;
    if (path && /(?:^|\/)\.\.?(?:\/|$)/.test(path))
      throw new Error(`${app.label}: a link names its file by its whole path`);
    const at = path && !h.instance ? (isFile ? path.slice(0, path.lastIndexOf("/")) || "/" : path) : null;
    const machineSaid = query.get("machine");
    const { instance, fresh } = await writtenLinkInstance(app, gname, a, h.instance, make, machineSaid, at);
    // (an instance on another machine reads only the folder it was opened on -- underFolder's doc)
    if (path && h.instance && placeOf(instance) !== LOCAL && !underFolder(path, instance.folder))
      throw new Error(`${app.label}: that one (${h.instance}) does not include ${path}`);
    await shownHanded(gname, app, instance, fresh, how ?? linksOpen(app), hand, elsewhere(instance.id));
    return;
  }
  if (a?.instance && !localNew && !isFilePlace) {
    const { instance, fresh } = await openRemoteLinkApp(app, gname, a, h.instance, make, shown, elsewhere);
    await shownHanded(gname, app, instance, fresh, how ?? linksOpen(app), hand, elsewhere(instance.id));
    return;
  }
  let machine = pinned || (isFilePlace ? from.machine : null) || null;
  let folder = localNew ? (app.capabilities.docs ? "~" : null) : (a && cwdOf(a)) || from.folder || null;
  let fileTarget: string | null = null;
  if (linked && isFilePlace) {
    const path = linked.values.path;
    // Existing app links omit the leading slash. An explicit ./ or ../ is relative to the source.
    const relative = /^(?:\.\.?)(?:\/|$)/.test(path);
    let absolute = relative ? path : path.startsWith("/") ? path : `/${path}`;
    if (pinned) {
      if (relative) throw new Error(`${app.label}: a machine link needs an absolute path`);
      folder = isFile ? absolute.slice(0, absolute.lastIndexOf("/")) || "/" : absolute;
    } else if (from.machine) {
      folder = from.folder ?? null;
    } else if (a && (!h.instance || localNew)) {
      const at = filesAt(g, a);
      machine = at.machine;
      folder = at.folder;
      if (machine !== LOCAL || folder?.startsWith("~")) {
        [folder, absolute] = await wholeThere(g.name, a.channel, at, folder, absolute);
      }
    }
    if (!absolute.startsWith("/")) {
      if (!folder?.startsWith("/")) throw new Error(`${path}: from which folder isn't known`);
      absolute = appLinks.joinPath(folder, absolute);
    }
    if (absolute !== (path.startsWith("/") ? path : `/${path}`)) linked.values.path = absolute.slice(1);
    if (app.name === "files" && !h.instance) machine ??= LOCAL;
    if (localNew) {
      // The path identifies the file. Its parent (or the linked folder) roots the new pane.
      folder = isFile ? absolute.slice(0, absolute.lastIndexOf("/")) || "/" : absolute;
      if (peerLaunch(machine ?? undefined))
        throw new Error(`${app.label}: connect its file machine to this Lighthouse to open ${absolute}`);
    } else if (app.name === "files" && machine && machine !== LOCAL) {
      fileTarget = appLinks.joinPath("/", absolute);
      if (!underFolder(fileTarget, folder)) {
        folder = isFile ? fileTarget.slice(0, fileTarget.lastIndexOf("/")) || "/" : fileTarget;
      }
    }
  }
  if (isFilePlace && machine && H.CTX.home.machines?.some((m) => m.name === machine)) {
    const trouble = machineTrouble(H.CTX.home, machine);
    if (trouble) throw new Error(`${app.label}: ${machine} is ${trouble}`);
  }
  if (isFilePlace && peerLaunch(machine ?? undefined)) {
    // (another Lighthouse client of this server, on a machine this home doesn't reach: opened through it, while it runs)
    const peer = H.CTX.home.launch_instances?.find((x) => `lighthouse:${x.id}` === machine);
    if (!peer) throw new Error(`${app.label}: that Lighthouse is no longer a client of this server`);
    if (peer.up !== true)
      throw new Error(`${app.label}: ${peer.name} is ${peer.up === false ? "not running" : "connecting"}`);
  }
  const onMachine = (i: unknown) => !machine || placeOf(i as Instance | null) === machine;
  const fits = (i: unknown, root: string | null) => onMachine(i) && (!fileTarget || underFolder(fileTarget, root));
  let inst: Instance | null = null;
  if (h.instance && !localNew) {
    inst = await appHost.instanceOf(app.name, gname, h.instance);
    if (!inst) throw new Error(`${app.label}: that one (${h.instance}) is closed`);
    if (a?.instance) requireReachableLinkInstance(app, inst);
    if (!onMachine(inst)) throw new Error(`${app.label}: that instance is on a different machine than ${machine}`);
    if (!fits(inst, inst.folder)) throw new Error(`${app.label}: that instance does not include ${fileTarget}`);
  }
  if (!inst && !make && !localNew && a) {
    const had = (await appHost.attachedTo(gname, a.channel)).filter((i) => i.app === app.name && fits(i, i.folder));
    inst = had.find((i) => shown(i.id)) || had[0] || null;
  }
  if (!inst && !make && !localNew) {
    const p = frames.apps.find(
      (q) => !q.held && q.app.name === app.name && q.instance.gatherer === gname && fits(q.instance, q.instance.folder),
    );
    if (p) inst = p.instance;
  }
  if (!inst && !make && !localNew) {
    await H.readApps(gname);
    const open = H.gathererApps(gname).filter((o) => o.app.name === app.name && fits(o.inst, o.folder));
    const onFolder = (list: typeof open) => (folder && list.find((o) => o.folder === folder)) || list[0];
    const o = onFolder(open.filter((x) => !elsewhere(x.id))) || onFolder(open.filter((x) => elsewhere(x.id)));
    if (o) inst = instOf(o);
  }
  let fresh = false;
  if (!inst) {
    inst = await appHost.open(app.name, gname, folder, null, false, machine);
    fresh = true;
  }
  await shownHanded(gname, app, inst, fresh, how ?? linksOpen(app), hand, elsewhere(inst.id));
}
/** Remote file reads are limited to the folder the app instance was opened on. */
function underFolder(path: string, folder: string | null): boolean {
  if (!folder?.startsWith("/")) return false;
  const root = appLinks.joinPath("/", folder);
  return path === root || path.startsWith(root === "/" ? root : root + "/");
}

/** Instance `inst` of `app` (of group `gname`; `fresh`, just opened) shown where `where` -- the reader's choice for the
 * app (29.4) -- says, and handed `hand` (none: shown as it is): its panel here, selected there; else another window's,
 * or "window", there (openedElsewhere); else -- of another task (`elsewhere`), or "tab" -- as a click on its row shows
 * it; else its panel above what is shown. */
async function shownHanded(
  gname: string,
  app: AppManifest,
  inst: Instance,
  fresh: boolean,
  where: LinksOpen,
  hand: Hand | null,
  elsewhere: boolean,
): Promise<void> {
  const id = inst.id;
  let made = fresh;
  let p: AppPanel | null = frames.apps.find((q) => !q.held && q.instance.id === id) || null;
  if (!p && (await openedElsewhere(gname, inst, hand, where))) {
    if (made) await H.readApps(gname, true); // (the list's rows, the app now open)
    return;
  }
  if (!p && (elsewhere || where === "tab")) {
    // another task's -- or, "tab", any (29.4) -- as a click on its row shows it: its task's tab, else one of its own
    let o = H.appInfo(gname, id);
    if (!o) {
      await H.readApps(gname, true);
      o = H.appInfo(gname, id);
    }
    if (!o) throw new Error(`${app.label}: closed`);
    await I.selectApp(gname, o);
    p = frames.apps.find((q) => q.instance.id === id) || null;
    if (!p) throw new Error(`${app.label}: not shown`);
  } else if (!p) {
    made = !frames.apps.some((q) => q.instance.id === id);
    p = showAppPanel(app, inst);
    selectAppPane(p);
  } else selectAppPane(p);
  // held by the panel's host until a panel just opened has connected
  if (hand) p?.panel.intent(hand.intent, hand.data);
  if (made) await H.readApps(gname, true); // the list's rows, the app now open
}

// A LINK TO AN ACTOR (`ag://actors/<id>`, @lighthouse/protocol's links.ts) -- clicked in a pane, or opened by a panel --
// the actor shown as a plain click on its row in the list shows it (items.ts's showItem: its task entered, its pane
// picked), whichever group it is of. Its id, or its first characters (8 at least) -- as the actors_* tools and `lighthouse
// actors` name it -- read as one actor's (actorsNamed); none such, the home read again first (one started a moment
// ago). A click sends nothing, attaches nothing and is no event: the user only looks. What can't be opened: an error
// saying why.
async function openActorLink(href: string): Promise<void> {
  const id = actorId(href);
  if (!id) throw new Error(`Not a link to an agent: ${href}`);
  if (snap()) return;
  let found = actorsNamed(id);
  if (!found.length) {
    await pageData.loadHome();
    found = actorsNamed(id);
  }
  if (!found.length) throw new Error(`No agent ${id} here`);
  if (found.length > 1) throw new Error(`${id} starts the ids of ${found.length} agents: the link needs more of it`);
  const [g, a] = found[0];
  await I.showItem(g, a.channel, {}, null);
}
// A LINK TO A FOLDER OF THE LIST (`ag://platform/folder/<path>`, @lighthouse/protocol's links.ts) -- clicked in a pane, or
// opened by a panel -- the folder shown in the list as a click on it shows it: opened, with the folders it is in, and
// brought into view (the Sidebar's openFollowed, told by layout.watch's `open_folders`: shown.ts's foldersToOpen). Its
// path read from the list's top, each name a folder's in the one before; none such, the home read again first (one made
// a moment ago). A closed one: the folders it is in opened, and said so -- it is listed with their closed ones. A click
// sends nothing, attaches nothing and is no event: the user only looks. What can't be opened: an error saying why.
async function openFolderLink(gname: string, href: string): Promise<void> {
  const names = folderPath(href);
  if (!names) throw new Error(`Not a link to a folder of the list: ${href}`);
  if (snap()) return;
  let f = folderAt(names);
  if (!f) {
    await pageData.loadHome();
    f = folderAt(names);
  }
  if (!f) throw new Error(`No folder ${names.join("/")} in the list`);
  foldersToOpen(gname || state.home?.gatherers[0]?.name || "", [f.id]);
  if (f.closed) paneNote(`${f.name} is closed: it is listed with the closed ones of the folder it is in`);
}
/** The folder at `names` -- its path from the list's top, each name a folder's in the one before -- as the home has
 * it; none such, null. */
export function folderAt(names: readonly string[]): TreeFolder | null {
  const folders = state.home ? listViews(state.home).tree.folders : [];
  let at: TreeFolder | null = null;
  for (const name of names) {
    const f = folders.find((x) => x.parent === (at ? at.id : null) && x.name === name);
    if (!f) return null;
    at = f;
  }
  return at;
}
/** The actors an id names, of every group, [its group's name, the actor]: the one whose id it is, else each whose id
 * starts with it (an actor's first characters, as an agent writes them). Case is not read; an actor listed in more than
 * one group counted once, in the first. */
export function actorsNamed(id: string): [string, Actor][] {
  const want = id.toLowerCase(),
    seen = new Set<string>(),
    exact: [string, Actor][] = [],
    starts: [string, Actor][] = [];
  for (const g of state.home?.gatherers || [])
    for (const a of g.agents as Actor[]) {
      const c = a.channel.toLowerCase();
      if (seen.has(c)) continue;
      seen.add(c);
      if (c === want) exact.push([g.name, a]);
      else if (c.startsWith(want)) starts.push([g.name, a]);
    }
  return exact.length ? exact : starts;
}
/** Where an agent's files are, as this page opens an app on them: a machine (`local`, one of the home's, or another
 * Lighthouse client of this server, `lighthouse:<id>`: peerFilesOn) and the executor's folder there. `owned`: the executor
 * is one another Lighthouse client opened (its `elsewhere`), whose answers name its own machine "local". */
interface FilesAt {
  machine: string;
  folder: string | null;
  owned: boolean;
}
/** Agent `a`'s files (openFileLink's doc): its executor's machine and folder (executorOf) -- unless it runs on another
 * Lighthouse client of this server (step 43: its `instance`, or an executor that client opened), whose "local" is its own
 * machine, never this one's: that client's machine then (peerFilesOn), the folder as it has it. Refused, saying so,
 * where that client is no longer one of this server's. */
function filesAt(g: Gatherer, a: Actor): FilesAt {
  const x = executorOf(H.CTX, g.name, a, isExecutor);
  const owner = x.id ? H.CTX.home.instances?.[x.id]?.elsewhere?.name : a.instance?.name;
  if (!owner) return { machine: x.machine, folder: x.folder, owned: false };
  const on = peerFilesOn(H.CTX.home, owner);
  if (!on) throw new Error(`Its files are on ${owner}, which is no longer a Lighthouse client of this server`);
  return { machine: on, folder: x.folder, owned: !!x.id };
}
/** The machine instance `i` runs on, as filesAt names machines: another Lighthouse client's (its `elsewhere`, here or as
 * the home lists it), that client's (peerFilesOn); else its `machine`, none the home's (`local`). */
function placeOf(i: Instance | null): string {
  const there = i?.elsewhere?.name;
  const owner = there ?? (i?.id ? H.CTX.home.instances?.[i.id]?.elsewhere?.name : undefined);
  if (owner) return peerFilesOn(H.CTX.home, owner) ?? `lighthouse:${owner}`;
  return i?.machine || LOCAL;
}

/** A FILE'S PATH an agent wrote (features/apps/links.ts's `file`: `[parser.py](src/parser.py#L12)`, file:///…, a path its
 * terminal marks as a link, a picture or a path Chat drew from its machine) opened as a link to it (openAppLink) in an
 * app that shows files -- one whose [[links]] take `file/<path...>` (FILE_FORM): the one whose FILE_FORM says `paths`
 * (the app files open in, as its manifest says), else of several, one the actor has open, else the first installed --
 * ON THE MACHINE THE AGENT'S FILES ARE ON: its executor's (@lighthouse/ui's executorOf: its own window, else its task's,
 * else the Local one at its folder), a relative path from that executor's folder (a panel's: its instance's). None
 * installed: an error saying so. */
async function openFileLink(gname: string, c: string | null, href: string, from: { folder?: string | null } = {}) {
  const f = appLinks.filePath(href);
  if (!f) throw new Error(`Not a file's path: ${href}`);
  const g = gathererNamed(gname);
  if (!g || snap()) return;
  const a = c ? H.actorOf(g, c) : null;
  const executor = a ? filesAt(g, a) : null;
  let path = f.path,
    folder = executor?.folder ?? null;
  if (a && executor && (executor.machine !== LOCAL || folder?.startsWith("~"))) {
    // on another machine, or a folder from its user's home: its folder and the path made whole as its executor makes
    // them, there (agents.paths) -- what the app opened there is given, never a `~` or a relative path
    [folder, path] = await wholeThere(g.name, a.channel, executor, folder, path);
  }
  if (!path.startsWith("/")) {
    const base = folder || (a && cwdOf(a)) || from.folder;
    if (!base) throw new Error(`${path}: from which folder isn't known`);
    path = appLinks.joinPath(base, path);
  }
  const FORM = appLinks.FILE_FORM;
  const takers = appHost.found().filter((x) => !x.failed && (x.links || []).some((l) => l.form === FORM));
  if (!takers.length) throw new Error(`No app here opens files, to open ${path}`);
  const plain = takers.find((x) => (x.links || []).some((l) => l.form === FORM && l.paths));
  let app = plain || takers[0];
  if (!plain && takers.length > 1 && a) {
    const had = await appHost.attachedTo(gname, a.channel);
    app = takers.find((x) => had.some((i) => i.app === x.name)) || app;
  }
  const there = executor ? { folder, machine: executor.machine } : {};
  await openAppLink(gname, c, appLinks.fileHref(app.name, path, f.line), { ...from, ...there });
}

/** The executor's folder and `path` as the agent's machine makes them whole (agents.paths of "." and the path: `~`
 * its user's home there, a relative path from that folder) -> [folder, path]; each kept as it was where the answer is
 * another machine's, or says nothing of it. An executor another Lighthouse client opened (`owned`, filesAt) is asked
 * through its owner, which names its own machine "local". */
async function wholeThere(
  group: string,
  channel: string,
  at: FilesAt,
  folder: string | null,
  path: string,
): Promise<[string | null, string]> {
  type Paths = { machine?: string; paths?: { path?: string; type?: string | null }[] };
  const asked = lighthouse.system.agents.paths(channel, [".", path], { group }) as unknown as Promise<Paths>;
  // (an executor another Lighthouse client holds, asked through it: where it can't answer, the folder and path as given)
  const got = at.owned ? await asked.catch((): Paths => ({})) : await asked;
  if (got.machine !== (at.owned ? LOCAL : at.machine)) return [folder, path];
  const [here, file] = got.paths || [];
  return [here?.type === "folder" && here.path ? here.path : folder, file?.path?.startsWith("/") ? file.path : path];
}

/** Links clicked in the panes opened so from now on -- and (29.6) web pages the desktop app is asked to open away from
 * this page, handed here: once, as the page starts. */
export function startLinks(): void {
  const d = (window as { agApp?: { onOpenUrl?: (cb: (url: string) => boolean) => void } }).agApp;
  d?.onOpenUrl?.(webPageAsked);
  document.addEventListener(
    "click",
    (ev) => {
      const a = ev.target instanceof Element ? ev.target.closest("a[href]") : null;
      if (!a || a.hasAttribute("download") || ev.defaultPrevented || !a.closest("#panes > .pane")) return;
      if (!linkClicked(a.getAttribute("href") || "", ev, a.hasAttribute("data-path"))) return;
      ev.preventDefault();
      ev.stopPropagation(); // a link's click: not also its message's
    },
    true,
  );
}
