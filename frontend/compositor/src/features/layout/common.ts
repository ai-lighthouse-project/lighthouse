// WHAT THE LAYOUT'S MODULES SHARE of the page: its state, the panes' and panels' records (the frame host's), whether it
// is a snapshot and how many panes fit, the page's parts that read the home drawn again, an actor's status, whether a
// place is an actor's -- and an app's panel made (the apps' host's AppPane), for an app the host found.
import { frames as hostFrames } from "../../core/page/frames";
import { MAX_PANES, SNAPSHOT, state as pageState } from "../../core/page/state";
import { AppPane, type AppInfo, type PaneHooks, type PanelLook } from "../apps/host";
import { statusOf as homeStatusOf } from "./home";
import { homeDrawn } from "./home-drawn";
import type { Actor, AppFrame, AppManifest, At, Frames, Gatherer, Instance, PageState, Status } from "./types";

/** The page's state (core/page/state.ts's), as the layout reads it. */
export const state = pageState as unknown as PageState;
/** The panes' and panels' records, the frame host's (core/page/frames.ts), as the layout reads them. */
export const frames = hostFrames as unknown as Frames;
/** An app's panel made (the apps' host's AppPane), for app `app` the host found, its instance `instance`: its element
 * in `place` (the frame host's, kept there till it goes: `destroy`), as `look` says it is as it is made. */
export const newPanel = (
  app: AppManifest,
  instance: Instance,
  hooks: PaneHooks,
  place: Element,
  look: PanelLook = {},
): AppFrame => new AppPane(app as AppInfo, instance, hooks, place, look) as unknown as AppFrame;

/** Whether the page is a snapshot (its data inside it, no server), and how many actors' panes fit side by side. */
export const snap = (): boolean => !!SNAPSHOT;
export const maxPanes = (): number => MAX_PANES;
/** The page's parts that read the home drawn again (home-drawn.ts): the top bar's counts, the work area's blocks, the
 * screen tabs' marks. */
export const renderAgents = (): void => homeDrawn();
/** A gatherer of the home now, by its name. */
export const gathererNamed = (name: string): Gatherer | null =>
  state.home?.gatherers.find((x) => x.name === name) ?? null;
/** An actor's status, as the list says it (home.ts's, @lighthouse/ui/home's rules). */
export const statusOf = (a: Actor): Status => homeStatusOf(a);
/** Whether `sel` is actor `c` of `g`. */
export const isAt = (
  sel: At | readonly [string | null, string | null] | null | undefined,
  g: string,
  c: string | null,
) => !!sel && sel[0] === g && sel[1] === c;
