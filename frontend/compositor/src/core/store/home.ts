// THE PAGE'S HOME, its store (zustand): the home the page draws from, whether live updates are paused, the page's follow
// of it (features/layout/page-stream.ts) -- a view in React follows it with its hook; the page's modules read and set it as
// core/page/state.ts's `state.<field>`. (What the page lays out is the layout's store: ./layout.ts.)
//
// The home as the page follows it (home.watch, its changes made into it by @lighthouse/kit/home's followHome), handed to the
// page as a copy of its own, which the page's modules change as they take it (an actor's key, an app's words, a
// notification dismissed here) -- the follower's own never: the next change is made into it. Each object of a home made
// once into the page's: an object no change reached -- the same object in the next home, as applyHomePatch keeps it --
// handed as the same copy as before, so what compares the home's objects (React's checks, the old code's) sees what did
// not change.
import { create } from "zustand";
import type { PageHome, PageStream } from "../page/types";

export interface HomeState {
  home: PageHome | null;
  /** live updates paused */
  paused: boolean;
  stream: PageStream | null;
}

export const useHome = create<HomeState>()(() => ({ home: null, paused: false, stream: null }));

export class HomeCopies {
  private copies = new WeakMap<object, unknown>(); // each object of a home followed: the page's copy

  /** The page's copy of `value` (a home followed, or a part of one): made once for each object, every later home
   * handed the same. */
  copy<T>(value: T): T {
    if (value === null || typeof value !== "object") return value;
    const had = this.copies.get(value);
    if (had !== undefined) return had as T;
    const made = Array.isArray(value)
      ? value.map((item) => this.copy(item))
      : Object.fromEntries(Object.entries(value).map(([k, item]) => [k, this.copy(item)]));
    this.copies.set(value, made);
    return made as T;
  }
}
