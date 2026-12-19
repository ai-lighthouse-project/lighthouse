// An app's tools called (application_layer/server/app_host.py's `call`, `ask_panel`, `answer_panel`): by an agent that
// may use the instance (or the user, through the panel: `caller.channel` null; or, `reachesAll`, a group's own agent,
// attached to none), kept as `app_call` -- to its backend, or, a tool its panel answers, to an open panel of the
// instance: each told {"ag": "call", id, tool, args, caller}, the first answer the call's; a panel waited for PAGE_WAIT
// seconds to be open, then TOOL_WAIT for its answer. A refusal is an error result, as the agent reads it. (Step 43, I5b)
// A call of an instance another Lighthouse instance of the server owns is asked of that one whole (tools_there.ts), its
// access checked there -- but (1.32) an app's call (apps.call: `caller.app`), which is refused, never carried.
import { randomBytes } from "node:crypto";
import { toolOf, type Manifest } from "@lighthouse/protocol";
import { callerDict, toolError, type Caller, type Instance, type ToolResult } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { Backend } from "./backends/backend.ts";
import type { Live } from "./live.ts";
import { g } from "./backends/connection.ts";
import type { Lighthouses } from "./lighthouses.ts";
import { callThere } from "./tools_there.ts";

export const PAGE_WAIT = 30; // seconds a tool its panel answers waits for a panel of the instance to be open
export const TOOL_WAIT = 120; // and for the panel's answer
/** (1.15) seconds one call of a tool that waits (its manifest's `waits`) waits at most: its argument bounded so (agents
 * call again to wait on) -- below how long a harness waits on a tool call (900 s) */
export const WAITS_MOST = 600;
/** (1.15) and how long its backend is given to answer one: what it waits, and a minute more */
export const WAITS_CALL_WAIT = WAITS_MOST + 60;

/** What a tool call needs of the host. */
export interface ToolHost {
  need(name: string): { manifest: Manifest };
  backend(name: string, on?: Instance | null): Promise<Backend>;
  openFile?(instance: Instance, args: Record<string, unknown>): Promise<ToolResult> | null;
  mayUse(instance: Instance, caller: Caller): Promise<boolean>;
  record(instance: Instance, kind: string, payload: Record<string, unknown>, channel?: string | null): void;
  /** (I5b) the Lighthouse instances of the server, and whose each app instance is (none: every one this one's) */
  lighthouses?: () => Lighthouses | null;
}

/** (1.32) Why an app may not use an instance another Lighthouse instance runs: its call would be carried there, and
 * the owner can't check the app by its own records (tools_there.ts's `serveTools` refuses one carried). */
export function appsHere(label: string, there: string): string {
  return `${label} runs on the Lighthouse instance ${there}: an app uses only the instances its own Lighthouse instance runs`;
}

export class Tools {
  pageWait = PAGE_WAIT;
  toolWait = TOOL_WAIT;
  readonly asked = new Map<string, { resolve: (r: ToolResult) => void; instance: string }>();
  private host: ToolHost;
  private live: Live;

  constructor(host: ToolHost, live: Live) {
    this.host = host;
    this.live = live;
  }

  /** App `name`'s label, as people read it (its name, where it is not installed). */
  labelOf(name: string): string {
    try {
      return this.host.need(name).manifest.label;
    } catch {
      return name;
    }
  }

  /** A call of app `name`'s tool (module doc). `pageWait`: seconds a panel is waited for (a test's). */
  async call(
    name: string,
    instance: Instance,
    tool: string,
    args: Record<string, unknown>,
    caller: Caller,
    fromPanel = false,
    reachesAll = false,
    pageWait?: number,
    signal?: AbortSignal, // (2026-12-10) its caller's call cancelled: the backend told (backend.ts's `call`)
  ): Promise<ToolResult> {
    const m = this.host.need(name).manifest;
    const t = toolOf(m, tool);
    if (instance.app !== name || !t) return toolError(`${tool}: not a tool of ${m.label}`);
    if (t.handled_by === "panel" && fromPanel) return toolError(`${tool}: its panel answers it, not its backend`);
    const gs = this.host.lighthouses?.() ?? null;
    const there = gs?.elsewhere(instance.id) ?? null; // (I5b: its owner's to answer, whole)
    if (gs && there && caller.app) return toolError(appsHere(m.label, there.name)); // (1.32: never carried)
    if (gs && there)
      return callThere(gs, there, m.label, { app: name, instance, tool, args, caller, fromPanel, reachesAll });
    if (caller.channel && !reachesAll && !(await this.host.mayUse(instance, caller)))
      return toolError(`you may not use this ${m.label}`); // (another group's, another agent's executor: DESIGN.md step 44)
    let got: ToolResult;
    const given = { ...args };
    const waits = t.waits; // (1.15) a tool that waits: bounded at WAITS_MOST, given that long
    if (waits !== undefined && typeof given[waits] === "number" && given[waits] > WAITS_MOST) given[waits] = WAITS_MOST;
    try {
      got =
        t.handled_by === "panel"
          ? await this.askPanel(m.label, instance, tool, given, caller, pageWait ?? this.pageWait)
          : await ((name === "files" && tool === "open" && this.host.openFile?.(instance, given)) ||
              (await this.host.backend(name, instance)).call(
                instance,
                tool,
                given,
                caller,
                waits !== undefined ? WAITS_CALL_WAIT : undefined,
                signal,
              ));
    } catch (err) {
      if (err instanceof AppError) got = toolError(err.message);
      else got = toolError(`${tool} failed: ${(err as Error)?.name ?? "Error"}: ${(err as Error)?.message ?? err}`);
    }
    this.host.record(instance, "app_call", { tool, ok: !got.isError }, caller.channel ?? null);
    return got;
  }

  /** A tool its panel answers, asked of the instance's open panels (module doc). */
  private async askPanel(
    label: string,
    instance: Instance,
    tool: string,
    args: Record<string, unknown>,
    caller: Caller,
    pageWait: number,
  ): Promise<ToolResult> {
    const end = Date.now() + pageWait * 1000;
    while (!this.live.panelsOf(instance)) {
      if (Date.now() >= end)
        return toolError(`${tool}: ${label}'s panel answers it, and none is open: ask the user to open ${label}`);
      await new Promise((r) => setTimeout(r, 200));
    }
    const cid = randomBytes(8).toString("hex");
    const toolWait = this.toolWait;
    try {
      return await new Promise<ToolResult>((resolve) => {
        const timer = setTimeout(
          () => resolve(toolError(`${tool}: ${label}'s panel did not answer within ${g(toolWait)} s`)),
          toolWait * 1000,
        );
        this.asked.set(cid, {
          resolve: (r) => {
            clearTimeout(timer);
            resolve(r);
          },
          instance: instance.id,
        });
        this.live.tell(instance, { ag: "call", id: cid, tool, args, caller: callerDict(caller) });
      });
    } finally {
      this.asked.delete(cid);
    }
  }

  /** A panel's answer to a call it was asked: MCP's result, {content, isError}. AppError: no such call waits. */
  answerPanel(instance: Pick<Instance, "id">, cid: string, result: unknown): void {
    const waiting = this.asked.get(cid);
    if (!waiting || waiting.instance !== instance.id)
      throw new AppError(`${cid}: no call of this instance waits for an answer`, 404);
    const r = result as Record<string, unknown> | null;
    if (!r || typeof r !== "object" || !Array.isArray(r.content))
      throw new AppError("result: {content: [...], isError?}");
    this.asked.delete(cid);
    waiting.resolve({ content: [...r.content], isError: !!(r.isError ?? r.is_error ?? false) });
  }
}
