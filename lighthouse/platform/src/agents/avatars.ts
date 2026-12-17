// Each actor's avatar (application_layer/server/avatars.py): a small picture of its own beside it in the page's list,
// so color alone tells the actors apart. The pictures are the SVGs in @lighthouse/ui's avatars/<kind>/<name>.svg, which
// the page's build puts beside the page (DIR: static/avatars/), each in one hue, which its root names (`data-hue`), as
// it does how the character moves while its actor works (`data-motion`). What each can say before its actor's first
// message is in a file beside them, hello.toml (LINES), read again whenever it changes. Which actor has which is kept
// in the platform's own database (<home>/lighthouse.db), so every platform on this home shows the same. Table `avatars`,
// one row per actor given one:
//
//     gatherer, channel   the actor
//     avatar              its picture, "<kind>/<name>"
//     at                  when it was given (ISO, UTC)
//     said                which of its picture's lines it says (`nextSaid`; NULL, given before there were lines: one
//                         fixed by its channel)
//
// An actor is given one the first time the home is read with it (`assign`), the newest actor first (the ones in view):
// one in a hue no other open actor of its gatherer has, then one no actor in the home has, then the least recently
// given -- never given first, in a fixed shuffled order (`order`), so kinds and hues mix. An actor whose picture is no
// longer in the folder is given another in the same way; with no pictures at all, none is given, and the page draws
// the actor's harness's mark. Each actor carries its picture's hue and motion too (`avatar_hue`, `avatar_motion`), for
// the page to draw it at work, and the line it says before its first message (`avatar_hello`). And each group carries
// the picture the next actor started in it would be given now (`next_avatar`: the same pick, nothing kept), for the
// list's "+" to show on its new agent's line -- another started first, the next home read says the one after. And the
// home carries the one an actor started on its own would be given (`next_avatar_alone`): its group of one new, no other
// actor's hue in it to keep clear of -- the list head's "+" shows it, as a coordinator agent over everything's too.
//
// A coordinator agent -- one the user started, or a lead (relationships/leads.ts) -- is given a picture and keeps it
// like any actor (step 26: the fixed manager picture gone): the page draws it in a hexagon in its circle's place
// (connections/http/page_files.ts's `framed`, `?frame=hexagon`), which is what tells one. A lead keeps the picture it
// had as an ordinary actor.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { parse as parseToml } from "smol-toml";
import type { Store } from "../shared/store.ts";
import { has as hasTable, MOVE, serverNotReached } from "../shared/store.ts";
import { compare, compareKeys } from "../shared/order.ts";
import { isoMicros, nowMicros } from "../shared/clock.ts";
import type { AvatarFields, AvatarsOffered } from "../interfaces/agents.ts";

/** the part that keeps the table (DESIGN.md, step 15, section 2, rule 4) */
export const OWNER = "agents";

export const CLOSED = "closed"; // an actor whose hue another may take
const NAME = /^[a-z0-9_-]+\/[a-z0-9_-]+$/;
const HUE = /data-hue="([^"]+)"/;
const MOTION = /data-motion="([^"]*)"/;
export const SCHEMA = `CREATE TABLE IF NOT EXISTS avatars (
    group_name TEXT NOT NULL,
    channel    TEXT NOT NULL,
    avatar     TEXT NOT NULL,
    at         TEXT NOT NULL,
    said       INTEGER,
    PRIMARY KEY (group_name, channel)
)`;
export const STYLES = 4; // the lines a drawn picture says, one of each style (LINES)
export const LINES = "hello.toml"; // in DIR: what each says before its actor's first message, by its name

type Agent = Record<string, unknown>;

/** Whether `p` is a folder. */
function folder(p: string): boolean {
  try {
    return fs.statSync(p).isDirectory();
  } catch {
    return false;
  }
}
type Home = {
  gatherers: { name: string; agents: Agent[]; next_avatar?: string | null }[];
  next_avatar_alone?: string | null;
};
type Key = string; // `${group}\u0000${channel}`

