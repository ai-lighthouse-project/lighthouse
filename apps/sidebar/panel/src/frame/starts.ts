// THE START PIECES, in the Sidebar's frame (the page's were features/layout/starts.ts, StartBoxes.tsx and new-form.ts,
// for its own list): the agent menus on a folder and the Agents heading -- a new agent, on the harness its line picks and
// (34b) the Lighthouse instances its "…" form picks to run, and run its commands, on (list/AgentLine.tsx), and the app menus --
// the hover card's "+ actor", the list head's "+" for an actor on its own, the list's form for a new actor
// under a folder's line, and what starts each (agents.create -- with the instances picked: its run, and its own
// executor, there from its start --, apps.start, apps.open). Worked out from the
// home by @lighthouse/ui/start-rules, as the Launcher's are: the harnesses that run here, the directory a group's new actor
// starts in (its latest active actor's), the apps offered and which open with an agent of their own, the folders a box
// offers a click away. What is started is shown as a click on its row shows it (layout.show: in a tab of its own, its
// message box given the keys), and where it started kept as this browser's start pick (layout.set_start: the page's,
// kept for every start box of it -- a new tab's Launcher starts from it too). A box that asks first (a directory, an
// app's folder) is a popup of the Sidebar's (list/start-popup.ts); a menu one of its own (list/menu-popup.ts) -- one at
// a time, so a box opened from a menu's item takes the menu's place. From the hover card (its page's press), each hangs
// where the card did, the card gone as it opens.
import { tildePath } from "@lighthouse/ui/highlight";
import {
  createArgs,
  linePicker,
  peerBrowse,
  pickedStart,
  pickedWhere,
  startDir,
  whereOf,
  whereWords,
  type StartWhere,
} from "./start-where";
import {
  APP_START,
  byLabel,
  everyActor,
  folderPicks,
  foldersOf,
  noHarness as noHarnessIn,
  opensWithAgent,
  startCwd,
  startable as startableIn,
  tooledOf as tooledIn,
  usesAppAgentDefaults,
  type StartGroup,
} from "@lighthouse/ui/start-rules";
import { aimStart, fileStarted, fileStartedTask, startIn } from "../list/folders";
import { ALONE_APP_NEW, ALONE_NEW } from "../list/Head";
import type { MenuItem, StartMenu, StartSection } from "../list/host";
import { L, snap } from "../list/link";
import { CTX, renderAgents, titleOf } from "../list/list";
import { startOf } from "../list/folder-groups";
import { aloneUnder } from "../list/group-moves";
import { appInfo, readApps } from "../list/apps";
import { buttonOf, focusBack, htmlOf, menuWire, openMenu, type HungFrom } from "../list/menu-popup";
import { listMode, setListMode } from "../list/modes";
import { closeBox, openBox, popOpen, rowPop } from "../list/start-popup";
import { selectApp } from "../list/task-acts";
import type { AppManifest, Folder, Gatherer } from "../list/types";
import type { AgentPicked, ExecutorBoxSaid, StartBoxSaid } from "../list/card-wire";
import { el } from "../page/dom";
import { harnessBadge, harnessName } from "../page/harness";
import { ICONS, strokeIcon } from "../page/icons";
import { state } from "../page/state";
import { agentItems, choices, crewItems, nextFace, pickedOr, type StartAt } from "./agent-line";
import { crewLines, inGroupLine, placeKept } from "./start-in-group";
import { peerLaunch } from "@lighthouse/ui/home/instances";
import { folderOn, machinePicks, onMachine, onWords, type AppOpening } from "./app-machines";
import { appMarkImg, appNamed, appsFound } from "./apps";
import { lighthouse } from "./features";
import { appsOnlyKey } from "./shown";
import { browseFor, browseFrom } from "./browse";
import type { Adding, PopWhat, StartBox } from "./start-types";

export { agentItems, crewItems, nextFace, rowPop };

const said = (e: unknown): string => String((e as Error)?.message || e);
const say = (text: string) => void lighthouse.system.notify.say(text).catch(() => {});
const sys = () => lighthouse.system;
const home = () => state.home as unknown as Parameters<typeof startableIn>[0];
const homeDir = () => state.home?.home_dir;
const icon = (name: string, size: number) => strokeIcon(ICONS[name] || name, size);

