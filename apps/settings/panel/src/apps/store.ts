// The app manager's state (AppsPage.tsx draws it): the apps read, what the reader searched and picked, a note at the
// top, and the dialog open, if one is -- each step that installs, updates or uninstalls an app asked first in one. An
// app from a folder or git URL is staged first (copied aside and checked by the server), then shown as it is; one
// staged and not installed is discarded when its dialog closes. An agent's request to install, update or uninstall
// one -- the catalog's `requests` -- put to the reader in a dialog of its own, the first not yet shown, as the apps are
// read (or as a link names it: `askRequest`). Each through the panel's `lighthouse`: the system tier's `manage_apps`
// (application_layer/server/apps/manage_apps.py); an app opened from its details, `home`'s home.read (where things
// start), `organize`'s apps.open (apps.start, with an agent of its own) and `layout`'s layout.show. The page around it follows what changes (the home's
// apps_version: its panels of an app gone closed, its list drawn again).
import { create } from "zustand";
import { usesAppAgentDefaults } from "@lighthouse/ui/start-rules";
import { lighthouse } from "../lighthouse";
import type { AgentRequest, Catalog, CatalogApp, LinksOpen, Staged } from "./types";

/** The app manager's calls. */
const apps = () => lighthouse().system.apps;

/** The dialog open: which, and what it is about. */
export type Dialog =
  | { kind: "source"; source: string }
  | { kind: "install"; staged: Staged }
  | { kind: "uninstall"; app: CatalogApp; broken: boolean }
  | { kind: "update"; app: CatalogApp; staged: Staged | null }
  | { kind: "agent"; request: AgentRequest; who: string };

interface CatalogState {
  got: Catalog | null;
  error: string;
  /** said at the top, after an install, an update or a failure */
  note: string;
  /** the installed app whose details show beside the list */
  sel: string | null;
  q: string;
  allTools: boolean;
  /** the apps from git with a newer commit (apps.updates) */
  updates: Record<string, string>;
  /** the app just installed or updated: its row flashed once */
  flash: string;
  dialog: Dialog | null;
  /** the dialog's work under way ("Installing…"), or why it failed */
  busy: string;
  failure: string;
}

export const useCatalog = create<CatalogState>()(() => ({
  got: null,
  error: "",
  note: "",
  sel: null,
  q: "",
  allTools: false,
  updates: {},
  flash: "",
  dialog: null,
  busy: "",
  failure: "",
}));
const set = useCatalog.setState,
  state = useCatalog.getState;

/** The apps read again (`updates`: each app from git asked whether it has a newer commit, once read). While one is
 * being installed in the background (a home's first run, or a Retry: app_first_run.py), read again every WATCH ms
 * until none is. */
export async function reload(updates = false): Promise<void> {
  try {
    const got = (await apps().catalog()) as unknown as Catalog; // (the server reads the app folders again for it)
    set({ got, error: "" });
    if (got.available.some(busy)) watch();
    askNext(got.requests || []);
  } catch (e) {
    set({ error: `Couldn't load apps: ${(e as Error).message}` });
  }
  if (updates && state().got?.installed.some((a) => a.kind === "git"))
    void apps()
      .updates()
      .then((u) => set({ updates: (u || {}) as Record<string, string> }))
      .catch(() => {});
}

/** After an install, update or uninstall: the apps read again, `note` said at the top. */
async function done(note: string, sel: string | null): Promise<void> {
  const updates = { ...state().updates };
  if (sel) delete updates[sel]; // (updated: asked again below)
  set({ note, sel, flash: sel || "", updates });
  await reload(true);
}

/** An app's details shown beside the list, or hidden (`keep`: shown, even if it was). */
export function select(name: string | null, keep = false): void {
  set((s) => ({ sel: keep || s.sel !== name ? name : null, allTools: false }));
}

/** The app opened, the way chosen (`withAgent`: started with an agent of its own), where things start -- the group at
 * work last (the home read: Settings itself is the home's own, in no group), at the folder a new actor starts in --
 * then shown as a click on its row shows it (in the tab showing its agents, else one of its own). `show` false: left
 * open with no panel shown -- an app kept running when closed, started in the background. */
export function openApp(a: CatalogApp, withAgent = false, show = true): void {
  const how = withAgent ? " with an agent" : "";
  set({ note: show ? `Opening ${a.label}${how}…` : `Starting ${a.label} in the background${how}…` });
  void (async () => {
    const g = lighthouse();
    type Group = { name: string; last?: number | null };
    const home = (await g.system.home.read({ topics: ["gatherers", "cwd"] })) as { gatherers?: Group[]; cwd?: string };
    const group = [...(home.gatherers || [])].sort((x, y) => (y.last || 0) - (x.last || 0))[0];
    if (!group) throw new Error("apps open in a group: start an agent first");
    const cwd = home.cwd || ""; // (where a new actor starts)
    const inst = (
      withAgent && a.with_agent
        ? (await g.system.apps.start(a.name, group.name, cwd && !usesAppAgentDefaults(a.name) ? { cwd } : {})).instance
        : await g.system.apps.open(a.name, group.name, a.instances !== "one" && cwd ? { folder: cwd } : {})
    ) as { id: string; gatherer?: string };
    if (show) await g.system.layout.show(String(inst.gatherer || group.name), `app:${inst.id}`);
  })()
    .then(() => set({ note: "" }))
    .catch((e: Error) => set({ note: `${a.label} couldn't be ${show ? "opened" : "started"}: ${e.message}` }));
}