const key = (g: string, c: string): Key => `${g}\u0000${c}`;

/** The first 4096 bytes of a file, as text. */
function head(file: string): string {
  const fd = fs.openSync(file, "r");
  try {
    const buf = Buffer.alloc(4096);
    const n = fs.readSync(fd, buf, 0, 4096, 0);
    return buf.subarray(0, n).toString("latin1");
  } finally {
    fs.closeSync(fd);
  }
}

export class Avatars implements AvatarsOffered {
  private store: Store;
  /** where the pictures are: the page's build's static/avatars */
  readonly dir: string;
  private read = new Map<string, [number, string, string]>(); // path -> (its mtime, its hue, its motion)
  private said = new Map<string, [number, Record<string, string[]>]>(); // LINES' path -> (its mtime, its lines)
  /** what picks a line (tests hold it) */
  random: () => number = Math.random;

  constructor(store: Store, dir: string) {
    this.store = store;
    this.dir = dir;
    store.declare({ name: "avatars", owner: OWNER, statements: [SCHEMA], actor: "channel", merged: MOVE });
  }

  private readPicture(file: string, name: string): [number, string, string] {
    const mtime = fs.statSync(file).mtimeMs;
    const was = this.read.get(file);
    if (was && was[0] === mtime) return was;
    const text = head(file);
    const hue = HUE.exec(text);
    const motion = MOTION.exec(text);
    const got: [number, string, string] = [mtime, hue ? hue[1] : name, motion ? motion[1] : ""];
    this.read.set(file, got);
    return got;
  }

  /** {"<kind>/<name>": its hue}, every picture in DIR. One whose root names no hue is a hue of its own. */
  pictures(): Map<string, string> {
    const found = new Map<string, string>();
    for (const kind of folder(this.dir) ? fs.readdirSync(this.dir).sort(compare) : []) {
      const at = path.join(this.dir, kind);
      if (!folder(at)) continue;
      for (const entry of fs.readdirSync(at).sort(compare)) {
        const name = `${kind}/${entry.slice(0, -4)}`;
        if (!entry.endsWith(".svg") || !NAME.test(name)) continue;
        found.set(name, this.readPicture(path.join(at, entry), name)[1]);
      }
    }
    return found;
  }

  /** How the picture `name` moves while its actor works, as its root names it: "" for none, or a picture not read. */
  motion(name: string): string {
    return this.read.get(path.join(this.dir, `${name}.svg`))?.[2] ?? "";
  }

  /** LINES, {name: its lines}, read again whenever it changed. One that does not read (a slip while it is being
   * edited) is as it last read, and says why on stderr; with none, {}. */
  lines(): Record<string, string[]> {
    const p = path.join(this.dir, LINES);
    let mtime: number;
    try {
      mtime = fs.statSync(p).mtimeMs;
    } catch {
      return {};
    }
    const was = this.said.get(p);
    if (was && was[0] === mtime) return was[1];
    let table: Record<string, string[]>;
    try {
      const got = parseToml(fs.readFileSync(p, "utf8")) as Record<string, unknown>;
      table = {};
      for (const [k, v] of Object.entries(got))
        if (Array.isArray(v))
          table[k] = v.filter((t): t is string => typeof t === "string" && t.trim() !== "").map((t) => t.trim());
    } catch (e) {
      process.stderr.write(`lighthouse: ${p} does not read (${(e as Error).message}); its lines as they last read\n`);
      table = was ? was[1] : {};
    }
    this.said.set(p, [mtime, table]);
    return table;
  }

  /** What the picture `name` ("<kind>/<name>") can say before its actor's first message: LINES' lines under its name,
   * or one in every hue ("daruma-red") under its name without its hue ("daruma"); [] for none. */
  hello(name: string): string[] {
    const table = this.lines();
    const base = name.slice(name.lastIndexOf("/") + 1);
    const hue = this.read.get(path.join(this.dir, `${name}.svg`))?.[1] ?? "";
    const own = table[base];
    if (own && own.length) return own;
    return hue && base.endsWith(`-${hue}`) ? (table[base.slice(0, -hue.length - 1)] ?? []) : [];
  }

