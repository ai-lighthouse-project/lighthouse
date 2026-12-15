// A WINDOW OF THE APP'S OWN FOR SOMETHING OF A PAGE'S (DESIGN.md, step 29): what main.ts's openWindow needs settled
// before it opens one -- since 29.3 a whole Lighthouse (its list, top bar and tabs), starting with something a platform's
// page took out of its window: an actor's pane or an app's panel, a screen tab taken off its bar (29.2), or a window's
// whole layout as it was kept, opened again after a relaunch (29.3) (the compositor's features/layout/windows.ts,
// through the preload's agApp.openWindow). Settled here: its spec, checked as it came from the page (the page reads it
// whole again, from the window's address: core/model/layout-window.ts); the window's address; and its place on the
// screen, from where the page said it goes. No Electron here.

/** What a window of its own starts with, as the page describes it -- an ITEM of a group's: its group, the item (an
 * actor's channel, an app's "app:<id>"), its task's key, and what else the page says of it (its view, its app, its
 * name...); a screen TAB: its id in the window it came from, and its layout (the tab and its tasks' records, as JSON);
 * or a window's layout KEPT (as JSON). Another kind is one more case here and in `windowSpecOf`. */
export type WindowSpec = (
  | { kind: "item"; group: string; item: string; task: string }
  | { kind: "tab"; tab: string; layout: string }
  | { kind: "kept"; layout: string }
) &
  Record<string, string>;
export type Bounds = { x: number; y: number; width: number; height: number };
/** How much of a window is around what it shows (its list, its bars), on each side, in its page's pixels. */
export type Around = { l: number; t: number; r: number; b: number };

const MAX_FIELD = 2000; // characters a field may have, at most
/** characters a layout may have, at most (the page's own limit: layout-window.ts's MAX_LAYOUT) */
export const MAX_LAYOUT = 200_000;
const MAX_FIELDS = 16;
/** The least a window of its own is made, in the screen's points: Chat's narrow form still whole in it. */
export const LEAST = { width: 360, height: 280 } as const;
/** The least a window of its own is opened at (29.3): wide enough for its list beside what it shows, never a phone's
 * page (the page's 760 px) as it opens -- the user may make it smaller. */
export const START = { width: 900, height: 560 } as const;

/** `raw` as a window's spec, if it is one: an object of strings alone, none too long (a layout, longer), of kind "item",
 * naming a group, an item and its task; of kind "tab", naming a tab and holding its layout; or of kind "kept", holding
 * a layout. Anything else: null (no window). */
export function windowSpecOf(raw: unknown): WindowSpec | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const entries = Object.entries(raw as Record<string, unknown>);
  if (entries.length > MAX_FIELDS) return null;
  const out: Record<string, string> = {};
  for (const [k, v] of entries) {
    if (v === undefined) continue;
    if (typeof v !== "string" || v.length > (k === "layout" ? MAX_LAYOUT : MAX_FIELD)) return null;
    out[k] = v;
  }
  if (out.kind === "kept") return out.layout ? (out as WindowSpec) : null;
  if (out.kind === "tab") return out.tab && out.layout ? (out as WindowSpec) : null;
  if (out.kind !== "item" || !out.group || !out.item || !out.task) return null;
  return out as WindowSpec;
}

/** The address of a window starting with `spec`, on the platform at `origin`: its page with the spec in its query. */
export const windowAddress = (origin: string, spec: WindowSpec): string =>
  `${origin}/?${new URLSearchParams({ window: JSON.stringify(spec) })}`;

/** Whether two specs start a window with the same thing: an item, a tab (a layout kept: never). */
export const sameSpec = (a: WindowSpec, b: WindowSpec): boolean =>
  a.kind === "item" && b.kind === "item"
    ? a.group === b.group && a.item === b.item
    : a.kind === "tab" && b.kind === "tab" && a.tab === b.tab;

const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const clamp = (v: number, lo: number, hi: number): number => Math.max(lo, Math.min(hi, v));

/** Where a window of its own goes on the screen, and how big its content is: `at` -- where the page said it goes,
 * {x, y, w, h} in its own pixels, from its viewport's top left -- in the screen's points (`content`: the asking window's
 * content's bounds on the screen; `zoom`: its page's), as a window of its own opens (`opening`) on `area` (the work area
 * of the display there). */
export function placeOf(at: unknown, content: Bounds, zoom: number, area: Bounds): Bounds {
  const a = (at && typeof at === "object" ? at : {}) as Record<string, unknown>;
  const z = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
  const b = { x: content.x + num(a.x) * z, y: content.y + num(a.y) * z, width: num(a.w) * z, height: num(a.h) * z };
  return opening(b, area);
}

/** `b` as a window of its own opens: whole points, at least START (no more than `area` has room for, nor less than
 * LEAST), kept whole on `area`. */
export function opening(b: Bounds, area: Bounds): Bounds {
  const width = Math.round(clamp(Math.max(b.width, START.width), LEAST.width, Math.max(LEAST.width, area.width)));
  const height = Math.round(clamp(Math.max(b.height, START.height), LEAST.height, Math.max(LEAST.height, area.height)));
  const x = Math.round(clamp(b.x, area.x, area.x + Math.max(0, area.width - width)));
  const y = Math.round(clamp(b.y, area.y, area.y + Math.max(0, area.height - height)));
  return { x, y, width, height };
}

/** How far down and right of the window it is opened from a new window goes (29.7), as a browser's does. */
export const CASCADE = 24;

/** (29.7) Where a window opened from a menu or a link goes -- `from`: the bounds of the window it is opened from (out of
 * full screen: its normal ones), in the screen's points -- as a browser's new window does: as big as that one, CASCADE
 * down and right of it, made smaller to stay whole on `area` (the work area of that one's display), at least START. */
export function nextTo(from: Bounds, area: Bounds): Bounds {
  const x = from.x + CASCADE,
    y = from.y + CASCADE;
  const width = Math.min(from.width, area.x + area.width - x),
    height = Math.min(from.height, area.y + area.height - y);
  return opening({ x, y, width, height }, area);
}

/** `b` -- where what a window shows goes, in the screen's points -- with `around` it (in its page's pixels, `zoom` its
 * page's): where the window goes. */
export function grownBy(b: Bounds, around: Around, zoom: number): Bounds {
  const z = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
  const l = around.l * z,
    t = around.t * z;
  return { x: b.x - l, y: b.y - t, width: b.width + l + around.r * z, height: b.height + t + around.b * z };
}

/** `raw` as how much is around what a window shows, if it is that: four sizes, none less than nothing nor huge (none:
 * nothing around). */
export function aroundOf(raw: unknown): Around {
  const r = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const side = (v: unknown) => clamp(num(v), 0, 4000);
  return { l: side(r.l), t: side(r.t), r: side(r.r), b: side(r.b) };
}
