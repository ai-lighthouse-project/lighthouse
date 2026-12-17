// (37.3a, DESIGN.md "Step 37": acting after the call is over) GRANTS: what lets the lighthouse app act for an agent once the
// call that asked it is over -- a watch's news told ("tell W of T's end, once": actors_when), a subagent closed once it
// has answered (actors_new --subagent), the asker closed once its turn is over (actors_close of itself). Each is minted
// while the asking call is answered (for_apps.ts: its asker the one whose call it is, never one the app names) -- or, the
// one other place, by the handover of a watch kept in the agent layer before 37.3b (`handOver`: from the stored watch's
// own watcher and target, once per old watch) -- and is this platform's record, the authority: the app holds only an
// unguessable token for it, which the platform keeps hashed (never in clear, never shown to agents).
//
// Table `grants` of lighthouse.db, one row a grant, kept once used or revoked (a replay after a restart refused as before):
//
//     id          its number
//     token_hash  SHA-256 of its token (hex)
//     app         the app it was minted for: the only one that may present it
//     act         TELL_END, CLOSE_ANSWERED or CLOSE_SELF
//     asker       the agent it acts for: the watcher told, the starter, the agent closing itself
//     target      the agent it is about: the one watched, the subagent, the asker itself
//     source      "call" (minted in the asking call) or "handover"
//     handed      the old watch's number, handed over (once each)
//     acked       1 once the app said it keeps a handed-over grant's token (`handedOver`): not minted again
//     minted_at, claimed_at, used_at, revoked_at   (seconds since the epoch) -- claimed: a use under way (`claim`),
//                 another refused until it is `done` or given back (`release`; one left claimed CLAIM_STALE seconds
//                 claimable again: its app went mid-way)
//     why         why it was revoked
//
// A grant is refused -- said, never acted on otherwise -- presented by another app, for another act or target than its
// row's, used, revoked, or unknown. Revoked: withdrawn by its asker (`revoke`: actors_unwatch), its asker or target
// discarded (shared/store.ts's `discardActor`: closed is not discarded -- a watch on one that closes fires), and a
// subagent's CLOSE_ANSWERED once the user has touched it (for_apps.ts, as it is used).
import crypto from "node:crypto";
import type { SqlDb } from "../shared/store.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { Store } from "../shared/store.ts";

export const OWNER = "agents";
export const TABLE = "grants";
export const TELL_END = "tell_end";
export const CLOSE_ANSWERED = "close_answered";
export const CLOSE_SELF = "close_self";
export const ACTS = [TELL_END, CLOSE_ANSWERED, CLOSE_SELF] as const;
export type Act = (typeof ACTS)[number];
/** seconds a use may stay claimed before another may claim it (its app went mid-way) */
export const CLAIM_STALE = 120;
/** Why a claim is refused while another use of the grant stands (until it is done, given back or stale). */
export const UNDER_WAY = "a use of it is under way";

export const SCHEMA = `CREATE TABLE IF NOT EXISTS grants (
    id          INTEGER PRIMARY KEY,
    token_hash  TEXT NOT NULL UNIQUE,
    app         TEXT NOT NULL,
    act         TEXT NOT NULL,
    asker       TEXT NOT NULL,
    target      TEXT NOT NULL,
    source      TEXT NOT NULL,
    handed      INTEGER,
    acked       INTEGER NOT NULL DEFAULT 0,
    minted_at   REAL NOT NULL,
    claimed_at  REAL,
    used_at     REAL,
    revoked_at  REAL,
    why         TEXT
)`;
const INDEXES = [
  "CREATE INDEX IF NOT EXISTS grants_asker ON grants (asker)",
  "CREATE INDEX IF NOT EXISTS grants_target ON grants (target)",
  "CREATE INDEX IF NOT EXISTS grants_handed ON grants (handed)",
];

/** A grant as its row says it. */
export interface Grant {
  id: number;
  app: string;
  act: Act;
  asker: string;
  target: string;
  source: string;
  handed: number | null;
  acked: boolean;
  minted_at: number;
  claimed_at: number | null;
  used_at: number | null;
  revoked_at: number | null;
  why: string | null;
}

/** A watch kept in the agent layer, handed over (`handOver`): its number there, watcher and target. */
export interface Handed {
  id: number;
  watcher: string;
  target: string;
}

const hash = (token: string): string => crypto.createHash("sha256").update(token).digest("hex");
const refused = (why: string): AppError => new AppError(`grant refused: ${why}`, 403, "refused");