  /** The file of the picture `name` ("<kind>/<name>"), or null: no such picture. */
  path(name: string): string | null {
    if (!NAME.test(name || "")) return null;
    const p = path.join(this.dir, `${name}.svg`);
    try {
      return fs.statSync(p).isFile() ? p : null;
    } catch {
      return null;
    }
  }

  /** Where a picture never given comes: a fixed shuffle, the same on every platform. */
  static order(name: string): string {
    return crypto.createHash("sha1").update(name, "utf8").digest("hex");
  }

  /** Every row kept, (gatherer, channel, avatar, said), oldest given first: said null for one given before there were
   * lines. */
  private rows(db: { prepare(sql: string): { all(): unknown[] } }): [string, string, string, number | null][] {
    return (
      db.prepare("SELECT group_name, channel, avatar, said FROM avatars ORDER BY at").all() as {
        group_name: string;
        channel: string;
        avatar: string;
        said: number | null;
      }[]
    ).map((r) => [r.group_name, r.channel, r.avatar, r.said]);
  }

  /** ({(gatherer, channel): its picture}, {(gatherer, channel): which of its lines it says}), read-only: empty when
   * none is kept yet. */
  kept(): [Map<Key, string>, Map<Key, number>] {
    return this.store.reading((db) => {
      const has = new Map<Key, string>();
      const said = new Map<Key, number>();
      if (!db || !hasTable(db, "avatars")) return [has, said];
      for (const [g, c, a, s] of this.rows(db)) {
        has.set(key(g, c), a);
        if (s !== null) said.set(key(g, c), s);
      }
      return [has, said];
    });
  }

  /** {(gatherer, channel): its picture}, read-only: {} when none is kept yet. */
  stored(): Map<Key, string> {
    return this.kept()[0];
  }

  /** An existing assignment and its current art, without reading other actors or scanning the picture pool. */
  forActor(group: string, channel: string): AvatarFields | null {
    const row = this.store.reading((db) => {
      if (!db || !hasTable(db, "avatars")) return null;
      return db.prepare("SELECT avatar, said FROM avatars WHERE group_name = ? AND channel = ?").get(group, channel) as
        { avatar: string; said: number | null } | undefined;
    });
    const file = row && this.path(row.avatar);
    if (!row || !file) return null;
    const [, hue] = this.readPicture(file, row.avatar);
    return this.fields(channel, row.avatar, hue, row.said);
  }

  /** {picture: when it was last given (ISO)}, read-only: {} when none is kept yet. */
  private lastGiven(): Map<string, string> {
    return this.store.reading((db) => {
      if (!db || !hasTable(db, "avatars")) return new Map<string, string>();
      const got = db.prepare("SELECT avatar, max(at) AS at FROM avatars GROUP BY avatar").all() as {
        avatar: string;
        at: string;
      }[];
      return new Map(got.map((r) => [r.avatar, r.at]));
    });
  }

  /** The picture of `pool` an actor newly started is given (`assign`): one in a hue none of `taken` (its group's other
   * open actors' hues) is, then one none of `held` (the home's actors' pictures) is, then the least recently given
   * (`last`), then in the fixed shuffled order. */
  private static pick(
    pool: Map<string, string>,
    taken: Set<string | undefined>,
    held: Set<string>,
    last: Map<string, string>,
  ): string {
    let pick = "";
    let best: unknown[] | null = null;
    for (const n of pool.keys()) {
      const k = [taken.has(pool.get(n)), held.has(n), last.get(n) ?? "", Avatars.order(n)];
      if (best === null || compareKeys(k, best) < 0) {
        best = k;
        pick = n;
      }
    }
    return pick;
  }

