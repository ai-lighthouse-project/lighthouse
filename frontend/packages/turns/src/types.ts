// What Chat's view is made of (DESIGN.md "Step 11b: the plan", phase 2): an agent's events as the system tier pages them
// (agents.events, agents.watch_events: AgentAPI's EventPage), what is the agent's own now beside them (agents.now:
// AgentAPI's AgentNow), and the view Chat draws (chat_view.py's, ported: view.ts).

/** A value of the events' JSON. */
export type Json = null | boolean | number | string | Json[] | { [k: string]: Json };
export type Obj = Record<string, unknown>;

// AgentAPI's types, generated from its data (lighthouse/agents/protocols/agent_api.json: ./agent_api.gen.ts): a part of a
// conversation's event as its harness's rules read it, with what the agent layer's reading says beside (a call's
// `label` and `writes`, a result's `spawned`); where a preview cut a body; an event; what ag withdrew; a model
// call; a page of an agent's events -- AgentAPI's EventPage
export type { Cut, Read, Sender, Withdrawn } from "./agent_api.gen.ts";
import type { AgentNow as Now, Event as SentEvent, EventPage, Part as SentPart } from "./agent_api.gen.ts";
/** A part as Chat keeps it: AgentAPI's, and a call's kind of work (work.ts's `doing`), worked out as it is read in
 * (agent.ts) -- an agent service before step 22.4c sent its own. */
export type Part = SentPart & { doing?: string; parent?: string; preview?: string };
export type Event = Omit<SentEvent, "parts"> & { parts: Part[] };
export type Page = Omit<EventPage, "events" | "source"> & { events: Event[]; source?: string | null };

/** What a page is asked for (agents.events' options). */
export interface PageAsk {
  after?: number;
  before?: number;
  types?: string[];
  skip?: string[];
  limit?: number;
  preview?: number;
  reads_after?: number;
  /** of each type named, its newest n alone (newest.ts's NEWEST) */
  newest?: Record<string, number>;
  /** each text sent once, put back as the page comes in (spans.ts) */
  spans?: boolean;
  /** of these types, no body cut (UNCUT: the records read whole) */
  uncut?: string[];
  /** the latest turn (before `before`) as Chat draws it: its n newest conversation events and what of the rest it
   * draws, whole, the rest outlined (the agent layer's drawn.py `tail`: step 36's (A)) */
  tail?: number;
  /** each turn's start beside the page (drawn.py's `opening_list`) */
  openings?: boolean;
  /** of the records, each whose message is stored with its words' digest (drawn.py's `stored_words`: step 36's B2) */
  digests?: boolean;
}

/** What is the agent's own now (agents.now: AgentAPI's AgentNow, generated -- its fields but its state's version, context
 * and recap, which the platform's agents.now leaves out; and `as_of`, which an agent service of before 10.2 never
 * sends, as left out). */
export type AgentNow = Omit<Now, "v" | "context" | "recap" | "as_of"> & { as_of?: number };

/** Where the events come from: the system tier's calls (production), or a test's or the differential's own. */
export interface Source {
  events(ask: PageAsk): Promise<Page>;
  body(row: number, path: (string | number)[]): Promise<unknown>;
}

/** harness_kit's Kind and Shape, as the parts carry them. */
export const Kind = {
  USER: "user",
  USER_COMMAND: "user_command",
  MID_TURN: "mid_turn",
  ASK_REPLY: "ask_reply",
  INTERRUPT: "interrupt",
  SKILL: "skill",
  AGENT_REPORT: "agent_report",
  PEER_MESSAGE: "peer_message",
  LOCAL_COMMAND: "local_command",
  COMMAND_OUTPUT: "command_output",
} as const;

export const Shape = {
  TODO: "todo",
  SKILL: "skill",
} as const;

/** A stream an agents source gives (the protocol's LighthouseStream): ended from this side; settled once it has ended. */
export interface Followed {
  close(): void;
  readonly done: Promise<unknown>;
}

/** Where an agent's events and its own now are read: the system tier's (@lighthouse/app/system's `system.of(lighthouse).agents`,
 * bound to no instance, as Chat's panels are), or anything that answers as it does. */
export interface Agents {
  /** A page of the agent's events (AgentAPI's EventPage). */
  events(channel: string, args: { group?: string } & Record<string, unknown>): Promise<unknown>;
  /** One body of its event of row `row`, whole: {value}. */
  eventBody(channel: string, row: number, path: unknown[], options: { group?: string }): Promise<unknown>;
  /** Its events as they are stored: items {page}, from the cursor `after`. */
  watchEvents(
    channel: string,
    args: { group?: string } & Record<string, unknown>,
    each: (item: Record<string, unknown>) => void,
  ): Followed;
  /** What is its own now: items {now}, at once and each time it changes. */
  now(channel: string, options: { group?: string }, each: (item: Record<string, unknown>) => void): Followed;
  /** A turn's files, without their lines, and its commands (AgentAPI's turn_files: turn-files.ts): {files, commands}. */
  turnFiles(channel: string, start: number, options: TurnFilesOptions): Promise<unknown>;
  /** One file of a turn's files, its sources with their lines (AgentAPI's turn_file): {path, sources}. */
  turnFile(channel: string, start: number, path: string, options: TurnFilesOptions): Promise<unknown>;
  /** What each of a run of turns did (AgentAPI's turn_counts): {counts: [{row, calls, replied}]}. */
  turnCounts(
    channel: string,
    starts: number[],
    options: { end?: number; left_out?: number[]; group?: string },
  ): Promise<unknown>;
}

/** A turn's span but its start, as the agent layer's turn reads take it (turn-files.ts's TurnSpan), with the group and
 * the session's directory. */
export interface TurnFilesOptions {
  next?: number;
  floor?: number;
  late?: number;
  left_out?: number[];
  cwd?: string;
  group?: string;
  /** which part of them (the agent layer's turn_files PARTS): "all" (the default), "head", "lines", "one", "files" */
  part?: FilesPart;
  first?: number;
  last?: number;
  index?: number;
}

/** A part of a turn's files and commands, as Chat asks for what it draws (the agent layer's turn_files, step 36):
 * "head" -- the latest 2 commands by their lines, those before by their kind alone; "lines" -- commands `first` to `last` by
 * their lines; "one" -- command `index` whole; "files" -- the files; "all" -- every one of them. */
export type FilesPart = "all" | "head" | "lines" | "one" | "files";
export const FILES_PARTS: readonly FilesPart[] = ["all", "head", "lines", "one", "files"];

/** What part of a turn's files and commands is asked for, and of which commands (keep.ts's `files`). */
export interface FilesAsk {
  part?: FilesPart;
  /** false: the head without the view's turns, but how many (`turns_count`) -- a pane that has them from its view's
   * stream (step 36's 2b) */
  turns?: boolean;
  first?: number;
  last?: number;
  index?: number;
}
