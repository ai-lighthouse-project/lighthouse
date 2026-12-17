// THE HOME, as the Sidebar follows it: the system tier's home.watch of the fields the list reads (TOPICS), by
// @lighthouse/kit/home's followHome -- the home whole first, then its changes made into it, each actor keyed; each home
// taken by the list (seen.ts's takeHome: what the reader has seen, its apps where the home has them now) and the list
// drawn from it. Its first stream the one the panel's head asked as its script loaded (index.html: `early`), adopted.
import { followHome, type EarlyWatch, type HomeFollow } from "@lighthouse/kit/home";
import type { PageHome } from "../list/link";
import { lighthouse } from "./features";
import { TOPICS } from "./topics";

/** The home followed: fn(home) with each one made, `early` (the head's home.watch) first -> its follower (again, stop). */
export const followTheHome = (fn: (home: PageHome) => void, early?: EarlyWatch | null): HomeFollow<PageHome> =>
  followHome<PageHome>(lighthouse as never, TOPICS, fn, { adopt: early });