function grantOf(r: Record<string, unknown>): Grant {
  return {
    id: Number(r.id),
    app: String(r.app),
    act: String(r.act) as Act,
    asker: String(r.asker),
    target: String(r.target),
    source: String(r.source),
    handed: r.handed === null || r.handed === undefined ? null : Number(r.handed),
    acked: Boolean(r.acked),
    minted_at: Number(r.minted_at),
    claimed_at: r.claimed_at === null ? null : Number(r.claimed_at),
    used_at: r.used_at === null ? null : Number(r.used_at),
    revoked_at: r.revoked_at === null ? null : Number(r.revoked_at),
    why: r.why === null ? null : String(r.why),
  };
}

export class Grants {
  private store: Store;
  private now: () => number;
  private readonly watchesChanged: (asker: string) => void;

  constructor(
    store: Store,
    now: () => number = () => Date.now() / 1000,
    watchesChanged: (asker: string) => void = () => {},
  ) {
    this.store = store;
    this.now = now;
    this.watchesChanged = watchesChanged;
    store.declare({
      name: TABLE,
      owner: OWNER,
      statements: [SCHEMA, ...INDEXES],
      onDiscard: (db, _group, actor) => this.revokedIn(db, actor, "discarded"),
    });
  }

  /** A grant minted for `app` to do `act` for `asker` about `target` -> its token (said to the app alone). */
  mint(app: string, act: Act, asker: string, target: string): string {
    if (!ACTS.includes(act)) throw new AppError(`${act}: not an act a grant is for (${ACTS.join(", ")})`);
    const token = `g1_${crypto.randomBytes(16).toString("base64url")}`;
    this.store.transaction(OWNER, [TABLE], (db) => this.insert(db, token, app, act, asker, target, "call", null));
    return token;
  }

  /** (37.3b) The watches kept in the agent layer, handed over to `app`: a TELL_END grant minted for each from its own
   * watcher and target -- once per old watch: one minted before and not yet kept by the app (`handedOver`) revoked
   * and minted anew (the app went before it kept it), one it keeps minted no more; and one handed over before, not
   * kept, that the agent layer no longer hands out (told there once its hand-out ran out, or dropped) revoked -- one
   * owner at every moment -> [{id, token}] of those minted. */
  handOver(app: string, watches: readonly Handed[]): { id: number; token: string }[] {
    return this.store.transaction(OWNER, [TABLE], (db) => {
      const out: { id: number; token: string }[] = [];
      const now = this.now();
      const revoke = (id: unknown, why: string) =>
        db.prepare("UPDATE grants SET revoked_at = ?, why = ? WHERE id = ?").run(now, why, id as number);
      const handing = new Set(watches.map((w) => w.id));
      const unkept = db
        .prepare(
          "SELECT id, handed FROM grants WHERE app = ? AND act = ? AND source = 'handover' AND handed IS NOT NULL " +
            "AND acked = 0 AND revoked_at IS NULL AND used_at IS NULL",
        )
        .all(app, TELL_END) as { id: number; handed: number }[];
      for (const r of unkept) if (!handing.has(Number(r.handed))) revoke(r.id, "no longer handed out");
      for (const w of watches) {
        const was = db.prepare("SELECT * FROM grants WHERE handed = ? ORDER BY id").all(w.id) as Record<
          string,
          unknown
        >[];
        if (was.some((r) => Number(r.acked) === 1)) continue;
        for (const r of was) if (r.revoked_at === null && r.used_at === null) revoke(r.id, "handed over again");
        const token = `g1_${crypto.randomBytes(16).toString("base64url")}`;
        this.insert(db, token, app, TELL_END, w.watcher, w.target, "handover", w.id);
        out.push({ id: w.id, token });
      }
      return out;
    });
  }

  /** (37.3b) The app keeps the tokens of these old watches' grants: not minted again (`handOver`). */
  handedOver(app: string, ids: readonly number[]): void {
    this.store.transaction(OWNER, [TABLE], (db) => {
      for (const id of ids)
        db.prepare("UPDATE grants SET acked = 1 WHERE handed = ? AND app = ? AND revoked_at IS NULL").run(id, app);
    });
  }

