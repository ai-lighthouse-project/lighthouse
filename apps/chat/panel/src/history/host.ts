// What the History view asks of what is around it -- the page today, Chat's frame once it moves there (DESIGN.md, "The
// end", step 4c) -- through this one narrow interface, which the page fills (app/links/views.ts). Its data it reaches
// through the page's `lighthouse` alone (data.ts, store.ts); what it draws with is its own and @lighthouse/ui's. Each method
// says what it becomes in a frame:
//
//   shown()     whether a pane shows History where it can be seen: Chat's own (its view), with the panel's
//               ui.mode "whole" (compact: minimized, out of sight)
//   paused()    whether the page is paused (its streams closed: nothing looked at again) -- no ui call: a frame's
//               streams are its own, and the compositor's pause is the page's; dropped there (never paused)
//   home()      the home as the page has it (each harness's label and where it saves a record: harness_info) -- the
//               system tier's home.watch (step 5), as the Sidebar reads it
//   records     what the Gatherer's model made, kept: list, get, delete, save a record -- Chat's backend, which keeps
//               them in its own data (apps/chat/backend's records.ts: `records`, `records/<id>`)
//
// What it does of itself, a frame must allow: a file saved (an export, a record downloaded: an <a download>, the
// sandbox's allow-downloads) and text copied (navigator.clipboard: the frame's clipboard-write). A link in what the model
// made is the page's to follow today (its document's click handler); in a frame the kit's, as ui.link.
import type { Home } from "../core/api/types";

/** A memory the model wrote, in a record of kind "memory" (kinds.ts's `memories`). */
export interface RecMemory {
  name: string;
  title: string;
  type: string;
  description: string;
  body: string;
}
/** Where a record was saved for a harness to read, and when (history.save's answer). */
export interface RecSaving {
  at: number;
  where: unknown;
  paths: string[];
}
/** What the Gatherer's model made of the history picked, as kept (a summary, memories, an AGENTS.md or a skill): the
 * view's own, written whole to Chat's backend (apps/chat/backend's records.ts), which keeps what it is given. */
export interface Rec {
  id: string;
  gatherer: string;
  kind: string;
  status: string;
  output: string;
  error: string | null;
  model: string | null;
  created: number;
  finished: number | null;
  /** the rows it was made of, as runs: [first, last] */
  rows: [number, number][];
  channels: string[];
  ask: string | null;
  messages: number;
  turns: number;
  dirs: string[];
  memories?: RecMemory[];
  saved?: RecSaving[];
}

/** Where the records are kept: list (a group's, newest first), get (one, or null), delete, save (one written whole -> it,
 * as kept). */
export interface HistRecords {
  list(gatherer: string): Promise<Rec[]>;
  get(id: string): Promise<Rec | null>;
  delete(id: string): Promise<void>;
  save(rec: Rec): Promise<Rec>;
}

export interface HistHost {
  shown(): boolean;
  paused(): boolean;
  home(): Home | null;
  readonly records: HistRecords;
}

const none: HistHost = {
  shown: () => false,
  paused: () => false,
  home: () => null,
  records: {
    list: async () => [],
    get: async () => null,
    delete: async () => {},
    save: async (rec) => rec,
  },
};

let host: HistHost = none;

/** The view's host: the page's (app/links/views.ts), or a test's. */
export const histHost = (): HistHost => host;

/** The host given (null: none -- nothing shown, nothing kept). */
export function setHistHost(h: Partial<HistHost> | null): void {
  host = { ...none, ...(h || {}) };
}
