// The public contract's agents.* calls agents/ answers (the Python server's application_layer/server/apps/calls.py's
// rows of them, rule by rule): what any app asks of agents -- the agents attached to its instance and its group's,
// their state, a message, an answer, Esc, their transcript, a new one started. (agents.attached, attach and detach are
// relationships/'; agents.save the marks'.)
//
//     agents.list                the instance's agents (and, `all`, its group's others) as the home lists them,
//                                avatars and hues among what it says of each (overview/'s shared read, the page's);
//                                (1.18) `own`, whether the instance's app made it for the instance
//     agents.harnesses           the harnesses an agent can be started on here (AgentAPI's `harnesses`)
//     agents.state, states       what an agent is doing (AgentAPI's `state`), its name as the home lists it; each
//                                one's as it changes, looked at every STATES_EVERY seconds
//     agents.send                to an attached agent, apps/' sendAgent; to any other actor (or by an app asking
//                                message_actors alone; or, DESIGN.md step 44, to an agent of the instance's group by
//                                one asking message_agents, the gate's), apps/' Messenger (as Chat sends) -- "gatherer" the group's
//                                coordinator agent, started if it has none (relationships/'); of an app asking `chat`, the
//                                user's own (pane.ts)
//     agents.answer              AgentAPI's `answer` -- Chat's (the reader's own) marking the agent touched (step 26)
//     agents.interrupt           Esc typed (AgentAPI's `type`) as Chat types it, only while it works
//     agents.transcript          AgentAPI's `transcript`
//     agents.start               apps/' startAgent (attached); attach=false, an actor of the group started and sent its
//                                first message, as the page's message_actors does -- its own executor opened first
//                                where its harness has a machine part (step 25)
//     agents.close               (1.19) apps/' Messenger's closeOf: one of the instance's own agents closed (an app's
//                                job, its turn over); of an app asking `chat`, any agent (pane.ts's `close`: the list's ×)
//
// (1.25) An answer that names an agent names it `agent`, and `channel` as before, the same id (DESIGN.md, "Agent, not
// actor").
import fs from "node:fs";
import { AppError, type Answer, type Bound, type CallContext, Streamed } from "../interfaces/dispatch.ts";
import type { AgentsParts } from "../interfaces/agents.ts";
import { openExecutor } from "./starts.ts";
import { appSaid } from "./said.ts";
import { cut } from "../shared/text.ts";
import { agentError, notReadNow, refusals } from "./errors.ts";
import { isChat, type Pane } from "./pane/pane.ts";
import { objectOf, truthy } from "../shared/arguments.ts";
import { asText } from "../shared/text.ts";

type Row = Record<string, unknown>;

/** Esc: the key that stops a turn in every harness's screen. */
export const ESC = Buffer.from([0x1b]);
/** agents.send's name for the group's coordinator agent (1.2) */
export const GROUP_AGENT = "gatherer";
/** seconds between looks at the agents' states, for agents.states */
export const STATES_EVERY = 1.0;
/** and at their names (and, all=true, who they are): the whole home read */
export const NAMES_EVERY = 15.0;
/** How long a message sent from Chat to an agent's terminal opens a turn its state does not have yet: as long as its
 * state counts it at work (lighthouse/agents/knowledge/state/step.py's UNSEEN_SECONDS, `_sent_pending`). */
export const OPENING_SECONDS = 15.0;
/** what agents.state says an agent asks */
export const ASK_KINDS = ["question", "plan", "permission", "menu"];
/** the most of its words agents.state says */
export const ASK_CHARS = 2000;

const sleep = (ms: number, signal: AbortSignal) =>
  new Promise<void>((ok) => {
    if (signal.aborted) return ok();
    const t = setTimeout(done, ms);
    function done() {
      clearTimeout(t);
      signal.removeEventListener("abort", done);
      ok();
    }
    signal.addEventListener("abort", done, { once: true });
  });

const value = (x: unknown): unknown => x;

function isDirectory(where: string): boolean {
  try {
    return fs.statSync(where).isDirectory();
  } catch {
    return false;
  }
}

/** The agent's name as the home lists it: its text. */
function nameOf(a: Row | null | undefined): unknown {
  const name = (a ?? {}).name;
  return name && typeof name === "object" && !Array.isArray(name) ? ((name as Row).text ?? null) : (name ?? null);
}