  /** Each group of `home` with its `next_avatar` (module doc): `pick` for an actor started in it now, from `kept` (each
   * actor's picture) -- nothing kept; null with no pictures. And the home's `next_avatar_alone`: for an actor started on
   * its own, in a new group of one -- no hue of another of its group's to keep clear of. */
  private withNext<H extends Home>(home: H, kept: Map<Key, string>, pool: Map<string, string>): H {
    const last = pool.size ? this.lastGiven() : new Map<string, string>();
    const own = (g: { name: string }, a: Agent): string | null => {
      const got = kept.get(key(g.name, String(a.channel)));
      return got !== undefined && pool.has(got) ? got : null;
    };
    const held = new Set(home.gatherers.flatMap((g) => g.agents.map((a) => own(g, a))).filter((x): x is string => !!x));
    for (const g of home.gatherers) {
      if (!pool.size) {
        g.next_avatar = null;
        continue;
      }
      const taken = new Set(
        g.agents.filter((b) => b.status !== CLOSED && own(g, b)).map((b) => pool.get(own(g, b) as string)),
      );
      g.next_avatar = Avatars.pick(pool, taken, held, last);
    }
    home.next_avatar_alone = pool.size ? Avatars.pick(pool, new Set(), held, last) : null;
    return home;
  }

  /** Which line an actor newly given a picture says, `said` what the actors given one before say (oldest first): at
   * random, of the STYLES its round has not said yet -- rounds of STYLES actors, one after another -- so the next actor
   * says another and every style comes round in turn; a round's first not the line just said. */
  nextSaid(said: number[]): number {
    const done = said.slice(said.length - (said.length % STYLES));
    const free = [...Array(STYLES).keys()].filter(
      (s) => !done.includes(s) && (done.length || !said.length || s !== said[said.length - 1]),
    );
    return free[Math.floor(this.random() * free.length)];
  }

  /** The line of `lines` an actor says: its `said`'th, or with none (given its picture before there were lines), one
   * fixed by its `channel`; null when its picture has none. */
  static says(channel: string, lines: string[], said: number | null | undefined): string | null {
    if (!lines.length) return null;
    if (said === null || said === undefined) {
      const n = BigInt(`0x${crypto.createHash("sha1").update(channel, "utf8").digest("hex")}`);
      return lines[Number(n % BigInt(lines.length))];
    }
    return lines[((said % lines.length) + lines.length) % lines.length];
  }

  private fields(channel: string, avatar: string | null, hue: string | null, said?: number | null): AvatarFields {
    return {
      avatar,
      avatar_hue: hue,
      avatar_motion: avatar ? this.motion(avatar) : null,
      avatar_hello: avatar ? Avatars.says(channel, this.hello(avatar), said) : null,
    };
  }

  /** Each actor's `avatar` in `home` set from `kept`, and its hue, motion and line (from `said`, which of its
   * picture's lines each says): null where it has none in `pool`. */
  attach<H extends Home>(home: H, kept: Map<Key, string>, pool: Map<string, string>, said?: Map<Key, number>): H {
    for (const g of home.gatherers)
      for (const a of g.agents) {
        const channel = String(a.channel);
        const got = kept.get(key(g.name, channel));
        const mine = got !== undefined && pool.has(got) ? got : null;
        Object.assign(
          a,
          this.fields(channel, mine, mine ? (pool.get(mine) ?? null) : null, said?.get(key(g.name, channel))),
        );
      }
    return home;
  }

