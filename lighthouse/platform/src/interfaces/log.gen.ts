// log 2.1's types, as its answers carry them in JSON: GENERATED from lighthouse/core/log/log.json
// by `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).
// Each record an interface of its fields: one that may be left out optional (`?`), one that may be null
// `| null`; an enum its values; a union of records its members, each naming itself by its `tag`.

/** a property an event type declares */
export interface PropertyDecl {
  name: string;
  required?: boolean;
  /** its values and the event's id identify a stored event */
  identifies?: boolean;
}

/** an event type, as a writer declares it */
export interface EventTypeDecl {
  name: string;
  properties?: PropertyDecl[] | null;
}

/** what `open` did */
export interface Opened {
  /** the file was made by this service (said once) */
  created: boolean;
}

/** the types declared */
export interface Declared {
  /** each type's id, by name */
  types: Record<string, number>;
  /** the properties added: a column of events (and of each table of `also`) each */
  new: string[];
}

/** the events stored */
export interface Inserted {
  /** each event's row, in the order given; null: stored already (or revived) */
  rows: (number | null)[];
  /** the rows of events withdrawn before and sent again: revived */
  kept: number[];
}

/** how many events were withdrawn now (not already) */
export interface Withdrawn {
  withdrawn: number;
}

/** how many events took the provider's count */
export interface Counted {
  events: number;
}

/** one stored event, whole */
export interface Body {
  row: number;
  type: string;
  event_id: string | null;
  payload_json: string;
  text: string | null;
  tokens: number | null;
  inserted_at: string;
  /** its properties that have a value */
  properties: Record<string, unknown>;
}

/** a page of rows, oldest first (each as `body` gives it, less payload_json) */
export interface Rows {
  rows: Record<string, unknown>[];
}

/** what one commit wrote, told to every follower after it committed: `kind` "rows" (stored: `row` the last, `first`,
 * `count`, their `properties`), "revived" and "withdrawn" (`rows`, `properties`), "counts" (`events`, `properties`),
 * "types" (`types`, `new`: the properties added); `tag` the writer's own words (`{"gatherer": group}`), `db` the
 * database
 */
export interface Change {
  kind: string;
  db: string;
  tag?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface SyncAck {
  through: number;
}

export interface SyncEntry {
  position: number;
  instance: string;
  sequence: number;
  row: number;
}

export interface SyncPage {
  entries: SyncEntry[];
}