/** What agents.list says of an agent: `own` (1.18), whether it is one of the instance's own agents. */
function said(channel: string, a: Row | null | undefined, inst: Bound, own: boolean): Row {
  const r = a ?? {};
  const first = (truthy(r.last_user_message) ? asText(r.last_user_message) : "").trim().split("\n", 1)[0];
  const words = cut(first, 200);
  return {
    channel,
    agent: channel,
    name: nameOf(r),
    avatar: r.avatar ?? null,
    folder: truthy(r.cwd) ? r.cwd : (inst.folder ?? null),
    status: value(r.status) ?? null,
    hue: r.avatar_hue ?? null,
    said: words || null,
    last: truthy(r.last) ? r.last : null,
    harness: r.harness ?? null,
    role: r.role ?? null,
    own,
  };
}

/** agents.state's answer but its name, of AgentAPI's AgentNow of an agent's state alone (its `state`): its state's
 * own code, its turn over unless it starts or runs, what it asks and its calls failing as `asking` and `failing` say
 * them, how its turn was cut off (`cut_off`: "esc", "closed"). */
export function stateOf(now: Row): Row {
  const status = now.code;
  return {
    status,
    turn_over: !(status === "running" || status === "starting"),
    asking: asking(now.asking as Row | null),
    failing: failing(asText(status), now.failing as Row | null, now.stop as Row | null),
    stopped: now.cut_off ?? null,
  };
}

function clip(v: unknown, chars: number): string {
  const text = typeof v === "string" ? v : v === null || v === undefined ? "" : asText(v);
  return Array.from(text).length <= chars ? text : `${cut(text, chars)}…`;
}

/** What agents.state says an agent asks -- {id, kind (ASK_KINDS), text, options: [{id, label}]} -- of AgentAPI's
 * view of it (AskView): a dialog its terminal shows, a menu as it starts or else a permission, in its question's
 * words or its title; a permission in what it is for, or its tool; a plan, in its words; a question, in its first
 * question's words, with that question's options by their labels (the first 20) -- its words cut to ASK_CHARS (a
 * dialog's as its screen shows them). */
export function asking(view: Row | null | undefined): Row | null {
  if (!truthy(view)) return null;
  const v = view as Row;
  let kind = v.kind;
  const id = truthy(v.id) ? asText(v.id) : "";
  if (kind === "dialog") {
    const options = ((truthy(v.options) ? v.options : []) as unknown[]).map((o) =>
      typeof o === "string"
        ? o
        : asText(o && typeof o === "object" && !Array.isArray(o) ? ((o as Row).label ?? null) : o),
    );
    return {
      id,
      kind: truthy(v.menu) ? "menu" : "permission",
      text: (truthy(v.said) ? v.said : truthy(v.title) ? v.title : "") as unknown,
      options: options.map((label, n) => ({ id: String(n), label })),
    };
  }
  let options: string[] = [];
  let words: unknown;
  if (kind === "permission") words = truthy(v.said) ? v.said : truthy(v.tool) ? v.tool : "";
  else if (kind === "plan") words = truthy(v.plan) ? v.plan : "";
  else {
    const first = ((truthy(v.questions) ? v.questions : [{}]) as Row[])[0] ?? {};
    words = truthy(first.question) ? first.question : "";
    options = ((truthy(first.options) ? first.options : []) as Row[]).map((o) => asText(o.label ?? null)).slice(0, 20);
    kind = ASK_KINDS.includes(kind as string) ? kind : "question";
  }
  return {
    id,
    kind,
    text: clip(words, ASK_CHARS),
    options: options.map((label, n) => ({ id: String(n), label })),
  };
}

/** agents.state's {error, retry_at} of an agent's calls failing (AgentAPI's FailingNow) -- while it is at work, or
 * asks, or starts -- or of its error (its turn stopped by one: its record's `stop`, else its calls'); null else. */