// one of an installed app's choices kept (app_settings.py): `change` made of the server's answer, the page around told
async function setting(
  a: CatalogApp,
  body: Record<string, unknown>,
  changed: (got: Partial<CatalogApp> & { links?: LinksOpen }) => Partial<CatalogApp>,
): Promise<void> {
  try {
    const change = changed((await apps().choose(a.name, body)) as Partial<CatalogApp> & { links?: LinksOpen });
    set((s) => {
      const got = s.got && {
        ...s.got,
        installed: s.got.installed.map((x) => (x.name === a.name ? { ...x, ...change } : x)),
      };
      return { got, note: "" };
    });
  } catch (e) {
    set({ note: `${a.label}: ${(e as Error).message}` });
  }
}
/** How it opens: with an agent of its own, or on its own. */
export const chooseOpens = (a: CatalogApp, agent: boolean): Promise<void> =>
  !!a.opens_with_agent === agent ? Promise.resolve() : setting(a, { agent }, () => ({ opens_with_agent: agent }));
/** (step 29.4) Where a link to something in it opens, clicked in the page. */
export const chooseLinks = (a: CatalogApp, v: LinksOpen): Promise<void> =>
  v === a.links_open ? Promise.resolve() : setting(a, { links: v }, (got) => ({ links_open: got.links || v }));
/** Whether it keeps running when closed. Kept with none of its windows open, it is started in the background now, the
 * way it opens -- an app's notifications reach the reader through an open instance, so one that runs has one. */
export async function chooseBackground(a: CatalogApp, keep: boolean): Promise<void> {
  if ((a.background !== "off") === keep) return;
  await setting(a, { background: keep }, (got) => ({
    background: (got as { background?: CatalogApp["background"] }).background || (keep ? "running" : "off"),
  }));
  const now = useCatalog.getState().got?.installed.find((x) => x.name === a.name);
  const open = Object.values(a.open || {}).reduce((n, k) => n + k, 0);
  if (keep && now?.background === "running" && !open) openApp(a, !!a.opens_with_agent, false);
}
/** One of its own settings (its manifest's [[settings]]): the app and its open panels told by the server. */
export function chooseSetting(a: CatalogApp, name: string, value: unknown): Promise<void> {
  const now = (a.settings || []).find((x) => x.name === name);
  if (!now || now.value === value) return Promise.resolve();
  return setting(a, { settings: { [name]: value } }, (got) => {
    const values = ((got as { settings?: Record<string, unknown> }).settings || {}) as Record<string, unknown>;
    return { settings: (a.settings || []).map((x) => (x.name in values ? { ...x, value: values[x.name] } : x)) };
  });
}

// -- the dialogs

/** A dialog opened in place of the one open, if any. */
function show(dialog: Dialog): void {
  set({ dialog, busy: "", failure: "" });
}
const discard = (id: string): void =>
  void apps()
    .discard(id)
    .catch(() => {});
const staged = (d: Dialog | null): string =>
  d?.kind === "install" ? d.staged.id : d?.kind === "update" && d.staged ? d.staged.id : "";

/** The dialog open closed (an app staged for it discarded): whether one was. */
export function closeDialog(): boolean {
  const d = state().dialog;
  if (!d) return false;
  const id = staged(d);
  if (id) discard(id);
  set({ dialog: null, busy: "", failure: "" });
  return true;
}
// the dialog `d` still the one open (not closed or replaced meanwhile)
const still = (d: Dialog): boolean => state().dialog === d;

/** A step of a dialog: `busy` said while `run` runs; its failure said in it, its buttons let go again. */
async function step(d: Dialog, busy: string, run: () => Promise<void>, fail = (m: string) => m): Promise<void> {
  set({ busy, failure: "" });
  try {
    await run();
  } catch (e) {
    if (still(d)) set({ busy: "", failure: fail((e as Error).message) });
  }
}

/** "Install from a folder or git URL…": where it is asked (`source` filled in). `go`: staged at once (an entry of
 * ag's index). */
export function fromSource(source = "", go = false): void {
  const d: Dialog = { kind: "source", source };
  show(d);
  if (go && source) void stage(d, source);
}

