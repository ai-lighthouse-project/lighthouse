// THE APPS FOUND, as the page has them (the system tier's apps.list, on the page's own connection): read, and read again
// as they change; the apps the reader opens in a task (`found`) and those drawing a place of the screen's own
// (`slotted`: 1.4's slots, Chat's every agent's pane); an app's instances for a group, an actor's (apps.list of the
// group), one opened (apps.open); which take an intent (one started with an agent of its own: the system tier's
// apps.start). The host's (host.ts re-exports them: the other features' `appHost`).
import type { JSONObject } from "@lighthouse/kit/lighthouse";
import type { AppListed, Apps, Instance } from "../../core/model/types";
import { lighthouse } from "../../core/features";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { shownOrigin } from "./through-page";
export { movedPane, type Moved } from "./links"; // (1.23: a pane's instance moved to another machine)

type AppInfo = AppListed;
type Listed = Apps;

let listed: Listed = { apps: [], broken: [], instances: [], attached: {} };
/** The apps found, and -- `group` named -- its open instances, the agents attached to each, its tasks (apps.list):
 * each app's origin as this page frames it (through-page.ts: through the page's port, where it chose that). */
const list = async (group?: string): Promise<Listed> => {
  const got = (await lighthouse.system.apps.list(group ? { group } : {})) as unknown as Listed;
  return { ...got, apps: got.apps.map((a) => (a.origin ? { ...a, origin: shownOrigin(a.origin) } : a)) };
};
let first: Promise<AppInfo[]> | null = null, // the first read of the apps found
  readOnce = false;

/** The apps found, read again (the gatherer's instances too, given one). */
export function load(gatherer?: string): Promise<AppInfo[]> {
  const read = (async () => {
    try {
      listed = await list(gatherer);
    } catch {
      listed = { apps: [], broken: [], instances: [], attached: {} };
    }
    readOnce = true;
    return listed.apps;
  })();
  first ??= read;
  return read;
}
/** Whether the apps have been read once (Chat's among them: what draws the agents' panes). */
export const readYet = (): boolean => readOnce;
/** A place of the screen's own an app draws in (its manifest's `[panel] slot`, a first party app's), else null: a panel
 * of a task, as any app's. */
const slotOf = (a: AppInfo): string | null => (a.slot && a.slot !== "panel" ? a.slot : null);
/** The apps found that the reader opens (in a task: those of no slot of the screen's own). */
export const found = (): AppInfo[] => listed.apps.filter((a) => !slotOf(a));
/** (1.4) The apps found that draw a place of the screen's own -- the side, the overlay, the corner, a new tab, every
 * agent's pane (Chat's) -- each its `slot`. */
export const slotted = (): AppInfo[] => listed.apps.filter((a) => !!slotOf(a));
/** The app in slot `slot` ("agent": Chat), if found. */
export const inSlot = (slot: string): AppInfo | null => listed.apps.find((a) => slotOf(a) === slot) || null;
/** Once the apps found have been read (the page's start reads them; read now if nothing has): till then none found is
 * not none installed -- a reload's home can come first. */
export const loaded = (): Promise<unknown> => first ?? load();
export const named = (name: string): AppInfo | undefined => listed.apps.find((a) => a.name === name);

/** The app's instance for a gatherer and folder (the open one, where it has one per folder), `channel` attached (an
 * app that joins tasks). `reuse`: of an app with any number, one open at `folder` and in no task, if there is one.
 * `machine`: on that machine (step 23: the app placed there; refused, saying so, where it isn't) -- none, or "local":
 * this one. */
export const open = async (
  app: string,
  gatherer: string,
  folder: string | null,
  channel?: string | null,
  reuse = false,
  machine: string | null = null,
): Promise<Instance> =>
  (await lighthouse.system.apps.open(app, gatherer, {
    ...(folder ? { folder } : {}),
    ...(channel ? { channel } : {}),
    ...(reuse ? { reuse } : {}),
    ...(machine && machine !== LOCAL ? { machine } : {}),
  } as JSONObject)) as unknown as Instance;

/** A group's apps as the host lists them: its open instances, the agents attached to each, its tasks (the list's read of
 * them; null: not read). */
export const groupApps = (gatherer: string): Promise<Listed | null> => list(gatherer).catch(() => null);

/** The instance, if it is still open in its gatherer. */
export async function instanceOf(app: string, gatherer: string, id: string): Promise<Instance | null> {
  const got = await groupApps(gatherer);
  return (got && got.instances.find((i) => i.id === id && i.app === app)) || null;
}

/** The instances an agent (gatherer, channel) is attached to, as the host has them (read at most once a second). */
const attachedRead = new Map<string, { at: number; got: Promise<Listed | null> }>();
export async function attachedTo(gatherer: string, channel: string): Promise<Instance[]> {
  let r = attachedRead.get(gatherer);
  if (!r || Date.now() - r.at > 1000) {
    r = { at: Date.now(), got: groupApps(gatherer) };
    attachedRead.set(gatherer, r);
  }
  const got = await r.got;
  return got ? got.instances.filter((i) => (got.attached[i.id] || []).includes(channel)) : [];
}

/** The app that takes an intent of `kind` (for open-file: a file of that media type): one that names the type first,
 * else one that takes any -- the first found of each. */
export function handler(kind: string, mediaType?: string): AppInfo | undefined {
  return handlers(kind, mediaType)[0];
}

/** Every app that takes an intent of `kind`, in the order they are asked: those that name the type first, then those
 * that take any. */
export function handlers(kind: string, mediaType?: string): AppInfo[] {
  const names = (t: string) =>
    mediaType !== undefined && (t === mediaType || (t.endsWith("/*") && mediaType.startsWith(t.slice(0, -1))));
  return [
    ...listed.apps.filter((a) => a.handles.some((h) => h.intent === kind && h.types.some(names))),
    ...listed.apps.filter((a) => a.handles.some((h) => h.intent === kind && !h.types.length)),
  ];
}