export function failing(status: string, failed: Row | null | undefined, stop: Row | null | undefined): Row | null {
  let error: unknown;
  if (truthy(failed) && !["error", "idle", "stopped", "closed"].includes(status)) error = (failed as Row).error;
  else if (status === "error")
    error = (truthy(stop) ? (stop as Row).error : null) || (truthy(failed) ? (failed as Row).error : null) || null;
  else return null;
  return { error: truthy(error) ? asText(error) : "", retry_at: null };
}

export class Calls {
  readonly parts: AgentsParts;
  readonly pane: Pane;

  constructor(parts: AgentsParts, pane: Pane) {
    this.parts = parts;
    this.pane = pane;
  }

  private get agents() {
    return this.parts.agents;
  }

  /** The home as the page lists it, each actor with its avatar and hue (overview/'s shared read, the one every stream a
   * change woke shares -- never the agent layer's `home_agents`, which has no avatars); not read now: an empty one. */
  private async pageHome(): Promise<Row> {
    try {
      return await this.parts.home.read(true);
    } catch (err) {
      if (notReadNow(err)) return {};
      throw err;
    }
  }

  /** The instance's group's agents (or `groupName`'s) as the home lists them, by channel. */
  private async summaries(c: { instance: Bound | null }, groupName: string | null = null): Promise<Map<string, Row>> {
    const named = groupName || (c.instance !== null ? c.instance.gatherer : null);
    const home = await this.pageHome();
    const group = ((home.gatherers as Row[] | undefined) ?? []).find((g) => g.name === named);
    const out = new Map<string, Row>();
    for (const a of ((group ?? {}).agents as Row[] | undefined) ?? [])
      if (truthy(a.channel)) out.set(a.channel as string, a);
    return out;
  }

  /** The agent as the home lists it, in whichever group it is (a call of the compositor's: bound to no instance). */
  private async listedAnywhere(channel: string): Promise<Row | null> {
    const home = await this.pageHome();
    for (const g of (home.gatherers as Row[] | undefined) ?? [])
      for (const a of (g.agents as Row[] | undefined) ?? []) if (a.channel === channel) return a;
    return null;
  }

  private mine(c: CallContext): string[] {
    return c.instance ? this.parts.attached(c.instance) : [];
  }

  private async list(c: CallContext, a: Row): Promise<Row[]> {
    const inst = c.instance as Bound;
    const mine = this.mine(c);
    const own = new Set((inst && this.parts.apps.ownAgents?.ofInstance(inst.id)) || []);
    const by = await this.summaries(c);
    const out = mine.map((ch) => said(ch, by.get(ch), inst, own.has(ch)));
    if (truthy(a.all))
      for (const ch of [...by.keys()].sort()) if (!mine.includes(ch)) out.push(said(ch, by.get(ch), inst, own.has(ch)));
    return out;
  }

  /** What an agent is doing, as agents.state answers it ({status, turn_over, asking, failing, stopped, name}):
   * `stateOf` AgentAPI's `state`, and its name as the home lists it. */
  private async state(c: CallContext, channel: string, summary?: Row | null): Promise<Row> {
    const s = stateOf((await this.agents.call("state", { agent: channel })) as Row);
    if (summary === undefined || summary === null)
      // (with no instance: wherever the home lists it)
      summary = c.instance !== null ? (await this.summaries(c)).get(channel) : await this.listedAnywhere(channel);
    return { ...s, name: nameOf(summary) };
  }

  /** Each agent's state as it changes ({channel, state}): looked at every STATES_EVERY seconds, until cancelled. */
  private states(c: CallContext, a: Row): Streamed {
    return new Streamed(this.stateItems(c, a));
  }

  private async *stateItems(c: CallContext, a: Row): AsyncGenerator<Row> {
    const seen = new Map<string, string>();
    let by = new Map<string, Row>();
    let read = 0.0;
    while (!c.signal.aborted) {
      if (this.parts.now() - read > NAMES_EVERY) {
        // the home read now and then: names, the group's actors
        by = await this.summaries(c);
        read = this.parts.now();
      }
      const mine = this.mine(c);
      const channels = [...mine, ...(truthy(a.all) ? [...by.keys()].sort().filter((ch) => !mine.includes(ch)) : [])];
      for (const ch of channels) {
        let now: Row;
        try {
          now = await this.state(c, ch, by.get(ch) ?? null);
        } catch (err) {
          if (agentError(err) || err instanceof AppError) continue;
          throw err;
        }
        const sig = JSON.stringify(now);
        if (seen.get(ch) !== sig) {
          seen.set(ch, sig);
          yield { channel: ch, agent: ch, state: now };
        }
      }
      await sleep(STATES_EVERY * 1000, c.signal);
    }
  }

