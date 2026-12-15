// An agent's pane's streams, as it changes (the Python server's application_layer/server/apps/pane.py's `view`,
// `watch_events`, `now` and what they read, rule by rule): each woken by overview/'s hub as the page's stream is -- a
// change of the home, or of the agent (`watch(group, channel)`) -- and looked at every KEEPALIVE besides, a ring lost
// or time alone changing what it shows (Running, Idle); after a wake, the rest of a burst waited for (COALESCE: a call
// stores many events).
//
//     agents.view           {detail} (agent_pane's detailOf) and {actor}, {harnesses} (`listed`: overview/'s shared
//                           read), each as it changes
//     agents.watch_events   {page}: the agent's events as they are stored, a page at a time from a cursor
//     agents.now            {now}: what is its own now and not an event, as the home lists it (`recordNow`)
import { AppError, type CallContext, Streamed } from "../../interfaces/dispatch.ts";
import type { AgentsParts, AvatarFields } from "../../interfaces/agents.ts";
import type { HomeWatch } from "../../interfaces/overview.ts";
import { detailOf, signature } from "./details.ts";
import { notFound, messageOf } from "../errors.ts";
import type { Pane } from "./pane.ts";
import { decimal, listOf, truthy, wholeOr, wholeOrNone } from "../../shared/arguments.ts";
import { asText } from "../../shared/text.ts";

type Row = Record<string, unknown>;

const sleep = (ms: number) => new Promise<void>((ok) => setTimeout(ok, ms));

export class Views {
  readonly parts: AgentsParts;
  readonly pane: Pane;

  constructor(parts: AgentsParts, pane: Pane) {
    this.parts = parts;
    this.pane = pane;
  }

  private get home() {
    return this.parts.home;
  }

  /** A stream of `items` on a watch of the hub (of the agent `channel` of `group`): the watch woken as it is cancelled
   * -- its wait ends -- and let go once the stream ends. */
  private watched(
    c: CallContext,
    group: string,
    channel: string,
    items: (watch: HomeWatch, cancelled: () => boolean) => AsyncGenerator<Row>,
  ): Streamed {
    const held: HomeWatch[] = []; // its watch on the hub, once the stream runs: woken to cancel
    const home = this.home;
    const cancelled = () => c.signal.aborted;
    async function* run(): AsyncGenerator<Row> {
      const watch = home.watch(group, channel);
      held.push(watch);
      try {
        yield* items(watch, cancelled);
      } finally {
        home.drop(watch);
      }
    }
    const wake = () => held.forEach((w) => w.wake());
    c.signal.addEventListener("abort", wake, { once: true });
    return new Streamed(run(), wake);
  }

  /** Retain a separate stream so text chunks never trigger home or history reads. */
  async liveReply(c: CallContext, a: Row): Promise<Streamed> {
    const group = await this.pane.groupOf(c, a);
    const feed = await this.parts.agents.feed("live_replies", { agent: asText(a.channel), group });
    if (c.signal.aborted) feed.cancel();
    return new Streamed(feed, () => feed.cancel());
  }

  /** The agent as it changes (module doc): `detail`, {detail} at once and each time the agent changes; and, `actor`,
   * {actor} (the agent as the home lists it: `listed`) and {harnesses} at once and each time the home does, or time
   * alone changes it (Running, Idle), looked at every KEEPALIVE. Refused asking neither. */
  async view(c: CallContext, a: Row): Promise<Streamed> {
    const channel = asText(a.channel);
    const group = await this.pane.groupOf(c, a);
    const detail = truthy(a.detail);
    const actor = truthy(a.actor);
    if (!(detail || actor)) throw new AppError("agents.view: neither `detail` nor `actor` asked for", 400);
    return this.watched(c, group, channel, (watch, cancelled) =>
      this.viewItems(watch, cancelled, group, channel, detail, actor),
    );
  }

