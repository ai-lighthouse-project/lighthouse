// What the new-tab page draws from, in one store (zustand): the home as it is followed (home.ts: home.watch), the apps
// found (apps.list), the new tab the page has the panel draw (layout.new_tab: its id, its draft, the keyboard given it,
// the actor the list has selected, this browser's start pick), what is typed, the choices made on this tab's page (none: as they start), why
// nothing started, and what it is doing.
import { create } from "zustand";
import type { Place, StartApp, StartHome } from "@lighthouse/ui/start-rules";

/** The home as the Launcher follows it (home.watch's topics: home.ts's TOPICS): the server's (generated, through
 * @lighthouse/ui's start rules), its groups always, the rest as followed -- the open instances of apps among them. */
export type LauncherHome = StartHome;

/** An app found, as apps.list lists it (the server's AppListed, as far as it is known). */
export type AppFound = StartApp;

/** The new tab the page has the panel draw (layout.new_tab's item). */
export interface NewTab {
  /** its id; null: none in sight */
  tab: string | null;
  /** what is typed in it, as the tab keeps it */
  draft: string;
  /** grows each time the page gives the panel the keyboard for it */
  focus: number;
  /** the actor the list has selected */
  selected: { group: string; channel: string } | null;
  /** the screen tabs' keys are the desktop app's (⌘T, ⌘W) */
  desktop: boolean;
  /** where this browser starts things, as the page keeps it for all its start boxes (layout.set_start): the place last
   * picked or started in, the harness last started on -- null: none kept -- whether still there or not */
  start: { place: Place | null; harness: string | null };
}

export interface LauncherState {
  home: LauncherHome | null;
  apps: AppFound[];
  tab: NewTab;
  /** what is typed in the message box; whether something was typed since the page last told the tab */
  text: string;
  typed: boolean;
  /** the choices made on this tab's page: where (In), the directory, the harness (On); null: as they start */
  place: Place | null;
  cwd: string | null;
  harness: string | null;
  machine: string | null;
  /** (1.28) the machine picked whose commands run there, in `cwd` there (the agent itself starts here): an SSH or backend
   * machine; null: none. A Lighthouse peer is `machine` instead. */
  commandsOn: string | null;
  /** (step 35) the group picked for this start (its Group chip): a group's name, or "self:" on its own; null: the
   * place's (startGroupOf) */
  group: string | null;
  /** the directory the line suggests for a place (none typed): taken once for it, then left alone while the place stays
   * -- its group's actors working on move nothing under the reader's typing (where.ts's takeDir); null: none yet */
  suggested: { place: Place; dir: string } | null;
  /** why nothing started; what it is doing ("Starting…", "Opening Notepad…") */
  error: string;
  busy: string;
}

export const NO_TAB: NewTab = {
  tab: null,
  draft: "",
  focus: 0,
  selected: null,
  desktop: false,
  start: { place: null, harness: null },
};

export const useLauncher = create<LauncherState>(() => ({
  home: null,
  apps: [],
  tab: NO_TAB,
  text: "",
  typed: false,
  place: null,
  cwd: null,
  harness: null,
  machine: null,
  commandsOn: null,
  group: null,
  suggested: null,
  error: "",
  busy: "",
}));

/** The tab the page has the panel draw now: one other than the one drawn, its page as it starts -- what its draft holds
 * typed, nothing chosen, nothing said -- but for what was typed in its box before the page told it (a key pressed as
 * the tab came in sight, the page's word of it on its way): kept, its draft now (-> true: to be kept with the tab). */
export function tabTold(t: NewTab): boolean {
  const s = useLauncher.getState();
  if (t.tab === s.tab.tab) {
    useLauncher.setState({ tab: t, typed: false });
    return false;
  }
  const early = s.typed && !!s.text && !t.draft && !!t.tab;
  useLauncher.setState({
    tab: t,
    text: early ? s.text : t.draft,
    typed: false,
    place: null,
    cwd: null,
    harness: null,
    machine: null,
    commandsOn: null,
    group: null,
    suggested: null,
    error: "",
  });
  return early;
}
