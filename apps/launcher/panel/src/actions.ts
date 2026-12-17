// What the new-tab page does: ENTER starts a new actor where its line says (agents.create: in a group, or on its own,
// in the directory, on the harness), requests filing in the folder chosen, and sends it what was typed, its first
// message (agents.send), and has the page show it in this tab (layout.show: the new tab's page opening something, the
// page puts it in its tab) -- sent first, so Chat's first look at it has its turn opening, never its hello to a new
// actor -- the tab's draft gone once it has started. Nothing is started till then: typing alone leaves no actor. An APP
// opens in this tab instead (apps.open, filed in the folder if it is a new one), or, one that opens with an agent of
// its own, starts with it (apps.start). Each kept as where the next new tab starts (where.ts). Why one could not be is
// said on the page, or, the tab showing it by then, over the page (notify.say).
import {
  noHarness,
  opensWithAgent,
  placeNow,
  tooledOf,
  usesAppAgentDefaults,
  type Place,
} from "@lighthouse/ui/start-rules";
import { imageTag, uploadImage } from "@lighthouse/ui/message-images";
import { lighthouse } from "./lighthouse";
import { readLaunchOptions } from "./home";
import { useLauncher, type AppFound, type LauncherState } from "./store";
import { cwdOf, groupOf, groupOfStart, harnessOf, harnesses, keep, localDirOf, placeKept, placeOf } from "./where";
import { ALONE } from "@lighthouse/ui/home/folder-groups";

const said = (e: unknown): string => String((e as Error)?.message || e);
const set = (part: Partial<ReturnType<typeof useLauncher.getState>>) => useLauncher.setState(part);

/** What is typed kept with the tab, as its draft. */
export function typed(text: string): void {
  set({ text, typed: true, ...(useLauncher.getState().error ? { error: "" } : {}) });
  void lighthouse()
    .system.layout.setDraft(text)
    .catch(() => {});
}

/** Upload images before the first message can be sent, and save them to the draft they came from. */
export async function attachImages(files: File[], at: number): Promise<void> {
  const {
    tab: { tab },
    text,
    busy,
  } = useLauncher.getState();
  if (!tab || busy || !files.length) return;
  const G = lighthouse().system;
  set({ busy: "Attaching…", error: "" });
  let error = "";
  let pending = false;
  try {
    // The layout normally drops an empty tab when the user leaves it.
    if (!text) {
      await G.layout.setDraft(text, { tab, previous: text, pending: true });
      pending = true;
    }
    const results = await Promise.allSettled(
      files.map((file) => uploadImage(file, (data, options) => G.agents.upload(data, { ...options, draft: tab }))),
    );
    const tags = results.flatMap((result) => (result.status === "fulfilled" ? [imageTag(result.value)] : []));
    const failed = results.find((result) => result.status === "rejected");
    if (failed) error = "Image not attached: " + said(failed.reason);
    if (tags.length) {
      const before = text.slice(0, at);
      const space = before && !/\s$/.test(before) ? " " : "";
      const draft = before + space + tags.join("") + text.slice(at);
      await G.layout.setDraft(draft, { tab, previous: text });
      pending = false;
      if (useLauncher.getState().tab.tab === tab) set({ text: draft });
    }
  } catch (e) {
    error = "Image not attached: " + said(e);
  } finally {
    if (pending) await G.layout.setDraft("", { tab, previous: "" }).catch(() => {});
    if (useLauncher.getState().tab.tab === tab) set({ busy: "", error });
    else {
      set({ busy: "" });
      if (error) void G.notify.say(error).catch(() => {});
    }
  }
}

/** Whether harness `h`'s terminal runs its full screen: so unless the home says it has none (harness_kit's
 * `fullscreen`), one the home says nothing of included -- as Chat reads it. */
export const launchFullscreen = (home: LauncherState["home"], h: string): boolean =>
  home?.harness_info?.[h]?.fullscreen !== false;