  private async *viewItems(
    watch: HomeWatch,
    cancelled: () => boolean,
    group: string,
    channel: string,
    detail: boolean,
    actor: boolean,
  ): AsyncGenerator<Row> {
    const sent = new Map<string, string>();
    while (!cancelled()) {
      // woken by the hub, as the page's stream is; or KEEPALIVE on
      const woken = await watch.wait(this.home.timing.keepalive * 1000);
      if (cancelled()) return;
      if (woken && sent.size) await sleep(this.home.timing.coalesce * 1000); // the rest of a burst
      const [homeChanged, changed] = watch.take();
      const emit = (name: string, value: unknown): Row[] => {
        const sig = signature(value);
        if (sent.get(name) === sig) return [];
        sent.set(name, sig);
        return [{ [name]: value }];
      };
      if (actor && (changed || homeChanged || !woken)) {
        for await (const [name, value] of this.listed(group, channel)) yield* emit(name, value);
      }
      if (detail && changed) yield* emit("detail", await detailOf(this.parts.agents, group, channel));
    }
  }

  /** The selected agent's live record, decorated with cached platform metadata, then the harness options. */
  private async *listed(group: string, channel: string): AsyncGenerator<[string, unknown]> {
    const cached = this.home.cached?.();
    let found: Row | undefined;
    try {
      [found] = (await this.parts.agents.call("home_records", { group, agents: [channel] })) as Row[];
    } catch (err) {
      this.parts.say(`platform: agents.view's agent not read now (${messageOf(err)})`);
      return;
    }
    const agents = this.cachedAgents(cached, group);
    const listed = agents.find((r) => r.channel === channel);
    let record: Row | null = null;
    if (found) {
      const actor = { ...found };
      let avatar: AvatarFields | null | undefined;
      try {
        avatar = this.parts.avatar?.(group, channel);
      } catch (err) {
        this.parts.say(`platform: agents.view's avatar not read now (${messageOf(err)})`);
      }
      if (avatar !== undefined)
        Object.assign(actor, avatar ?? { avatar: null, avatar_hue: null, avatar_hello: null, avatar_motion: null });
      if (listed) {
        const keys = avatar === undefined ? ["avatar", "avatar_hue", "avatar_hello", "avatar_motion"] : [];
        for (const key of [...keys, "lead", "touched"]) {
          if (key in listed) actor[key] = listed[key];
        }
        const previous = listed.session as Row | undefined;
        if (found.session && previous) {
          const session = { ...(found.session as Row) };
          if (previous.over && session.role === "coordinator") session.over = previous.over;
          if (!session.role && typeof previous.role === "string" && previous.role.startsWith("{")) {
            actor.role = session.role = previous.role;
          }
          actor.session = session;
        }
      }
      const session = found.session as Row | undefined;
      const filing = session && !found.instance && this.parts.filingStatus?.(session);
      if (filing) actor.initial_filing = filing;
      record = this.withNotifications(actor, channel, agents);
    }
    yield ["actor", record];
    try {
      const home = cached ?? ((await this.parts.agents.call("start_options", {})) as Row);
      yield [
        "harnesses",
        {
          info: home.harness_info ?? {},
          default: home.harness_default ?? null,
          ...(Array.isArray(home.harnesses) ? { available: home.harnesses } : {}),
          ...("terminals" in home ? { terminals: home.terminals } : {}),
        },
      ];
    } catch (err) {
      this.parts.say(`platform: agents.view's harness options not read now (${messageOf(err)})`);
    }
  }

  /** The agent's events as they are stored (module doc): items {page} -- the pages from `after` to the newest at once,
   * the first even when empty; then, each time the hub wakes the stream for the agent (and every KEEPALIVE, a ring
   * lost), the pages read on from the last one's `next` (and `reads_next`) that bring events or reads, or whose
   * withdrawn events changed. A page `remade` (its database made again) is sent, then the
   * agent's events read again from the start. */
  async watchEvents(c: CallContext, a: Row): Promise<Streamed> {
    const channel = asText(a.channel);
    const group = await this.pane.groupOf(c, a);
    const scoped = c.who.firstParty && c.who.name === "chat";
    return this.watched(c, group, channel, (watch, cancelled) =>
      this.eventItems(watch, cancelled, a, group, channel, scoped),
    );
  }