  /** (37.3b) The subagents open in the agent layer, handed over to `app` to close once each has answered: a
   * CLOSE_ANSWERED grant minted for each from its own starter -- none for one the user touched (`touched`), nor for one
   * the app holds a grant to close already (minted in its starter's call, or handed over and kept); one handed over
   * before and not kept revoked and minted anew -> [{id, token}] of those minted. */
  handOverSubagents(
    app: string,
    subagents: readonly { id: string; by: string }[],
    touched: (id: string) => boolean,
  ): { id: string; token: string }[] {
    return this.store.transaction(OWNER, [TABLE], (db) => {
      const out: { id: string; token: string }[] = [];
      for (const s of subagents) {
        if (touched(s.id)) continue;
        const live = db
          .prepare(
            "SELECT id, source, acked FROM grants WHERE app = ? AND act = ? AND target = ? AND revoked_at IS NULL " +
              "AND used_at IS NULL",
          )
          .all(app, CLOSE_ANSWERED, s.id) as { id: number; source: string; acked: number }[];
        if (live.some((r) => r.source !== "handover" || Number(r.acked) === 1)) continue;
        for (const r of live)
          db.prepare("UPDATE grants SET revoked_at = ?, why = 'handed over again' WHERE id = ?").run(this.now(), r.id);
        const token = `g1_${crypto.randomBytes(16).toString("base64url")}`;
        this.insert(db, token, app, CLOSE_ANSWERED, s.by, s.id, "handover", null);
        out.push({ id: s.id, token });
      }
      return out;
    });
  }

  /** (37.3b) The app keeps the tokens of these subagents' handed-over grants: not minted again. */
  handedOverSubagents(app: string, ids: readonly string[]): void {
    this.store.transaction(OWNER, [TABLE], (db) => {
      for (const id of ids)
        db.prepare(
          "UPDATE grants SET acked = 1 WHERE app = ? AND act = ? AND target = ? AND source = 'handover' " +
            "AND revoked_at IS NULL",
        ).run(app, CLOSE_ANSWERED, id);
    });
  }

  /** The grant `token` names, presented by `app` for `act` about `target` (null: whatever its row's) -- refused (an
   * AppError, saying why) where it is not that app's, act's and target's, or is used or revoked. */
  check(app: string, token: string, act: Act, target: string | null = null): Grant {
    const g = this.find(token);
    if (g === null) throw refused("no such grant");
    if (g.app !== app) throw refused("it is another app's");
    if (g.act !== act) throw refused(`it is for ${g.act}, not ${act}`);
    if (target !== null && g.target !== target) throw refused("it is about another agent");
    if (g.revoked_at !== null) throw refused(`revoked (${g.why ?? "withdrawn"})`);
    if (g.used_at !== null) throw refused("already used");
    return g;
  }

  /** A use of the grant begun (`check`ed, then claimed: no other use meanwhile) -> its row; `done` or `release` it. */
  claim(app: string, token: string, act: Act, target: string | null = null): Grant {
    const g = this.check(app, token, act, target);
    const now = this.now();
    const got = this.store.transaction(OWNER, [TABLE], (db) =>
      db
        .prepare(
          "UPDATE grants SET claimed_at = ? WHERE id = ? AND used_at IS NULL AND revoked_at IS NULL " +
            "AND (claimed_at IS NULL OR claimed_at < ?)",
        )
        .run(now, g.id, now - CLAIM_STALE),
    );
    if (Number(got.changes) !== 1) throw refused(UNDER_WAY);
    return { ...g, claimed_at: now };
  }

  /** The claimed use done: the grant used, never again -- false where this claim is no longer its own (left stale,
   * claimed since by another: that one's to say). */
  done(g: Grant): boolean {
    const got = this.store.transaction(OWNER, [TABLE], (db) =>
      db
        .prepare("UPDATE grants SET used_at = ?, claimed_at = NULL WHERE id = ? AND claimed_at = ? AND used_at IS NULL")
        .run(this.now(), g.id, g.claimed_at),
    );
    const used = Number(got.changes) === 1;
    if (used && g.act === TELL_END) this.watchesChanged(g.asker);
    return used;
  }

  /** The claimed use not done (the act could not be done now: its watcher's box busy): claimable again. */
  release(g: Grant): void {
    this.store.transaction(OWNER, [TABLE], (db) =>
      db
        .prepare("UPDATE grants SET claimed_at = NULL WHERE id = ? AND claimed_at = ? AND used_at IS NULL")
        .run(g.id, g.claimed_at),
    );
  }