/** The app at `source` staged, and shown as it is to be installed. */
export async function stage(d: Dialog, source: string): Promise<void> {
  const src = source.trim();
  if (!src) return set({ failure: "Enter a folder or a git URL." });
  await step(
    d,
    "Checking the app…",
    async () => {
      const st = (await apps().stage(src)) as unknown as Staged;
      if (!still(d)) return discard(st.id); // closed meanwhile
      if (st.installed) {
        discard(st.id);
        return set({ busy: "", failure: `${st.label} is already installed. Update it from its details.` });
      }
      show({ kind: "install", staged: st });
    },
    (m) => `Can't install it. ${m}`,
  );
}

/** A staged app installed. */
export const install = (d: Dialog & { kind: "install" }): Promise<void> =>
  step(d, "Installing…", async () => {
    await apps().install(d.staged.id);
    set({ dialog: null, busy: "" }); // (installed: nothing to discard)
    await done(`Installed ${d.staged.label}. Agents get its tools when they next start.`, d.staged.name);
  });

/** An app of Lighthouse's index being installed in the background: waiting its turn, or under way. */
export const busy = (a: CatalogApp): boolean => a.state === "waiting" || a.state === "installing";
const WATCH = 1500;
let watching = 0;
// the apps read again in WATCH ms, once (another reload sets it again while one is still busy)
function watch(): void {
  if (watching) return;
  watching = window.setTimeout(() => {
    watching = 0;
    void reload();
  }, WATCH);
}

/** One of Lighthouse's apps whose install failed (no network, no access to its repository): installed again, in the
 * background, as a home's first run installs it. */
export async function retry(a: CatalogApp): Promise<void> {
  set((s) => ({
    note: "",
    got: s.got && {
      ...s.got,
      available: s.got.available.map((x) => (x.name === a.name ? { ...x, state: "waiting", error: "" } : x)),
    },
  }));
  try {
    await apps().retry(a.name);
  } catch (e) {
    set({ note: `${a.label} couldn't be installed: ${(e as Error).message}` });
  }
  await reload();
}

/** Uninstall asked: what follows said first; its data kept unless ticked. `broken`: a folder that couldn't load. */
export const confirmUninstall = (app: CatalogApp, broken = false): void => show({ kind: "uninstall", app, broken });
export const uninstall = (d: Dialog & { kind: "uninstall" }, data: boolean): Promise<void> =>
  step(d, d.app.origin === "connected" ? "Forgetting…" : "Uninstalling…", async () => {
    await apps().uninstall(d.app.name, { data });
    closeDialog();
    const kept = data ? "Its data was deleted." : `Its data is kept in ${d.app.data?.path || "its folder"}.`;
    await done(`${d.app.origin === "connected" ? "Forgot" : "Uninstalled"} ${d.app.label}. ${kept}`, null);
  });

/** Update (an app from git with a newer commit): fetched and checked first, then what changes said. */
export async function stageUpdate(app: CatalogApp): Promise<void> {
  const d: Dialog = { kind: "update", app, staged: null };
  show(d);
  set({ busy: "Fetching the latest commit…" });
  let st: Staged;
  try {
    st = (await apps().stage(app.source || "")) as unknown as Staged;
  } catch (e) {
    if (still(d)) set({ busy: "", failure: `Can't update it. ${(e as Error).message}` });
    return;
  }
  if (!still(d)) return discard(st.id);
  show({ kind: "update", app, staged: st });
}
export const update = (d: Dialog & { kind: "update" }): Promise<void> =>
  step(d, "Updating…", async () => {
    const st = d.staged!;
    await apps().install(st.id, { update: true });
    set({ dialog: null, busy: "" }); // (installed: nothing to discard)
    await done(`Updated ${d.app.label} to ${st.version}.`, d.app.name);
  });

const answered = new Set<string>();
/** The first request waiting that Settings hasn't shown yet, shown -- unless a dialog is open: the next one then, once
 * it is read again (as the apps are: each reload). */
function askNext(requests: AgentRequest[]): void {
  if (state().dialog) return;
  const r = requests.find((x) => !answered.has(x.id) && x.state === "waiting");
  if (r) askRequest(r);
}
/** Request `r` put to the reader (a link to it: `request/<id>`, as the page opens one that came). */
export function askRequest(r: AgentRequest): void {
  answered.add(r.id);
  show({ kind: "agent", request: r, who: r.who || `Agent ${r.actor.slice(0, 8)}` });
}
export const answer = (d: Dialog & { kind: "agent" }, approve: boolean): Promise<void> => {
  const doing = { install: "Installing…", update: "Updating…", uninstall: "Uninstalling…" }[d.request.op] || "…";
  return step(d, approve ? doing : "Declining…", async () => {
    const got = (await apps().decide(d.request.id, approve)) as { state?: string; said?: string };
    closeDialog();
    await done(got.state === "failed" ? got.said || "" : "", null); // (why it failed, said at the top)
  });
};
