// The type filter the lists of an actor's history and context share (Details' context, the Messages view): the reader's
// choice, kept in this browser. What an item is, as those lists say it -- its type, its group, their names and colours --
// is @lighthouse/ui's items.ts, re-exported here for the page's modules that name it from here.
import { create } from "zustand";
import * as prefs from "../prefs";

export * from "@lighthouse/ui/items";

// -4: system/developer messages and the preamble hidden by default
export const SHOWN_KEY = "ag-platform-shown-types-4";

function shownAtFirst(): Set<string> {
  const v = prefs.list(SHOWN_KEY);
  return v ? new Set(v.map(String)) : new Set(["user_message", "agent_message", "gatherer"]);
}

export interface Shown {
  /** the types the lists show: the reader's choice, kept in this browser; by default the conversation -- user and
   * assistant messages, and the Gatherer's */
  types: ReadonlySet<string>;
  toggle(type: string): void;
}

/** Which types the context's and the Messages view's lists show (the chips). */
export const useShown = create<Shown>()((set, get) => ({
  types: shownAtFirst(),
  toggle(type) {
    const types = new Set(get().types);
    if (types.has(type)) types.delete(type);
    else types.add(type);
    prefs.keep(SHOWN_KEY, [...types]);
    set({ types });
  },
}));