  /** The harnesses an agent can be started on here, as the page's own start menus offer them (those the home can
   * start that run in a terminal here: AgentAPI's `harnesses`), the default first. */
  private async harnesses(): Promise<Row[]> {
    let known: Row[];
    try {
      known = (await this.agents.call("harnesses", {})) as Row[];
    } catch (err) {
      if (!agentError(err)) throw err;
      known = [];
    }
    return known.filter((h) => truthy(h.terminal ?? true)).map((h) => ({ name: h.name, label: h.label }));
  }

  private async send(c: CallContext, a: Row): Promise<Row> {
    if (isChat(c)) return this.pane.send(c, a); // the system tier's: the user's own, as Chat sends it
    let channel = asText(a.channel);
    const text = a.text;
    const inst = c.instance as Bound;
    const caps = c.who.manifest.capabilities as Record<string, unknown> | undefined;
    // (1.11) one of its [[messages]] kinds: kept as the app's message, not the user's
    const said = a.kind === undefined || a.kind === null ? null : appSaid(c.who.manifest, a.kind, a.fields, text);
    if (this.mine(c).includes(channel) && truthy(caps?.message_agents))
      await this.parts.apps.sendAgent(c.who.name, this.parts.instance(inst), channel, text, said ?? undefined);
    else {
      if (!truthy(typeof text === "string" ? text.trim() : text)) throw new AppError("agents.send: what to say?", 400);
      if (channel === GROUP_AGENT)
        // the group's coordinator agent, started if it has none
        channel = asText((await this.parts.coordinator(inst.gatherer, null, null)).session_id);
      await this.parts.apps.messenger.send(inst.gatherer, channel, text as string, c.who.name, said);
    }
    return { channel, agent: channel };
  }

  /** Its turn stopped as Chat's Esc stops it: Esc typed into the terminal the platform runs for it (AgentAPI's
   * `type`) -- Esc is the key that stops a turn in every harness's screen, held by the terminal while the platform's
   * own keys go in (a message pasted) -- and only while it works or asks, or a message sent to it opens its turn:
   * never while it starts (Esc would answer its harness's first menu: "No" to trusting its folder) or is idle (Claude
   * Code takes Esc twice for its rewind). An agent the platform runs headless (its process, no terminal: `pid`) is
   * stopped by its driver instead, the same call. Refused: no process of the platform's; nothing to stop. */
  private async interrupt(_c: CallContext, a: Row): Promise<null> {
    const channel = asText(a.channel);
    const row = (await this.agents.call("session", { agent: channel })) as Row | null;
    const sid = (row ?? {}).session_id;
    if (!truthy(sid) || !(truthy((row as Row).terminal) || truthy((row as Row).pid)))
      throw new AppError(`${channel}: no process of the platform's to stop its turn in`, 404);
    if ((row as Row).status === "starting")
      throw new AppError(`${channel} is starting: Esc would answer its harness's menu, not stop a turn`, 409, "busy");
    if (!(await this.atWork(channel, row as Row)))
      throw new AppError(`${channel} is not at work: no turn to stop`, 409);
    await this.agents.call("type", { terminal: sid, data: ESC.toString("base64") });
    return null;
  }

  /** Whether the agent works or asks (its state), or a message sent to its terminal (`row`: its session's, as the
   * runtime lists it) opened a turn its state does not have yet -- as Chat's own Esc is sent (apps/chat's esc.ts).
   * (2026-12-15) One the runtime here holds no process of (`pid`: another Lighthouse instance runs it) lists none of its
   * sends: this platform's own last send to it, taken by the agent layer, counts the same. */
  private async atWork(channel: string, row: Row): Promise<boolean> {
    try {
      const code = ((await this.agents.call("state", { agent: channel })) as Row).code;
      if (code === "running" || code === "asking") return true;
    } catch (err) {
      if (!agentError(err)) throw err;
    }
    const now = this.parts.now();
    const mine = this.pane.sentLast(channel);
    if (!truthy(row.pid) && mine !== undefined && now - mine < OPENING_SECONDS) return true;
    return ((truthy(row.sent) ? row.sent : []) as unknown[]).some(
      (s) =>
        !!s &&
        typeof s === "object" &&
        !Array.isArray(s) &&
        now - Number(truthy((s as Row).at) ? (s as Row).at : 0) < OPENING_SECONDS,
    );
  }