  private async *eventItems(
    watch: HomeWatch,
    cancelled: () => boolean,
    a: Row,
    group: string,
    channel: string,
    scoped: boolean,
  ): AsyncGenerator<Row> {
    let after = wholeOr(a, "after", 0);
    let readsAfter = wholeOrNone(a, "reads_after");
    let source: unknown = null;
    let withdrawn: unknown = null;
    let first = true;
    while (!cancelled()) {
      if (!first) {
        const woken = await watch.wait(this.home.timing.keepalive * 1000);
        if (cancelled()) return;
        if (woken) await sleep(this.home.timing.coalesce * 1000); // the rest of a burst
        // A change of another agent's has nothing for this page: a page holds its agent's own rows alone (its channel's,
        // what was written to it by others too -- a message, an app's notice -- and its reads and withdrawals), and a
        // ring of them names it, or none (unknown: every agent's). Read at each KEEPALIVE besides, a ring lost.
        const [, concerned] = watch.take();
        if (woken && !concerned) continue;
      }
      for (;;) {
        // to the newest, a page at a time
        const page = await this.pane.eventsPage(a, channel, group, after, readsAfter, null, scoped);
        if (!first && page.source !== source) page.remade = true;
        source = page.source;
        if (
          first ||
          truthy(page.remade) ||
          truthy(page.events) ||
          truthy(page.reads) ||
          signature(page.withdrawn) !== signature(withdrawn)
        )
          yield { page };
        first = false;
        withdrawn = page.withdrawn;
        if (truthy(page.remade)) {
          // its database made again: from the start
          after = 0;
          readsAfter = readsAfter !== null ? -1 : null;
          continue;
        }
        after = page.next as number;
        if (readsAfter !== null) readsAfter = page.reads_next as number;
        if (!(truthy(page.more) || truthy(page.reads_more)) || cancelled()) break;
      }
    }
  }

  /** The selected agent's current status, or null if the agent has gone. */
  async nowOf(group: string, channel: string): Promise<Row | null> {
    try {
      const now = (await this.parts.agents.call("agent_now", { agent: channel, group })) as Row;
      return this.withNotifications(now, channel, this.cachedAgents(this.home.cached?.(), group));
    } catch (err) {
      if (notFound(err)) return null;
      throw err;
    }
  }

  private cachedAgents(home: Row | undefined | null, group: string): Row[] {
    return ((home?.gatherers as Row[] | undefined)?.find((g) => g.name === group)?.agents ?? []) as Row[];
  }

  private withNotifications(record: Row, channel: string, agents: Row[]): Row {
    if (record.status === "closed") return record;
    const session = (record.session ?? agents.find((a) => a.channel === channel)?.session) as Row | undefined;
    const startedAs = session?.started_as;
    const channels = typeof startedAs === "string" && startedAs !== channel ? [channel, startedAs] : [channel];
    const names = (target: string) => {
      const name = agents.find(
        (r) => r.channel === target || (r.session as Row | undefined)?.started_as === target,
      )?.name;
      return typeof name === "string" ? name : asText((name as Row | undefined)?.text ?? "");
    };
    const pending = this.parts.notifications?.(channels, names) ?? [];
    return pending.length ? { ...record, background: [...listOf(record.background), ...pending] } : record;
  }

  /** What is the agent's own now and not an event (module doc): items {now} at once, and each time it changes -- the
   * home changed, or time alone changed it (looked at every KEEPALIVE). */
  async now(c: CallContext, a: Row): Promise<Streamed> {
    const channel = asText(a.channel);
    const group = await this.pane.groupOf(c, a);
    return this.watched(c, group, channel, (watch, cancelled) => this.nowItems(watch, cancelled, group, channel));
  }