/** The harnesses a new actor can run on here: the one a new agent starts on first (start-rules' `defaultHarness`). */
export const startable = (): string[] => startableIn(home());
export const noHarness = (): string => noHarnessIn(home());
/** The harnesses that can give an app's agent its tools. */
const tooledOf = (hs: string[]): string[] => tooledIn(home(), hs);
/** The apps offered (each once, by its label) -- not Lighthouse's own. */
export const openableApps = (): AppManifest[] =>
  (snap() ? [] : appsFound()).filter((a) => !a.failed && !a.first_party).sort(byLabel);
const where = (g: Gatherer): string | null => {
  const cwd = startCwd(g);
  return cwd ? tildePath(cwd, homeDir()) : null;
};

// ---------------------------------------------------------------- what is open: a menu or a box, by its button's key

let menuShut: (() => void) | null = null;
/** What is open of the start pieces, closed. */
export function closePop(): void {
  closeBox();
  menuShut?.();
  popOpen("", null);
}
/** `what` hung from `at` (a button of the list's, or the card's place), by its button's key. The same menu's button
 * pressed again: closed. */
export function openPop(key: string, at: HungFrom, what: PopWhat): void {
  const again = rowPop.key === key && "menu" in what;
  closePop();
  if (again) return;
  if ("box" in what) {
    const box = what.box;
    const go = (s: StartBoxSaid | ExecutorBoxSaid) =>
      "go" in s ? box.go(String(s.go.harness), String(s.go.dir).trim(), s.go.machine, s.go.folder) : Promise.resolve();
    openBox(key, at, box.wire, go, (why) => say(`Not started: ${why}`));
    return;
  }
  const m = what.menu,
    button = buttonOf(at);
  popOpen(key, button);
  const shut = openMenu(
    at,
    menuWire(m, icon),
    (i, picked) => {
      const it = m.items[i];
      if (it && !it.sep) it.run(button || document.body, picked);
    },
    (why) => {
      if (menuShut === shut) menuShut = null;
      if (rowPop.key === key) popOpen("", null);
      if (why === "esc") focusBack(button);
    },
  );
  menuShut = shut;
}
/** The button of what is open. */
export const popButton = (): HTMLElement | null => rowPop.el;

// ---------------------------------------------------------------- starting

const keep = (pick: { place?: Record<string, unknown>; harness?: string }) =>
  void sys()
    .layout.setStart(pick)
    .catch(() => {});
/** `item` shown as a click on its row shows it (`beside`: as a ⌘-click), on `view`; an actor's message box given the
 * keys (`focus`). */
const shown = (group: string, item: string, opts: { beside?: boolean; view?: string; focus?: boolean } = {}) =>
  sys().layout.show(group, item, {
    keys: { alt: false, shift: false, ctrl: false, meta: !!opts.beside },
    ...(opts.view ? { view: opts.view } : {}),
    ...(opts.focus ? { focus: true } : {}),
  });

/** The new actor shown, its message box ready: its agent starts with its first message. Listed before it is shown.
 * `join`: what is done with it once started -- and it shown beside the one shown (none calls it so since DESIGN.md
 * step 44, the list adding to no task). `alone`: an actor on its own from its start, run under `gatherer` (the list head's "+").
 * `where` (34b, start-where.ts): the instance it runs on (a full client: its run there, at its folder's last part under
 * the home there) and the one its commands run on (its own executor's, step 25), where not there -- the platform
 * refusing, nothing started. Where it
 * started kept as this browser's start pick, but for one added to a task. -> the session. */
export async function startSession(
  gatherer: string,
  cwd: string,
  harness: string,
  join: ((s: { session_id: string }) => Promise<void>) | null = null,
  alone = false,
  where: StartWhere = {},
): Promise<{ session_id: string; gatherer: string }> {
  state.starting = { gatherer: alone ? ALONE_NEW : gatherer, harness };
  renderAgents();
  let s: { session_id: string; gatherer: string };
  try {
    const opts = { cwd, harness, ...(alone ? { alone: true } : {}), ...createArgs(where, cwd) };
    s = (await sys().agents.create(gatherer, opts)) as unknown as { session_id: string; gatherer: string };
    if (!join) keep({ place: placeKept(gatherer, alone) }); // (its harness not kept: a new one starts on the default)
    if (join) await join(s);
    else await fileStarted(s.gatherer, s.session_id);
    state.adding = null;
    void L.data.loadHome(); // (the home whole again: the new actor in it, as the server has it now)
    try {
      await shown(s.gatherer, s.session_id, {
        beside: !!join && !!state.selected && !appsOnlyKey(), // (added to a task: beside the one it joins)
        view: "files",
        focus: true,
      });
    } catch (e) {
      say(`Started, but not shown: ${said(e)}`);
    }
  } finally {
    state.starting = null;
    renderAgents();
  }
  return s;
}
/** One of an app with an agent of its own started (apps.start): its actor listed and shown, its panel above.
 * `opening.machine`: the machine the app runs on (step 27.3; its agent runs here, in `cwd`). `opening.alone` (step 31,
 * provisional): both on their own -- the actor run under `gatherer`, the app in its group of one. */