/** Enter: a new actor where the line says, what was typed its first message, shown in this tab. */
export async function send(): Promise<void> {
  const s = useLauncher.getState(),
    text = s.text.trim(),
    tab = s.tab.tab;
  if (!text || !tab || s.busy) return;
  if (!s.home) {
    await readLaunchOptions();
    const current = useLauncher.getState();
    if (current.home && current.tab.tab === tab && current.text.trim() === text) await send();
    return;
  }
  const home = s.home,
    p = placeOf(s),
    g = groupOf(s, p),
    h = harnessOf(s),
    cwd = cwdOf(s, p).trim();
  // (step 35) the group it starts in: the one picked under Group, else the place's -- its folder's setting, the start
  // group at the top -- filed where the place is whatever group it is in
  const into = p ? groupOfStart(s, p) : null,
    alone = into === ALONE;
  if (!p || !g)
    return set({
      error: alone
        ? "Pick a group under Context Group: there is none to run an agent on its own under."
        : "Make a group first in Manage groups.",
    });
  if (!h)
    return set({
      error: alone
        ? "No harness here can start an agent on its own. Pick a group under Context Group."
        : noHarness(home),
    });
  if (!cwd) return set({ error: "Which directory? Choose one under Directory." });
  // (1.28) a commands machine picked: the agent starts in a folder here, its commands in `cwd` on that machine
  const remote = s.commandsOn;
  const here = localDirOf(s, p) || (s.home?.cwd ?? ""); // (the ordinary local folder for this place; the home's if none)
  if (remote && !here) return set({ error: "No folder here to start the agent in." });
  set({ busy: "Starting…", error: "" });
  const G = lighthouse().system;
  let firstMessage = text;
  let started: { session_id: string; gatherer: string; initial_filing?: "queued" | "failed" | "legacy" };
  try {
    if (s.machine && text.includes("[Image: ")) {
      const staged = await G.agents.stageImages(tab, text, g.name, s.machine, { alone });
      if (typeof staged.text !== "string") throw new Error("The selected Lighthouse didn't confirm image storage.");
      firstMessage = staged.text;
    }
    started = (await G.agents.create(g.name, {
      cwd: remote ? here : cwd,
      harness: h,
      ...(s.machine ? { machine: s.machine } : {}),
      ...(remote ? { commands_on: remote, commands_folder: cwd } : {}),
      ...(alone ? { alone: true } : {}),
      ...(!s.machine && p.folder !== null ? { initial_folder: `folder:${p.folder}` } : {}),
    })) as typeof started;
  } catch (e) {
    const error = `Not started: ${said(e)}`;
    if (useLauncher.getState().tab.tab === tab) set({ busy: "", error });
    else {
      set({ busy: "" });
      void G.notify.say(error).catch(() => {});
    }
    return;
  }
  const at = started.session_id;
  keep({ place: placeKept(s, p) });
  // The terminal this first message opens runs its harness's own screen, as Chat's send asks (term.ts's fullscreenFor):
  // full screen unless its harness says it has none (Codex). Without it the platform runs Claude Code's classic screen,
  // whose command rows are the commands, not what Claude says they do.
  const fullscreen = launchFullscreen(home, h);
  const sendFirst = () => G.agents.send(at, firstMessage, { group: started.gatherer, fullscreen });
  if (started.initial_filing === "failed") void G.notify.say("Agent started; its folder not saved.").catch(() => {});
  // File it before sending so its first turn gets the selected folder's tools.
  const first =
    p.folder === null || started.initial_filing === "queued" || started.initial_filing === "failed"
      ? sendFirst()
      : G.tree
          .move(`folder:${p.folder}`, { items: [at], group: started.gatherer })
          .catch(() => {})
          .then(sendFirst);
  const sending = first.then(
    () => null,
    (e: unknown) => e ?? new Error("not sent"),
  );
  try {
    await G.layout.show(started.gatherer, at, { view: "files", tab, session: started });
  } catch (e) {
    void G.notify.say(`Started, but not shown: ${said(e)}`).catch(() => {});
  }
  useLauncher.setState((current) => ({
    busy: "",
    ...(current.tab.tab === tab ? { text: "" } : {}),
  }));
  const unsent = await sending;
  if (unsent) void G.notify.say(`Not sent: ${said(unsent)}`).catch(() => {});
}

