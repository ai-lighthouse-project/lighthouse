// Launches on another Lighthouse of this data server use its platform and local start handlers -- and (router 1.4) a start
// box's Browse… of its folders (machines.listing), checked by the data server's router as a launch in the start's group.
import { AppError } from "../interfaces/dispatch.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import { setTimeout as delay } from "node:timers/promises";

type Row = Record<string, unknown>;
type Operation = "agents.create" | "agents.stageImages" | "apps.open" | "apps.start" | "machines.listing";
/** The operations whose group is said as `group` (the others': `gatherer`) -- as the router's launch.GROUP_KEYS. */
const GROUP_SAID: readonly Operation[] = ["apps.start", "machines.listing"];

const GROUP_READY_MS = 5_000;
const GROUP_RETRY_MS = 100;

interface Peer {
  id: string;
  name: string;
  machine: string;
  up: boolean | null;
}

interface Router {
  own: string | null;
  list: readonly Peer[];
  waitReady(): Promise<void>;
  ask(to: string, op: string, args: Row): Promise<unknown>;
  serve(op: string, fn: (from: string, args: Row) => Promise<unknown>): void;
}

export const PEER_PREFIX = "lighthouse:";

export class PeerLaunch {
  private readonly router: Router;
  private readonly agents: AgentCalls;
  private readonly named: (host: string) => string | null;

  /** `named`: the machine a host name is, as the page names machines (machines/machines.ts's `named`: "This Mac", or
   * the name it was added under); none known, the host name stands. */
  constructor(router: Router, agents: AgentCalls, named: (host: string) => string | null = () => null) {
    this.router = router;
    this.agents = agents;
    this.named = named;
  }

  /** A client's machine as said: the name the page's Machines lists it by, else the host name it registered with. */
  private on(host: string): string {
    return this.named(host) ?? host;
  }

  choices(): readonly Peer[] {
    return this.router.list
      .filter((peer) => peer.id !== this.router.own)
      .map(({ id, name, machine, up }) => ({ id, name, machine: this.on(machine), up }));
  }

  /** This Lighthouse instance as its server lists it -- its alias and its machine -- where it is one of several, a
   * client among clients; null: its server's only instance (a whole home's own: said "This Lighthouse"), or before the
   * instances are read. */
  own(): { id: string; name: string; machine: string } | null {
    if (this.router.list.length < 2) return null;
    const me = this.router.list.find((peer) => peer.id === this.router.own);
    return me ? { id: me.id, name: me.name, machine: this.on(me.machine) } : null;
  }

  async ask(operation: Operation, input: Row, refresh?: () => Promise<void> | undefined): Promise<Row | null> {
    if (typeof input.machine !== "string" || !input.machine.startsWith(PEER_PREFIX)) return null;
    await this.router.waitReady();
    const id = input.machine.slice(PEER_PREFIX.length);
    const peer = this.choices().find((choice) => choice.id === id);
    if (!peer) throw new AppError("That Lighthouse is no longer a client of this data server.", 404);
    if (peer.up !== true) throw new AppError(`${peer.name} is not running.`, 503);
    if (input.commands_on) throw new AppError("The agent and its commands run on the same Lighthouse for this launch.");
    const args = { ...input };
    delete args.machine;
    if (operation === "agents.create" && args.folder) args.cwd = args.folder;
    if (operation === "agents.create") delete args.folder;
    const result = await this.router.ask(id, operation, args);
    if (!result || typeof result !== "object")
      throw new AppError(`${peer.name} did not return the launch result.`, 502);
    await refresh?.();
    return result as Row;
  }

  serve(
    operation: Operation,
    start: (input: Row, from: string) => Promise<unknown>,
    flush?: () => Promise<void>,
  ): void {
    this.router.serve(operation, async (from, input) => {
      // The data server verifies both peers and their group before routing a launch.
      if (!from) throw new AppError("The launch did not come from another Lighthouse client.", 403);
      if (input.machine || input.commands_on) throw new AppError("Choose one Lighthouse for this launch.");
      const key = GROUP_SAID.includes(operation) ? "group" : "gatherer";
      const group = String(input[key] ?? "").trim();
      await this.waitForGroup(group);
      const result = await start({ ...input, [key]: group }, from);
      await flush?.();
      return result;
    });
  }

  private async waitForGroup(group: string): Promise<void> {
    // The server has checked permission. The receiver's settings can still be catching up.
    const deadline = performance.now() + GROUP_READY_MS;
    let remaining = GROUP_READY_MS;
    while (remaining > 0) {
      const groups = (await this.agents.call("group_names", {}, { timeoutMs: Math.ceil(remaining) })) as string[];
      if (groups.includes(group)) return;
      remaining = deadline - performance.now();
      if (remaining > 0) await delay(Math.min(GROUP_RETRY_MS, remaining));
      remaining = deadline - performance.now();
    }
    throw new AppError(`Group "${group}" is not available on the selected Lighthouse yet.`, 503, "launch_pending");
  }
}
