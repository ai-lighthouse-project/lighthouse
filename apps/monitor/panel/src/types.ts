// What the Monitor reads of the home (home.watch's, of the fields it follows: home.ts's TOPICS): the server's own types,
// generated from its schema (@lighthouse/ui's home/types.gen.ts, named by @lighthouse/ui/home/types' Schemas) -- each actor
// given its key (home.ts) -- and of an actor's latest turn (its backend's `cards`: backend/src/cards.ts's `card`).
import type { Folder, Schemas } from "@lighthouse/ui/home/types";
import type { Work } from "@lighthouse/ui/stage/model";

/** A session the platform started or keeps (sessions.py's). */
export type Session = Schemas["Session"];
/** What an actor waits on the reader for (the home's `asking`). */
export type Ask = Schemas["AskView"];
/** An actor of a group, as the home has it -- and its key, its group and channel (home.ts gives it). */
export type Actor = Schemas["Actor"] & { key?: string };
/** A group (gatherer) and its actors: one on its own (`alone`) a group of one. */
export type Gatherer = Omit<Schemas["Gatherer"], "agents"> & { agents: Actor[] };
/** A folder of the list's tree. */
export type { Folder };
/** A harness, as the home describes it (its harness_info): its name for a person, its mark (an SVG). */
export type Harness = Schemas["HarnessInfo"];
/** The home's fields the Monitor follows (home.ts's TOPICS), and `now` (the server's clock). */
export type Home = Omit<
  Partial<Pick<Schemas["Home"], "now" | "saved" | "nodes" | "items" | "seen" | "harness_info">>,
  "gatherers"
> & { gatherers: Gatherer[] };

/** What its backend read of an actor's turn (`cards`: backend/src/cards.ts's `card`): {turns: 0} before its first message, {error} where
 * it could not be read. */
export interface MonData {
  gatherer?: string;
  channel?: string;
  turns?: number;
  /** when its latest turn began */
  at?: number | null;
  asked?: string | null;
  more?: number;
  said?: string | null;
  now?: { kind: string; text?: string | null } | null;
  work?: Work;
  steps?: { text: string; running: boolean; error: boolean }[];
  calls?: number;
  files?: Record<string, number>;
  error?: string;
}

/** A status as the list says it: [its class, its word] ("running", "Running"). */
export type Status = readonly [cls: string, label: string];