  private async *nowItems(
    watch: HomeWatch,
    cancelled: () => boolean,
    group: string,
    channel: string,
  ): AsyncGenerator<Row> {
    let sent: string | null = null;
    while (!cancelled()) {
      const woken = await watch.wait(this.home.timing.keepalive * 1000);
      if (cancelled()) return;
      if (woken && sent !== null) await sleep(this.home.timing.coalesce * 1000);
      const [, changed] = watch.take();
      if (woken && !changed && sent !== null) continue;
      const value = await this.nowOf(group, channel);
      const sig = signature(value);
      if (sig !== sent) {
        sent = sig;
        yield { now: value };
      }
    }
  }
}

/** The state's own code of a status in the page's messageOf, for a record from before records carried it (`recordNow`). */
const CODES: Readonly<Record<string, string>> = {
  running: "running",
  background: "background",
  asking: "asking",
  idle: "idle",
  error: "error",
  closed: "closed",
};

const get = (o: Row, k: string): unknown => o[k] ?? null;

/** When the last answer from the page was typed into its terminal (the home's `answer`, else its session's): null for
 * none (records.py's `_answered`). */
function answeredAt(record: Row, s: Row): number | null {
  const given = (truthy(record.answer) ? record.answer : truthy(s.answer) ? s.answer : {}) as Row;
  return typeof given.at === "number" ? given.at : null;
}

/** An agent's record as the home lists it (AgentAPI's AgentRecord: its `status` and the rest, its `state` -- the
 * state's own messageOf -- and its `session`, the runtime's row) as agents.now answers it: AgentAPI's AgentNow's fields. */
export function recordNow(group: string, record: Row): Row {
  const state = (truthy(record.state) ? record.state : {}) as Row;
  const s = (truthy(record.session) ? record.session : {}) as Row;
  const status = truthy(record.status) ? asText(record.status) : "idle";
  return {
    agent: asText(record.channel),
    group,
    status,
    code: truthy(state.code) ? asText(state.code) : (CODES[status] ?? "idle"),
    turn_over: truthy("turn_over" in record ? record.turn_over : true),
    running: truthy(record.running),
    stopped: get(record, "stopped"),
    cut_off: get(state, "cut_off"),
    cut: get(state, "cut"),
    stop: get(state, "stop"),
    failing: get(record, "failing"),
    asking: get(record, "asking"),
    background: truthy(record.background) ? listOf(record.background) : [],
    taken_back: get(record, "taken_back"),
    queued: truthy(s.queued) ? listOf(s.queued).map(asText) : [],
    sent: truthy(s.sent) ? listOf(s.sent) : [],
    unsent: truthy(s.unsent) ? listOf(s.unsent) : [], // (step 41) taken, never given its harness: Chat says each
    waiting_for: truthy(s.waiting_for) ? asText(s.waiting_for) : null, // what its held messages wait for (its tools)
    native_only: truthy(s.native_only), // its run started without the application's tools (its server away)
    ended: truthy(s.ended) ? decimal(s.ended) : 0.0,
    terminal: {
      open: truthy(s.terminal),
      shown: get(s, "shown"),
      box: get(s, "box"),
      stopped_at: get(s, "stopped_at"),
      typed: get(s, "typed"),
      answered: answeredAt(record, s),
    },
    harness: truthy(record.harness) ? record.harness : null,
    esc_takes_back: truthy(state.takes_back),
    queue_ends_with_process: truthy(state.queue_ends),
    as_of: wholeOr(state, "as_of", 0),
    todos: truthy(record.todos) ? listOf(record.todos) : [], // (step 30) its own list, as its task tools left it
    todos_at: get(record, "todos_at"),
  };
}