async function startWithApp(
  gatherer: string,
  cwd: string | null,
  name: string,
  harness: string,
  opening: AppOpening = {},
): Promise<void> {
  state.starting = { gatherer: opening.alone ? ALONE_APP_NEW : gatherer, harness: `${APP_START}${name}:${harness}` };
  renderAgents();
  try {
    const got = (await sys().apps.start(name, gatherer, {
      ...(cwd ? { cwd } : {}),
      harness,
      ...onMachine(opening),
      ...(opening.alone ? { alone: true } : {}),
    })) as unknown as {
      instance: { id: string };
      session: { session_id: string; gatherer: string };
    };
    keep({ place: placeKept(gatherer, !!opening.alone) });
    const at = got.session.session_id,
      g = opening.alone ? got.session.gatherer : gatherer; // (on its own: its group of one)
    if (!usesAppAgentDefaults(name)) await fileStartedTask(g, at); // (with its app and its executor: one task)
    state.adding = null;
    if (opening.alone) await L.data.loadHome(); // (its group of one listed before it is shown)
    try {
      await shown(g, at, { view: "files" });
      await shown(g, `app:${got.instance.id}`); // (its panel above it)
    } catch (e) {
      say(`Started, but not shown: ${said(e)}`);
    }
  } finally {
    state.starting = null;
    renderAgents();
  }
}
/** An app opened in group `gname` at `folder`: a new instance filed in the folder whose "+" opened it (fileStarted), and
 * shown as a click on its row shows it. `opening.alone` (step 31,
 * provisional): a new one on its own, in a group of one of its own (`self:app:<its id>`), listed before it is shown. */
async function openAppTab(gname: string, name: string, folder: string | null, opening: AppOpening = {}): Promise<void> {
  const app = appNamed(name);
  if (!app || snap()) return;
  const at = folderOn(folder, opening, app),
    alone = !!opening.alone;
  const known = (id: string) => !!(state.home as { instances?: Record<string, unknown> } | null)?.instances?.[id];
  let inst: { id: string; gatherer: string };
  try {
    inst = (await sys().apps.open(name, gname, {
      ...(at ? { folder: at } : {}),
      ...onMachine(opening),
      ...(alone ? { alone: true } : {}),
    })) as unknown as { id: string; gatherer: string };
  } catch (e) {
    say(`${app.label}: ${said(e)}`);
    return;
  }
  const g = alone ? inst.gatherer : gname;
  if (alone) await L.data.loadHome();
  else if (!known(inst.id)) await fileStarted(g, `app:${inst.id}`); // a new one filed where its "+" was, as an actor is
  await readApps(g, true);
  const o = appInfo(g, inst.id);
  if (o) await selectApp(g, o, {} as never);
  else await shown(g, `app:${inst.id}`).catch((e: unknown) => say(`${app.label}: ${said(e)}`));
}

/** Where a "+" line of `g` works to begin with (its Where): its latest directory, the folders its agents work in. */
const atOf = (g: Gatherer): StartAt => ({
  cwd: startCwd(g),
  of: g as unknown as StartAt["of"],
  under: g.name,
});

/** A new actor in `g` as its "+" line says (`p`: its harness, where it runs and runs its commands, the folder its Where
 * says; none said: its latest directory) -- or, with none (or starting there failed), the list's form for it, in sight,
 * asking. */
async function addSession(g: Gatherer, p: AgentPicked): Promise<unknown> {
  const harness = p.harness;
  const chosen = pickedStart(p, startCwd(g));
  // (another Lighthouse's run with no folder said there: its home there, asked)
  const asks = peerLaunch(chosen.where.machine) && p.dir === undefined;
  const cwd = asks ? "~" : chosen.cwd,
    where = chosen.where;
  if (!asks && harness && cwd) {
    try {
      return await startSession(g.name, cwd, harness, null, false, where);
    } catch (e) {
      state.adding = {
        gatherer: g.name,
        folder: startIn.folder,
        cwd,
        harness,
        ...whereOf(where),
        error: said(e),
      } satisfies Adding;
    }
  } else state.adding = { gatherer: g.name, folder: startIn.folder, cwd, harness, ...whereOf(where) } satisfies Adding;
  if (listMode === "folded") setListMode("list"); // its form is the list's: in sight
  renderAgents();
  focusBack(document.querySelector<HTMLInputElement>(".newform input")); // (the keys asked of the page for it)
}

