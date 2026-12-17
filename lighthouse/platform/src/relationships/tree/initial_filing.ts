import { createHash, randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { Home } from "../../shared/home_folder.ts";

type Row = Record<string, unknown>;
/** The database service's connection for `file_initial` (connections/services/filing_client.ts gives it). */
export interface FilingCalls {
  call(op: string, args: Row): Promise<unknown>;
  close(): void;
}
type Route = { copy: string; server: string; move?: string };
type Placement = Route & { actor: string; created: string; group: string; folder: string; declined?: true };

const sameRoute = (entry: Placement, route: Route) =>
  entry.copy === route.copy && entry.server === route.server && entry.move === route.move;
export type InitialPlacement = "queued" | "failed" | "legacy";

function role(home: Home): Route | null {
  let row: Row;
  try {
    row = JSON.parse(fs.readFileSync(path.join(home.data, "role.json"), "utf8")) as Row;
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code === "ENOENT") return null;
    throw err;
  }
  if (row.role !== "copy") return null;
  if (row.standby || typeof row.copy !== "string" || !row.copy || typeof row.server !== "string" || !row.server)
    throw new Error("The copy that would file the actor could not be confirmed.");
  return {
    copy: row.copy,
    server: row.server,
    ...(typeof row.server_move === "string" ? { move: row.server_move } : {}),
  };
}

/** Local, restart-safe filing intents. The platform sends the first message independently. */
export class InitialFiling {
  private readonly folder: string;
  private timer: ReturnType<typeof setInterval> | undefined;
  private client: FilingCalls | undefined;
  private running = false;

  private readonly home: Home;
  private readonly changed: () => void;
  private readonly say: (line: string) => void;

  private readonly open: () => FilingCalls;

  constructor(home: Home, changed: () => void, say: (line: string) => void, open: () => FilingCalls) {
    this.home = home;
    this.open = open;
    this.changed = changed;
    this.say = say;
    this.folder = path.join(home.folder, "initial-filing");
  }

  queue(session: Row, folder: string): InitialPlacement {
    try {
      const route = role(this.home);
      if (!route) return "legacy";
      const { session_id: actor, created_at: created, gatherer: group } = session;
      if (
        session.machine ||
        typeof actor !== "string" ||
        !actor ||
        typeof created !== "string" ||
        !created ||
        typeof group !== "string" ||
        !group ||
        !/^folder:\d+$/.test(folder)
      )
        return "failed";
      const entry: Placement = { ...route, actor, created, group, folder };
      fs.mkdirSync(this.folder, { recursive: true, mode: 0o700 });
      const file = this.file(actor);
      const temporary = path.join(this.folder, randomUUID() + ".tmp");
      try {
        fs.writeFileSync(temporary, JSON.stringify(entry), { flag: "wx", mode: 0o600, flush: true });
        try {
          fs.linkSync(temporary, file);
        } catch (err) {
          if (
            (err as NodeJS.ErrnoException).code !== "EEXIST" ||
            fs.readFileSync(file, "utf8") !== JSON.stringify(entry)
          )
            throw err;
        }
        this.syncDirectory(this.folder);
        this.syncDirectory(this.home.folder);
      } finally {
        fs.rmSync(temporary, { force: true });
      }
      this.changed();
      return "queued";
    } catch (err) {
      this.say("Initial filing could not be saved: " + String(err));
      return "failed";
    }
  }

  /** The queue is authoritative for the badge. Match the exact session and copy before exposing a status. */
  status(session: Row): "pending" | "declined" | undefined {
    const { session_id: actor, created_at: created, gatherer: group, machine } = session;
    if (typeof actor !== "string" || machine) return;
    try {
      const route = role(this.home);
      if (!route) return;
      const entry = JSON.parse(fs.readFileSync(this.file(actor), "utf8")) as Placement;
      if (entry.actor === actor && entry.created === created && entry.group === group && sameRoute(entry, route))
        return entry.declined ? "declined" : "pending";
    } catch (err) {
      if ((err as NodeJS.ErrnoException).code !== "ENOENT")
        this.say("Initial filing status could not be read: " + String(err));
    }
  }

  private file(actor: string): string {
    return path.join(this.folder, createHash("sha256").update(actor).digest("hex") + ".json");
  }

  start(): void {
    if (this.timer) return;
    this.timer = setInterval(() => void this.replay(), 2000);
    this.timer.unref();
    void this.replay();
  }

  stop(): void {
    clearInterval(this.timer);
    this.timer = undefined;
    this.client?.close();
    this.client = undefined;
  }

  private syncDirectory(folder: string): void {
    const fd = fs.openSync(folder, "r");
    try {
      fs.fsyncSync(fd);
    } finally {
      fs.closeSync(fd);
    }
  }

  private async replay(): Promise<void> {
    if (this.running || !fs.existsSync(this.folder)) return;
    this.running = true;
    try {
      const route = role(this.home);
      if (!route) return;
      for (const name of fs.readdirSync(this.folder)) {
        if (!this.timer || !/^[0-9a-f]{64}\.json$/.test(name)) continue;
        const file = path.join(this.folder, name);
        try {
          const entry = JSON.parse(fs.readFileSync(file, "utf8")) as Placement;
          const { copy, server, move, actor, created, group, folder } = entry;
          if (entry.declined || !sameRoute(entry, route) || file !== this.file(actor)) continue;
          const client = (this.client ??= this.open());
          const result = (await client.call("file_initial", {
            copy,
            server,
            move: move ?? null,
            actor,
            created,
            group,
            folder,
          })) as Row;
          if (result.state === "declined") {
            const temporary = path.join(this.folder, randomUUID() + ".tmp");
            try {
              fs.writeFileSync(temporary, JSON.stringify({ ...entry, declined: true }), {
                flag: "wx",
                mode: 0o600,
                flush: true,
              });
              fs.renameSync(temporary, file);
              this.syncDirectory(this.folder);
            } finally {
              fs.rmSync(temporary, { force: true });
            }
            this.changed();
          } else if (result.state === "filed" || result.state === "placed") {
            fs.rmSync(file, { force: true });
            this.syncDirectory(this.folder);
            this.changed();
          }
        } catch (err) {
          this.say("Initial filing is still pending: " + String(err));
        }
      }
    } catch (err) {
      this.say("Initial filing replay could not read the copy's authority: " + String(err));
    } finally {
      this.running = false;
    }
  }
}