  private async start(c: CallContext, a: Row): Promise<string> {
    const text = a.text;
    const inst = c.instance as Bound;
    // (1.16) its first message one of its [[messages]] kinds: kept as the app's message, as agents.send's
    const said = a.kind === undefined || a.kind === null ? null : appSaid(c.who.manifest, a.kind, a.fields, text);
    if (a.attach !== false)
      return this.parts.apps.startAgent(c.who.name, this.parts.instance(inst), text, {
        name: a.name ?? null,
        harness: a.harness ?? null,
        model: a.model ?? null,
        folder: a.folder ?? null,
        said,
      });
    if (!truthy(typeof text === "string" ? text.trim() : text))
      throw new AppError("agents.start: its first message?", 400);
    const where = truthy(a.folder) ? (a.folder as string) : inst.folder;
    if (!where || !isDirectory(where))
      throw new AppError(`agents.start: which folder it works in${where ? ` (${where}: no such folder)` : ""}`, 400);
    const cwd = fs.realpathSync(where);
    const spec = {
      group: inst.gatherer,
      cwd,
      harness: truthy(a.harness) ? a.harness : "", // (none named: the home's default)
      model: a.model ?? null,
      name: a.name ?? null,
      permission_mode: "auto",
      driver: "terminal",
      message: null,
      role: null,
      alone: false,
      contributions: null,
    };
    const started = (await this.agents.call("start", { spec })) as Row;
    const agent = asText(started.agent);
    if (started.machine === true) await openExecutor(this.parts, { gatherer: inst.gatherer, session_id: agent, cwd });
    await this.parts.apps.messenger.send(inst.gatherer, agent, text as string, c.who.name, said);
    return agent;
  }

  /** Each call's answer (module doc), for the gate. */
  answers(): Record<string, Answer> {
    const table: Record<string, Answer> = {
      "agents.list": (c, a) => this.list(c, a),
      "agents.harnesses": () => this.harnesses(),
      "agents.state": (c, a) => this.state(c, asText(a.channel)),
      "agents.states": (c, a) => this.states(c, a),
      "agents.send": (c, a) => this.send(c, a),
      "agents.answer": async (c, a) => {
        await this.agents.call("answer", {
          agent: asText(a.channel),
          ask_id: asText(a.call),
          choice: objectOf(a.choice),
        });
        // (Chat's: the reader's own)
        if (isChat(c))
          try {
            this.parts.touched?.(asText(a.channel), truthy(a.group) ? asText(a.group) : null);
          } catch (err) {
            // The agent has its answer already. A reader mark failure must not turn that into a failed answer.
            this.parts.say(
              `Could not record the reader's touch of ${asText(a.channel)} after agents.answer: ${String(err)}`,
            );
          }
        return null;
      },
      "agents.interrupt": (c, a) => this.interrupt(c, a),
      "agents.transcript": async (c, a) =>
        this.agents.call("transcript", {
          agent: asText(a.channel),
          after: a.after ?? null,
          before: a.before ?? null,
          group: isChat(c) ? await this.pane.groupOf(c, a) : (c.instance as Bound).gatherer,
        }),
      "agents.start": (c, a) => this.start(c, a),
      "agents.close": async (c, a) => {
        if (isChat(c)) return this.pane.close(c, a); // the system tier's: any agent, as the list's × closes it
        const messenger = this.parts.apps.messenger;
        if (!messenger.closeOf) throw new AppError("agents.close: no app's own agents are kept here", 404);
        await messenger.closeOf(
          this.parts.instance(c.instance as Bound),
          a.channel,
          c.who.manifest.label || c.who.name,
        );
        return null;
      },
    };
    return Object.fromEntries(Object.entries(table).map(([k, fn]) => [k, refusals(fn)]));
  }
}