// ---------------------------------------------------------------- the "+" menu, the card's buttons

/** Launch an app with the usual setup and directory defaults. */
function launchApp(
  app: AppManifest,
  g: Gatherer,
  tooled: string[],
  cwd: string | null,
  key: string,
  button: HTMLElement,
  opening: AppOpening,
): void | Promise<void> {
  if (opensWithAgent(app, tooled)) return openPop(key, button, appStartBox(g, tooled, app, opening));
  return openAppTab(g.name, app.name, peerLaunch(opening.machine) ? "~" : cwd, opening);
}

/** What Apps + offers, with a setup box for apps that start with an agent. */
function moreStarts(g: Gatherer, hs: string[], key: string, alone = false): MenuItem[] {
  const tooled = tooledOf(hs);
  const cwd = alone ? startCwd(everyActor(home()!)) : startCwd(g);
  return openableApps().map((a) => ({
    icon: "app",
    mark: a.mark ? appMarkImg(a) : null,
    text: opensWithAgent(a, tooled) ? `${a.label}…` : a.label,
    ...machinePicks(a),
    run: (button, picked) => void launchApp(a, g, tooled, cwd, key, button, { machine: picked?.machine, alone }),
  }));
}

/** A pinned app with no open instance uses the same start place and setup as Apps +. */
export function launchPinnedApp(app: AppManifest, button: HTMLElement): void | Promise<void> {
  const start = startOf(CTX);
  const g = start ?? aloneUnder();
  if (!g) return say("Make a group first");
  if (state.starting) return say("Wait for the current launch to finish");
  aimStart(null);
  const cwd = startCwd(start ?? everyActor(home()!));
  return launchApp(app, g, tooledOf(startable()), cwd, `pin:${app.name}`, button, { alone: !start });
}
/** The list head's "+"'s apps (group-moves.ts's aloneMenu): each on its own (`moreStarts`'s `alone`), what it starts
 * run under `g`, its box hung from the head's "+". */
export const aloneStarts = (g: Gatherer, hs: string[]): MenuItem[] => moreStarts(g, hs, ALONE_APP_NEW, true);

/** An agent or app menu for the list's heading or a folder. A folder's starts are filed in it. */
export function startMenu(
  g: Gatherer,
  folder: Folder | null,
  section: StartSection,
  over: "all" | null = null,
): StartMenu {
  const hs = startable(),
    dir = where(g);
  const fid = folder?.id ?? null,
    place = folder?.name ?? titleOf(g);
  const starting = !!state.starting && startIn.folder === fid ? String(state.starting.harness) : "";
  const apps = section === "Apps";
  const key = `start:${fid ?? "top"}${apps ? ":apps" : ""}`;
  const items = apps
    ? moreStarts(g, hs, key)
    : [
        ...agentItems(hs, null, nextFace(g), atOf(g)).map((item) =>
          inGroupLine(item, g, folder, (p) => addSession(g, p)),
        ),
        ...crewLines(g, folder, over, hs),
      ];
  const busy = apps ? starting.startsWith(APP_START) : hs.includes(starting);
  const action = apps ? "New app" : "New agent";
  const head = `${action} in ${place}`;
  const label = folder ? head : action;
  const title = items.length ? `${head}${dir ? ` · ${dir}` : ""}` : apps ? "No apps available" : noHarness();
  // (an agent's folder is its line's Where's to say: under the head, an app's alone)
  return { key, busy, off: !!state.starting || !items.length, title, label, head, sub: apps ? dir : null, items };
}

