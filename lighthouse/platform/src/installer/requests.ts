// An AGENT'S ASKING to install, update or uninstall an app (application_layer/server/app_requests.py, its rules) --
// `lighthouse apps install|update|uninstall` run in an agent's shell, which says who asks (lighthouse/cli/apps.py: `actor`)
// -- kept until the user approves or declines it in the platform: an app installed runs its code on the user's
// computer, unsandboxed, so only the user installs one. The Apps page, and `lighthouse apps` run in the user's own
// terminal (no agent's), install at once.
//
//   ask(rows, actor, op, args)   the request kept, and the page told (the home's `app_requests`, read again) -> it
//   pending()                    those waiting, oldest first, as the page shows them
//   get(id)                      one, as its asker's `lighthouse apps` waits on it
//   settle(id, approve)          the user's answer: approved, done as the Apps page does it (catalog.ts); declined, a
//                                staged app discarded -- either way the agent told in its conversation, a message
//                                from "Apps" (apps/' `tellAgent`)
//
// A request: {id, actor, gatherer, op ("install", "update", "uninstall"), args (what the catalog's call takes), about
// (the staged app, or the installed one, as the Apps page shows it), state ("waiting", "approved", "declined",
// "failed"), said, at}. Kept in the platform's memory: a restart forgets those waiting (their agents ask again).
// (DESIGN.md's parts table put them in the tool gateway; they are the installer's: what it installs waits on them, and
// only its routes and calls ask or answer one.)
import { randomBytes } from "node:crypto";
import { AppError } from "../interfaces/dispatch.ts";
import type { InstallRequest } from "../interfaces/installer.ts";
import type { Clock } from "../shared/clock.ts";

export const OPS = ["install", "update", "uninstall"] as const;
export const KEPT = 50; // the settled ones kept, for their askers to read their answer

/** What settling a request does: the catalog's install, update, uninstall and discard; the agent told. */
export interface Settling {
  install(id: string, update: boolean): Promise<unknown>;
  uninstall(name: string, data: boolean): Promise<unknown>;
  discard(id: string): void;
  about(op: string, args: Record<string, unknown>): Promise<Record<string, unknown>>;
  tellAgent(group: string, channel: string, text: string, record: Record<string, unknown>): Promise<void>;
}

const done = (op: string): string => ({ install: "installed", update: "updated", uninstall: "uninstalled" })[op] ?? op;

export class Requests {
  private kept = new Map<string, InstallRequest>();
  private clock: Clock;
  private settling: Settling;
  private ring: () => void;

  constructor(o: { clock: Clock; settling: Settling; ring?: () => void }) {
    this.clock = o.clock;
    this.settling = o.settling;
    this.ring = o.ring ?? (() => undefined);
  }

  /** The agent `actor` asking `op` with `args` -> the request, waiting for the user. `rows`: the sessions started
   * from the platform (AgentAPI's `sessions`), which say its group. */
  async ask(
    rows: readonly Record<string, unknown>[],
    actor: string,
    op: string,
    args: Record<string, unknown>,
  ): Promise<InstallRequest> {
    if (!(OPS as readonly string[]).includes(op)) throw new AppError(`${op}: one of ${OPS.join(", ")}`);
    const row = rows.find((r) => actor === r.session_id || actor === r.started_as);
    const about = await this.settling.about(op, args);
    const r: InstallRequest = {
      id: randomBytes(6).toString("hex"),
      actor,
      gatherer: (row?.gatherer as string | undefined) ?? null,
      op,
      args: { ...args },
      about,
      state: "waiting",
      said: "",
      at: this.clock.now(),
    };
    this.kept.set(r.id, r);
    this.told();
    return { ...r };
  }

  pending(): InstallRequest[] {
    return [...this.kept.values()]
      .sort((a, b) => a.at - b.at)
      .filter((r) => r.state === "waiting")
      .map((r) => ({ ...r }));
  }

  get(id: string): InstallRequest {
    const r = this.kept.get(id);
    if (!r) throw new AppError(`${id}: no such request (the platform restarted since? ask again)`, 404);
    return { ...r };
  }

  /** The user's answer to request `id` (module doc) -> it, settled. */
  async settle(id: string, approve: boolean): Promise<InstallRequest> {
    const r = this.kept.get(id);
    if (!r || r.state !== "waiting") throw new AppError(`${id}: no request waiting`, 404);
    r.state = "settling";
    const label = String(r.about?.label || r.args.name || "the app");
    try {
      if (!approve) {
        if ((r.op === "install" || r.op === "update") && r.args.id) this.settling.discard(String(r.args.id));
        r.state = "declined";
        r.said = `The user declined: ${label} was not ${done(r.op)}.`;
      } else {
        if (r.op === "uninstall") await this.settling.uninstall(String(r.args.name), !!r.args.data);
        else await this.settling.install(String(r.args.id), r.op === "update");
        r.state = "approved";
        r.said =
          `The user approved: ${label} is ${done(r.op)}. ` +
          (r.op !== "uninstall" ? "Agents get its tools at their next start; apps_list lists it." : "");
      }
    } catch (err) {
      r.state = "failed";
      r.said = `${label} could not be ${done(r.op)}: ${(err as Error)?.message ?? err}`;
    }
    const settled = [...this.kept.entries()].filter(([, v]) => v.state !== "waiting").map(([k]) => k);
    for (const k of settled.slice(0, Math.max(0, settled.length - KEPT))) this.kept.delete(k);
    if (r.gatherer) {
      try {
        await this.settling.tellAgent(r.gatherer, r.actor, `Your request to ${r.op} ${label}: ${r.said}`, {
          request: r.id,
          op: r.op,
          state: r.state,
          group: r.gatherer,
          app: String(r.about?.name || ""),
        });
      } catch {
        // (its `lighthouse apps` reads the answer all the same)
      }
    }
    this.told();
    return { ...r };
  }

  private told(): void {
    try {
      this.ring();
    } catch {
      // (the page reads them next time all the same)
    }
  }
}
