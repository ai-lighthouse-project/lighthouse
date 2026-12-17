// A LIGHTHOUSE INSTANCE'S NAME (DESIGN.md "Step 34"): this home -- "This Lighthouse", its machine's name `local` -- or a
// client of it by its name, its kind the detail after it (instances.ts's offers, executors.ts's picker). Apart from
// both, so each imports it and neither the other. Only the home's machines as the home read lists them.
import type { Schemas } from "./types";

/** This home's own machine's name, as calls and the home read say it. */
export const LOCAL = "local";

type Home = {
  machines?: readonly Schemas["MachineSeen"][] | null;
  /** this Lighthouse instance as its server lists it (the home read's `this_instance`): its alias and its machine */
  this_instance?: { id?: string; name: string; machine: string } | null;
};

/** What this home is called where an instance is meant. */
export const THIS_LIGHTHOUSE = "This Lighthouse";

/** An instance's kind: this home (the server), a full client, or a backend-only one. */
export type InstanceKind = "server" | "full client" | "backend-only client";

/** (machines 1.8, step 34c) Whether a full client `name` runs a window onto this home's page -- where an agent can run
 * (absent from the home: yes). */
export const windowed = (home: Home | null | undefined, name: string): boolean =>
  home?.machines?.find((m) => m.name === name)?.window !== false;

/** The kind of instance `name` (none, or `local`: this home's own). */
export function kindOf(home: Home | null | undefined, name: string | null | undefined): InstanceKind {
  if (!name || name === LOCAL) return "server";
  return home?.machines?.find((m) => m.name === name)?.client === true ? "full client" : "backend-only client";
}

/** Instance `name` as said: This Lighthouse for this home's own, any other by its name. */
export const instanceName = (name: string | null | undefined): string =>
  !name || name === LOCAL ? THIS_LIGHTHOUSE : name;

/** A client as a pick says it: its alias, then its machine's name as its description ("mac-full · laptop-1"; the machine
 * left out where it is not known, or is the alias itself). */
export const aliasOn = (alias: string, machine: string | null | undefined): string =>
  machine && machine !== alias ? `${alias} · ${machine}` : alias;

/** This home's own instance as a pick says it: where its server lists it as a client (the home read's
 * `this_instance`), by its alias and machine as any other client is; a whole home's own, This Lighthouse. */
export const thisInstanceLabel = (home: Home | null | undefined): string =>
  home?.this_instance?.name ? aliasOn(home.this_instance.name, home.this_instance.machine) : THIS_LIGHTHOUSE;

/** Instance `name` with its kind after it -- "This Lighthouse", "mac-client · a full client", "box · a backend-only
 * client" -- as a pick offers it. */
export function instanceLabel(home: Home | null | undefined, name: string | null | undefined): string {
  const kind = kindOf(home, name);
  if (kind === "server") return thisInstanceLabel(home);
  return `${instanceName(name)} · a ${kind}${kind === "full client" && !windowed(home, name as string) ? ", no window" : ""}`;
}