// A folder card's "+ actor" starts in the folder's group and asks for a working directory if needed.
const railKey = (f: Folder | null = null) => `rail:${f ? f.id : "top"}`;
export function cardStart(g: Gatherer, f: Folder | null = null) {
  const hs = startable(),
    place = f ? f.name : titleOf(g),
    off = !!state.starting;
  if (!hs.length)
    return {
      key: null,
      disabled: true,
      busy: false,
      title: noHarness(),
      label: noHarness(),
      haspopup: null,
      expanded: null,
    };
  const key = railKey(f),
    cwd = startCwd(g),
    dir = where(g);
  const busy = !!state.starting && startIn.folder === (f ? f.id : null) && hs.includes(String(state.starting.harness));
  const pops = choices(hs) || !cwd;
  return {
    key,
    disabled: off,
    busy,
    label: `New agent in ${place}`,
    title: `New agent in ${place}${dir ? ` · ${dir}` : ""} · ${hs.map((h) => harnessName(h)).join(" or ")}`,
    haspopup: pops ? (cwd ? "menu" : "dialog") : null,
    expanded: pops ? rowPop.key === key : null,
  };
}
export function cardStartPress(g: Gatherer, f: Folder | null, at: HungFrom): void {
  const hs = startable(),
    place = f ? f.name : titleOf(g),
    dir = where(g) || "";
  const key = railKey(f),
    cwd = startCwd(g);
  if (rowPop.key === key) return closePop();
  aimStart(f ? f.id : null);
  if (!cwd) openPop(key, at, railNewBox(g, hs));
  else if (choices(hs))
    openPop(key, at, {
      menu: {
        head: `New agent in ${f ? place : titleOf(g)}`,
        items: agentItems(hs, null, nextFace(g), atOf(g)).map(({ h, ...it }) => ({
          ...it,
          run: (_b: HTMLElement, picked?: AgentPicked) => void railStart(g, pickedOr(h, picked), key, at),
        })),
        title: dir,
      },
    });
  else void railStart(g, pickedOr(hs[0]), key, at);
}
/** A new actor of `g` as a card's "+ actor" line says (`p`: its harness, where it runs and runs its commands, the folder
 * its Where says; none said: its latest directory): starting it failing, the box asks for the directory, hung where the
 * card's button was (the card's place; its button, if it is still there). */
async function railStart(g: Gatherer, p: AgentPicked, key: string, at: HungFrom): Promise<void> {
  const harness = p.harness;
  const { cwd, where } = pickedStart(p, startCwd(g));
  if (peerLaunch(where.machine) && p.dir === undefined) {
    openPop(key, at, railNewBox(g, startable(), harness, "~", "", false, where));
    return;
  }
  try {
    await startSession(g.name, cwd, harness, null, false, where);
  } catch (e) {
    const button = buttonOf(at);
    if (button && !button.isConnected) say(`Not started: ${said(e)}`);
    else openPop(key, at, railNewBox(g, startable(), harness, cwd, said(e), false, where));
  }
}

// ---------------------------------------------------------------- the boxes

/** The harnesses' buttons of a box. */
const harnessButtons = (hs: string[]) =>
  hs.map((h) => ({ value: h, name: harnessName(h), html: htmlOf(harnessBadge(h)) }));

/** The box for a new actor of `g`: the directory it works in (the one tried, `cwd`, if starting there failed -- why:
 * `error`; else the platform's own), the folders its actors work in a click away, a button for each harness, Enter
 * starting `harness`. `alone`: the list head's, for an actor on its own run under `g` -- the folders any actor works in.
 * `where`: where the one started runs and runs its commands (the "+" line's picks that failed; none: this home). */
export function railNewBox(
  g: Gatherer | null,
  hs: string[],
  harness = hs[0],
  cwd = "",
  error = "",
  alone = false,
  where: StartWhere = {},
): { box: StartBox } {
  const dir = tildePath(cwd || state.home?.cwd || "", homeDir());
  const of = alone || !g ? everyActor(home()!) : (g as unknown as StartGroup);
  return {
    box: {
      wire: {
        title: (alone || !g ? "New agent on its own" : `New agent in ${titleOf(g)}`) + whereWords(where),
        alone,
        label: "Working directory",
        placeholder: "~/projects/my-project",
        dir,
        picks: peerLaunch(where.machine) ? [] : folderPicks(foldersOf(of, homeDir()), dir),
        picksLabel: alone ? "Where agents work" : "Where its agents work",
        ...linePicker(where),
        // (another Lighthouse's run: its own folders browsed, listed there for this start's group)
        ...peerBrowse(where.machine, g?.name || "", alone),
        runOn: "Run on",
        hs: harnessButtons(hs),
        enter: harness,
        ask: "Which directory?",
        error,
      },
      go: (h, at, m, f) =>
        startSession(g?.name || "", startDir(m, at, state.home?.cwd || ""), h, null, alone, pickedWhere(m, f, where)),
    },
  };
}
/** The box for a new one of an app with an agent of its own (and its actor) in a folder of the reader's choice: its
 * group's current one to start with, the folders its actors work in a click away, a button for each harness its agent
 * can run on. `opening.alone` (the list head's, step 31, provisional): both on their own, the actor run under `g` --
 * the latest active actor's folder to start with, the folders any actor works in a click away. */
