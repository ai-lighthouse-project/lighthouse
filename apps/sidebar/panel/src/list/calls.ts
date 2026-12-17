// WHAT THE LIST ASKS OF THE SERVER: the system tier's calls alone (DESIGN.md, "The end", step 11's port) -- `home`
// (home.seen; apps.list, a group's apps open), `organize` (agents.save, groups.*, folders.*, tasks.*, apps.rename, sleep,
// close) and `chat` (agents.rename, close, discard) -- through the page's own `lighthouse` here, the Sidebar's panel's in
// its frame: no route of the page's, no fetch of its own.
import type { JSONObject } from "@lighthouse/kit/lighthouse";
import { lighthouse } from "../frame/features";

/** The system tier, as the list calls it. */
export const sys = () => lighthouse.system;

/** A call's options, those given: `undefined` and null left out (none), as the calls take them. */
export const given = <T extends object>(o: T): { [K in keyof T]: NonNullable<T[K]> } =>
  Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null)) as {
    [K in keyof T]: NonNullable<T[K]>;
  };

/** A call's answer, as what the list reads of it. */
export const as = <T>(got: JSONObject | unknown): T => got as T;