/** One of the apps opened from the page -- in this tab, whatever is typed (what is typed stays with the tab) -- or why
 * not, said on it. */
async function running(what: string, run: () => Promise<void>): Promise<void> {
  if (useLauncher.getState().busy) return;
  set({ busy: `Opening ${what}…`, error: "" });
  try {
    await run();
  } catch (e) {
    set({ error: `${what}: ${said(e)}` });
  } finally {
    set({ busy: "" });
  }
}

/** (DESIGN.md 44.8) The folder an app's own agent started from this tab goes in: the one picked under "In" on its page
 * for this launch -- not a place remembered from an earlier start, nor the home's latest start, which leave it in the
 * App agents folder, where the platform files it. Browser's agent stays there whatever is picked; null: none. */
function chosenFolder(s: LauncherState, app: string): number | null {
  if (usesAppAgentDefaults(app) || !s.home || s.place === null) return null;
  const picked = placeNow(s.home, s.place, s.tab.selected?.group || null);
  return picked ? picked.folder : null;
}

/** An app opened in the place's group: a new one filed in the folder chosen (one open there already stays put), shown
 * as a click on its row shows it; one that opens with an agent of its own started with it, on the harness chosen (or
 * one that can give it its tools). */
export function openApp(app: AppFound, location?: { machine: string; folder: string }): Promise<void> {
  return running(app.label, async () => {
    const s = useLauncher.getState(),
      home = s.home!,
      p = placeOf(s) as Place,
      g = groupOf(s, p)!,
      cwd = cwdOf(s, p);
    const folder = p.folder;
    const G = lighthouse().system;
    const tooled = tooledOf(home, harnesses(s));
    if (opensWithAgent(app, tooled)) {
      const chosen = harnessOf(s);
      const h = chosen && tooled.includes(chosen) ? chosen : tooled[0];
      const useAppDefaults = usesAppAgentDefaults(app.name);
      const machine = location?.machine ?? s.machine;
      const directory =
        location?.folder ?? (useAppDefaults ? (s.machine && s.cwd === "~" ? undefined : s.cwd?.trim()) : cwd);
      const got = (await G.apps.start(app.name, g.name, {
        ...(directory ? { cwd: directory } : {}),
        harness: h,
        ...(machine ? { machine } : {}),
      })) as unknown as {
        instance: { id: string };
        session: { session_id: string; gatherer: string };
      };
      const at = got.session.session_id;
      keep({ place: placeKept(s, p) });
      const into = chosenFolder(s, app.name);
      if (into !== null) await G.tree.move(`folder:${into}`, { items: [at], group: g.name }).catch(() => {});
      await G.layout.show(g.name, at, { view: "files" });
      await G.layout.show(g.name, `app:${got.instance.id}`).catch(() => {}); // (its panel above it)
      return;
    }
    const listed = folder === null ? null : await G.apps.list({ group: g.name });
    const existing = Array.isArray(listed?.instances) ? (listed.instances as { id: string }[]) : [];
    const inst = (await G.apps.open(
      app.name,
      g.name,
      location ?? { ...(cwd ? { folder: cwd } : {}), ...(s.machine ? { machine: s.machine } : {}) },
    )) as unknown as {
      id: string;
    };
    const item = `app:${inst.id}`,
      isNew = !existing.some((other) => other.id === inst.id);
    keep({ place: placeKept(s, p) });
    if (isNew && folder !== null)
      await G.tree.move(`folder:${folder}`, { items: [item], group: g.name }).catch(() => {});
    await G.layout.show(g.name, item);
  });
}

/** "Apps…": the apps installed and to install, in their own place (a link to it, as any app's). */
export function manageApps(): void {
  void lighthouse()
    .ui.link("ag://settings/apps")
    .catch((e: unknown) => set({ error: said(e) }));
}