  /** Each actor of `home` with no picture given one, kept, and the line it says (`nextSaid`); every actor's `avatar`
   * set, and each group's `next_avatar` (`withNext`). */
  assign<H extends Home>(home: H): H {
    const pool = this.pictures();
    let [has, said] = this.kept();
    if (
      !pool.size ||
      home.gatherers.every((g) => g.agents.every((a) => pool.has(has.get(key(g.name, String(a.channel))) ?? "\u0000")))
    )
      return this.withNext(this.attach(home, has, pool, said), has, pool); // each has its own: nothing to write
    const created = (a: Agent) => (a.created || a.last || 0) as number;
    const actors = home.gatherers
      .flatMap((g) => g.agents.map((a) => [g, a] as const))
      .map((ga, i) => ({ ga, i }))
      .sort((p, q) => created(q.ga[1]) - created(p.ga[1]) || p.i - q.i)
      .map((x) => x.ga);
    const give = (): void =>
      this.store.transaction(OWNER, ["avatars"], (db) => {
        // another platform on this home gives none meanwhile
        const rows = this.rows(db);
        has = new Map(rows.map(([g, c, a]) => [key(g, c), a]));
        said = new Map(rows.filter((r) => r[3] !== null).map(([g, c, , s]) => [key(g, c), s as number]));
        const told = rows.filter((r) => r[3] !== null).map((r) => r[3] as number);
        const last = new Map(
          (
            db.prepare("SELECT avatar, max(at) AS at FROM avatars GROUP BY avatar").all() as {
              avatar: string;
              at: string;
            }[]
          ).map((r) => [r.avatar, r.at]),
        );
        const own = (g: { name: string }, a: Agent): string | null => {
          const got = has.get(key(g.name, String(a.channel)));
          return got !== undefined && pool.has(got) ? got : null;
        };
        const held = new Set(actors.map(([g, a]) => own(g, a)).filter((x): x is string => x !== null));
        const now = nowMicros();
        const given: [string, string, string, string, number][] = [];
        for (const [g, a] of actors) {
          if (own(g, a)) continue;
          const at = isoMicros(now + given.length); // each its own time: the next is newer
          const taken = new Set(
            g.agents
              .filter((b) => b !== a && b.status !== CLOSED && own(g, b))
              .map((b) => pool.get(own(g, b) as string)),
          );
          const pick = Avatars.pick(pool, taken, held, last);
          const line = this.nextSaid(told);
          has.set(key(g.name, String(a.channel)), pick);
          last.set(pick, at);
          said.set(key(g.name, String(a.channel)), line);
          held.add(pick);
          told.push(line);
          given.push([g.name, String(a.channel), pick, at, line]);
        }
        const put = db.prepare(
          "INSERT INTO avatars (group_name, channel, avatar, at, said) VALUES (?, ?, ?, ?, ?) " +
            "ON CONFLICT (group_name, channel) DO UPDATE SET avatar = excluded.avatar, at = excluded.at, " +
            "said = excluded.said",
        );
        for (const r of given) put.run(...r);
      });
    try {
      give();
    } catch (err) {
      // This home's data is a copy and its server is not reached: the home is read all the same, the actors with no
      // picture yet shown without one. They are given theirs at the first read once the server is back.
      if (!serverNotReached(err)) throw err;
      [has, said] = this.kept();
    }
    return this.withNext(this.attach(home, has, pool, said), has, pool);
  }

  avatars<H extends { gatherers: { name: string; agents: Record<string, unknown>[] }[] }>(home: H): H {
    return this.assign(home);
  }

  /** views/home.py's `snapshot`'s: each actor's picture as kept (avatars.py's `attach` on `kept()`), none given, and
   * the text of each picture an actor has. */
  avatarsKept<H extends { gatherers: { name: string; agents: Record<string, unknown>[] }[] }>(
    home: H,
  ): [H, Record<string, string>] {
    const [has, said] = this.kept();
    const listed = this.attach(home, has, this.pictures(), said);
    const texts: Record<string, string> = {};
    for (const g of listed.gatherers)
      for (const a of g.agents) {
        const name = a.avatar;
        if (typeof name !== "string" || !name || name in texts) continue;
        const file = this.path(name);
        if (file) texts[name] = fs.readFileSync(file, "utf8");
      }
    return [listed, texts];
  }
}
