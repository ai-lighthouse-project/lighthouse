// Contributions (protocol 1.4): what an app adds to the shared screen without a panel -- its manifest's [[commands]],
// [[menus]], [[badges]] and [[status]] -- at Lighthouse's own contribution points, a fixed list (data/contributions.json;
// the interface's README, "Contributions"). Drawn by whoever owns the place (the compositor's own: the top bar, the
// palette, tabs, panels' frames; a first party app's: the Sidebar's actor menus and badges, Chat's pane menu,
// Notifications' actions), which reads them through the system tier (contributions.watch) and runs a command the user
// picks (commands.run). lighthouse_interface's contributions.py, in TypeScript, but for a `when` itself: when.ts's.
//
//   POINTS                    {point: Point}: each point's target (what a command picked there is given) and facts
//                             (what a [[menus]] entry's `when` may test)
//   MENU_POINTS               the points a [[menus]] entry may name
//   whenRefusal(text, point)  why `text` is no `when` at `point`, or ""
//   targetOf(point, target)   the target, checked to be of its point's shape (an "invalid" LighthouseError otherwise):
//                             {point, ...}
//   answeredLink(app, answer) the place in its own app a command's answer names ({link: "ag://<app>/..."}), which
//                             whoever ran it opens, as a click on that link (a picker in the app's panel); else null
import { failure } from "./errors.ts";
import { CONTRIBUTIONS_DATA } from "./interface.gen.ts";
import { cpCompare, pyRepr, pyType } from "./py.ts";
import { factsOf, parseWhen } from "./when.ts";

/** A contribution point: its name, whether a [[menus]] entry may name it, who draws it, what it is, what a command
 * picked there is given (its target: key -> type, besides `point`), and the facts a `when` there may test (fact ->
 * type). */
export interface Point {
  readonly name: string;
  readonly menu: boolean;
  readonly drawn_by: string;
  readonly doc: string;
  readonly target: Readonly<Record<string, string>>;
  readonly facts: Readonly<Record<string, string>>;
}

/** The points, as data/contributions.json has them. */
export const POINTS: Readonly<Record<string, Point>> = Object.fromEntries(
  Object.entries(CONTRIBUTIONS_DATA.points).map(([name, p]) => [
    name,
    {
      name,
      menu: !!p.menu,
      drawn_by: p.drawn_by,
      doc: p.doc,
      target: { ...p.target } as Record<string, string>,
      facts: Object.fromEntries(Object.entries(p.facts).map(([f, t]) => [f, (t as readonly string[])[0]])),
    },
  ]),
);
export const MENU_POINTS: readonly string[] = Object.values(POINTS)
  .filter((p) => p.menu)
  .map((p) => p.name);

const JSON_TYPES: Readonly<Record<string, (v: unknown) => boolean>> = {
  string: (v) => typeof v === "string",
  integer: (v) => typeof v === "bigint" || (typeof v === "number" && Number.isInteger(v)),
  number: (v) => typeof v === "number" || typeof v === "bigint",
  boolean: (v) => typeof v === "boolean",
  array: (v) => Array.isArray(v),
  object: (v) => !!v && typeof v === "object" && !Array.isArray(v),
};

/** Why `text` is no `when` at `point` -- not one, or naming a fact the point has none of -- or "": it is one. */
export function whenRefusal(text: unknown, point: string): string {
  let facts: string[];
  try {
    facts = factsOf(parseWhen(text as string));
  } catch (e) {
    return (e as Error).message;
  }
  const known = Object.keys(POINTS[point]?.facts ?? {});
  const unknown = facts.filter((f) => !known.includes(f));
  if (unknown.length) return `${unknown.join(", ")}: not a fact of ${point} (its facts: ${known.join(", ") || "none"})`;
  return "";
}

/** `target` -- what a command was picked on -- checked to be of `point`'s shape: {point, and each of its target's keys,
 * of its type}, no other key. Throws an "invalid" LighthouseError, saying why. */
export function targetOf(point: string, target: unknown): Record<string, unknown> {
  const p = Object.hasOwn(POINTS, point) ? POINTS[point] : undefined;
  if (!p) throw failure("invalid", `${pyRepr(point)}: not a contribution point (${Object.keys(POINTS).join(", ")})`);
  if (!target || typeof target !== "object" || Array.isArray(target))
    throw failure("invalid", `a target is an object, {point, ...}, not ${pyType(target)}`);
  const t = target as Record<string, unknown>;
  const given = Object.hasOwn(t, "point") ? t.point : point;
  if (given !== point) throw failure("invalid", `a target of ${pyRepr(t.point)}, not of ${pyRepr(point)}`);
  const extra = Object.keys(t).filter((k) => k !== "point" && !Object.hasOwn(p.target, k));
  if (extra.length)
    throw failure(
      "invalid",
      `${point}'s target has no ${extra.sort(cpCompare).join(", ")} (it has: ${Object.keys(p.target).join(", ") || "nothing"})`,
    );
  const out: Record<string, unknown> = { point };
  for (const [key, kind] of Object.entries(p.target)) {
    const v = t[key];
    if (v === null || v === undefined || !JSON_TYPES[kind](v))
      throw failure("invalid", `${point}'s target: ${key} is ${kind}`);
    out[key] = v;
  }
  return out;
}

/** The link a command's `answer` names -- {link: "ag://<app>/<path>"}, a place in its own app `app` -- for whoever ran
 * it to open, as a click on that link opens it; null: none, or a link to anything but a place in that app. */
export function answeredLink(app: string, answer: unknown): string | null {
  const link = answer && typeof answer === "object" ? (answer as Record<string, unknown>).link : null;
  return typeof link === "string" && link.startsWith(`ag://${app}/`) ? link : null;
}
