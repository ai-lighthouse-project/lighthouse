// The errors a session of the database service throws (db_client.ts, which exports them too).
import { DB_DOWN, DB_TRANSACTION_LOST } from "../../shared/store.ts";

/** The service does not answer: it is not running, or is starting again. */
export class DbDownError extends Error {
  readonly code = DB_DOWN;
}

/** The transaction was rolled back, not by its client: nothing of it was committed; run it again. */
export class TransactionLostError extends Error {
  readonly code = DB_TRANSACTION_LOST;
}

/** An SQLite error, as node:sqlite throws one. */
export class SqliteError extends Error {
  readonly code = "ERR_SQLITE_ERROR";
  readonly errcode: number;
  readonly errstr: string;
  /** What the service said of its refusal beyond SQLite's words ({unavailable: "database"}: store.ts's
   * `serverNotReached`). */
  readonly details: { unavailable?: string };
  constructor(message: string, errcode: number, errstr: string, details: { unavailable?: string } = {}) {
    super(message);
    this.errcode = errcode;
    this.errstr = errstr;
    this.details = details;
  }
}