  /** The grant revoked, `why` -- by its asker (`asker` given: refused for another's), else by the platform. (37.3b)
   * Its asker's own withdrawal (actors_unwatch) loses to a use under way: the watch being told, it is not revoked, as
   * the agent layer's watch told first was no longer there to drop -- one answer, never both. */
  revoke(app: string, token: string, why: string, asker: string | null = null): Grant {
    const g = this.find(token);
    if (g === null) throw refused("no such grant");
    if (g.app !== app) throw refused("it is another app's");
    if (asker !== null && g.asker !== asker) throw refused("it is another agent's");
    const now = this.now();
    this.store.transaction(OWNER, [TABLE], (db) =>
      asker === null
        ? db
            .prepare(
              "UPDATE grants SET revoked_at = ?, why = ? WHERE id = ? AND revoked_at IS NULL AND used_at IS NULL",
            )
            .run(now, why, g.id)
        : db
            .prepare(
              "UPDATE grants SET revoked_at = ?, why = ? WHERE id = ? AND revoked_at IS NULL AND used_at IS NULL " +
                "AND (claimed_at IS NULL OR claimed_at < ?)",
            )
            .run(now, why, g.id, now - CLAIM_STALE),
    );
    const after = this.find(token) as Grant;
    if (g.act === TELL_END && g.revoked_at === null && after.revoked_at !== null) this.watchesChanged(g.asker);
    return after;
  }

  /** The app has verified it is keeping this watch. Minting alone can precede a failed registration. */
  sawWatch(g: Grant): void {
    if (g.acked) return;
    const got = this.store.transaction(OWNER, [TABLE], (db) =>
      db
        .prepare("UPDATE grants SET acked = 1 WHERE id = ? AND acked = 0 AND revoked_at IS NULL AND used_at IS NULL")
        .run(g.id),
    );
    if (Number(got.changes) === 1) this.watchesChanged(g.asker);
  }

  /** An actor's pending completion watches, once the app has kept them. */
  watchesOf(asker: string): Grant[] {
    return this.store.reading((db) => {
      if (!db || !hasTable(db)) return [];
      const rows = db
        .prepare(
          "SELECT * FROM grants WHERE asker = ? AND act = ? AND used_at IS NULL AND revoked_at IS NULL " +
            "AND acked = 1 ORDER BY id",
        )
        .all(asker, TELL_END) as Record<string, unknown>[];
      return rows.map(grantOf);
    });
  }

  /** The grant `token` names, as its row says it; null for none. */
  find(token: string): Grant | null {
    if (!token) return null;
    return this.store.reading((db) => {
      if (!db || !hasTable(db)) return null;
      const r = db.prepare("SELECT * FROM grants WHERE token_hash = ?").get(hash(token)) as
        Record<string, unknown> | undefined;
      return r ? grantOf(r) : null;
    });
  }

  /** The latest grant of `app` for `act` by `asker` about `target`, as its row says it; null for none. */
  latest(app: string, act: Act, asker: string, target: string): Grant | null {
    return this.store.reading((db) => {
      if (!db || !hasTable(db)) return null;
      const r = db
        .prepare("SELECT * FROM grants WHERE app = ? AND act = ? AND asker = ? AND target = ? ORDER BY id DESC LIMIT 1")
        .get(app, act, asker, target) as Record<string, unknown> | undefined;
      return r ? grantOf(r) : null;
    });
  }

  /** Every grant, its rows as kept (tests, the rehearsal). */
  all(): Grant[] {
    return this.store.reading((db) =>
      db && hasTable(db)
        ? (db.prepare("SELECT * FROM grants ORDER BY id").all() as Record<string, unknown>[]).map(grantOf)
        : [],
    );
  }

  private insert(
    db: SqlDb,
    token: string,
    app: string,
    act: Act,
    asker: string,
    target: string,
    source: string,
    handed: number | null,
  ): void {
    db.prepare(
      "INSERT INTO grants (token_hash, app, act, asker, target, source, handed, minted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    ).run(hash(token), app, act, asker, target, source, handed, this.now());
  }

  /** Every grant naming `actor` (its asker or its target) not used, revoked `why` -- in the store's transaction. */
  private revokedIn(db: SqlDb, actor: string, why: string): void {
    db.prepare(
      "UPDATE grants SET revoked_at = ?, why = ? WHERE (asker = ? OR target = ?) AND revoked_at IS NULL AND used_at IS NULL",
    ).run(this.now(), why, actor, actor);
  }

  /** Every grant naming `actor` not used, revoked `why` (the platform's own: a subagent the user touched). */
  revokeOf(actor: string, why: string, act: Act | null = null): void {
    this.store.transaction(OWNER, [TABLE], (db) => {
      if (act === null) this.revokedIn(db, actor, why);
      else
        db.prepare(
          "UPDATE grants SET revoked_at = ?, why = ? WHERE target = ? AND act = ? AND revoked_at IS NULL AND used_at IS NULL",
        ).run(this.now(), why, actor, act);
    });
  }
}

function hasTable(db: SqlDb): boolean {
  return db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?").get(TABLE) !== undefined;
}
