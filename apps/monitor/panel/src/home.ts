// THE HOME, as the Monitor follows it: the system tier's home.watch, of the fields it reads alone (TOPICS), followed by
// @lighthouse/kit/home's followHome -- the home whole first, then its changes made into it, each actor given its key; one
// that doesn't fit, or the stream's end, the home whole again (at once; a second later).
import { followHome as follow, type Watching } from "@lighthouse/kit/home";
import type { Home } from "./types";

/** The home's fields the Monitor reads (home.watch's `topics`): the groups and their actors; the reader's choices of
 * them -- hidden, named, saved, filed in folders --; what the reader has seen (an actor's Finished); the harnesses'
 * names and marks. */
export const TOPICS = ["gatherers", "saved", "nodes", "items", "seen", "harness_info"];

/** The home followed: fn(home) with each one made -> what stops it. */
export function followHome(lighthouse: Watching, fn: (home: Home) => void): () => void {
  const f = follow<Home>(lighthouse, TOPICS, fn);
  return () => f.stop();
}