function appStartBox(g: Gatherer, hs: string[], app: AppManifest, opening: AppOpening = {}): { box: StartBox } {
  const alone = !!opening.alone;
  const of = alone ? everyActor(home()!) : (g as unknown as StartGroup);
  const useAppDefaults = usesAppAgentDefaults(app.name),
    remote = peerLaunch(opening.machine),
    cwd = useAppDefaults ? "" : remote ? "~" : startCwd(of),
    dir = cwd ? tildePath(cwd, homeDir()) : "";
  return {
    box: {
      wire: {
        title: `New ${app.label}${alone ? " on its own" : ""}${onWords(opening)}`,
        alone,
        label: "Folder",
        placeholder: useAppDefaults ? "Browser app workspace" : "~/writing/my-paper",
        dir,
        // (another Lighthouse's start: its folders are not this one's -- no suggestions; its own browsed, listed there
        // for this start's group)
        picks: remote ? [] : folderPicks(foldersOf(of, homeDir()), dir),
        picksLabel: alone ? "Where agents work" : "Where its agents work",
        // (the app's machine is picked once, by its line's Runs on -- no picker here: its agent runs on this one, in the
        // folder typed, so Browse… walks this machine's folders; on another Lighthouse, both there: its folders)
        browse: remote ? "" : browseFrom(undefined),
        ...peerBrowse(opening.machine, g.name, alone),
        runOn: "Run its agent on",
        hs: harnessButtons(hs),
        enter: hs[0],
        ask: useAppDefaults ? "" : "Which folder?",
        error: "",
      },
      go: (h, at) => startWithApp(g.name, at, app.name, h, opening),
    },
  };
}

// The list's FORM FOR A NEW ACTOR, under the line of the folder it starts in (state.adding: the list asks for it,
// Boxes.tsx's NewForm, and puts it in whole), opened by the "+" menu's Agent line: the directory, a button for each harness, and why it did not
// start -- no app, each one the menu's own line, opening its own box. Enter starts the harness last chosen (the
// primary), not the first of the buttons; with none chosen, no harness is marked, and Enter waits for a click.
export function newForm(): HTMLFormElement {
  const adding = state.adding as Adding,
    fixed = adding.gatherer,
    hs = startable();
  const off = state.starting ? { disabled: "" } : {};
  const cwd = el("input", {
    name: "cwd",
    value: adding.cwd || state.home?.cwd || "",
    spellcheck: "false",
  }) as HTMLInputElement;
  const err = el("div", { class: "err", role: "alert", text: adding.error || (hs.length ? "" : noHarness()) });
  // (another Lighthouse's folders: listed there for a start in this group, as its launch is checked)
  const browse = browseFor(cwd, adding.machine, () => (err.textContent = ""), { group: fixed });
  const starts = hs.map((h) =>
    el(
      "button",
      { type: "submit", value: h, class: h === adding.harness ? "primary" : "", ...off },
      harnessBadge(h),
      harnessName(h),
    ),
  );
  const form = el(
    "form",
    { class: "newform", "aria-label": "New session" },
    el("div", {
      class: "desc",
      text: `New agent in ${fixed}` + whereWords(adding),
    }),
    el("div", { class: "dir-field" }, el("label", {}, "Working directory", cwd), browse.button),
    browse.at,
    err,
    el(
      "div",
      { class: "row" },
      el(
        "button",
        {
          type: "button",
          onclick: () => {
            state.adding = null;
            renderAgents();
          },
        },
        "Cancel",
      ),
      ...starts,
    ),
  ) as HTMLFormElement;
  cwd.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter") return;
    ev.preventDefault();
    const chosen = starts.find((b) => b.classList.contains("primary"));
    if (chosen) form.requestSubmit(chosen);
  });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const submitter = (ev as SubmitEvent).submitter as HTMLButtonElement | null;
    const harness = submitter ? submitter.value : adding.harness || "";
    Object.assign(adding, { cwd: cwd.value.trim(), harness, error: "" });
    try {
      await startSession(fixed, adding.cwd || "", harness, null, false, whereOf(adding));
    } catch (e) {
      adding.error = said(e);
      renderAgents();
    }
  });
  return form;
}
