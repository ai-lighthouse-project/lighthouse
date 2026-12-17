// (37.3a, DESIGN.md "Step 37": coordination as the lighthouse app) What the `coordinate` capability adds for the lighthouse
// app's coordination tools (for_apps.ts registers them): an agent call made as the agent whose call the app answers,
// and the grants that let the app act for an agent once that call is over (grants.ts) -- every rule of who reaches whom,
// what an agent is told, and when a watch or a subagent is due, the agent layer's (AgentAPI 10.31), every grant checked
// here.
//
//     actors.call_as {call, op, args}    one of CALL_AS's agent calls (actors_<op>) as the call's agent, answered as its
//                                        tool answers it; a new subagent not started to stay, or a follow-up its
//                                        starter sends it once closed so, given its CLOSE_ANSWERED grant (`grant`)
//     grants.mint {call, ref}            a TELL_END grant: the call's agent told of `ref`'s end, once (actors_when);
//                                        `target`: ref as `lighthouse actors when` shows it to the agent, `group` its
//     actors.shown {call, refs}          (37.3b) each agent as `lighthouse actors watches` shows it to the call's agent
//                                        ({id} alone for one it does not reach)
//     grants.revoke {call, grant}        its own grant withdrawn (actors_unwatch)
//     grants.handover {} / grants.handed {ids, subagents}   (37.3b) the agent layer's waiting watches, each with its
//                                        TELL_END grant minted here, word for word, and its open subagents (not to
//                                        stay, not touched), each with its CLOSE_ANSWERED -- the one other place that
//                                        mints; those the app keeps: minted no more, no longer looked at there
//     watches.look {watches}             each watch (with its grant) looked at by the agent layer: its group, seen at
//                                        work, due or not -- one whose grant is refused not looked at, said; one the
//                                        app ended itself (`ended`) not looked at, its grant closed, said refused
//     watches.tell {watch}               its telling, if the agent layer's look finds it due now: its grant claimed,
//                                        used once told (or not tellable at all, as today), given back where its
//                                        watcher's box is busy (told at a later look). `retry`: nothing was asked of
//                                        the agent layer's telling (its grant not claimed, or its look not answered)
//                                        -- safe to ask again; `unsettled`: answered, its grant not yet closed
//     subagents.look {subagents}         each subagent (with its grant) looked at: answered or not; one the user
//                                        touched: its grant revoked, said
//     subagents.close {id, grant}        closed, if the agent layer finds it answered and the user has not touched it
//
// A grant is presented by the app it was minted for alone (`who`), for its act, target and asker alone.
import type { ToolResult } from "../interfaces/apps.ts";
import { actorOf, type Row } from "../interfaces/agents.ts";
import { AppError, type CallContext } from "../interfaces/dispatch.ts";
import { textOf } from "../shared/text.ts";
import { CLOSE_ANSWERED, type Grant, type Grants, TELL_END, UNDER_WAY } from "./grants.ts";

/** The agent calls an app may make as the agent whose call it answers (actors.call_as): actors_<op>. */
export const CALL_AS = ["send", "new", "close", "wait", "list", "show", "who", "coordinators", "apps"];

/** What the coordinate calls ask of the rest of the platform. */
export interface CoordinateParts {
  /** the agent whose call of a tool of `app` with the id `call` is answered now (tools.ts's `forCall`) */
  forCall(call: string, app: string): Row;
  /** an agent call asked as the agent of `row` (tools.ts's `asAgent`) */
  asAgent(row: Row, op: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<ToolResult>;
  /** (37.3b) what the app did for its call `call` (flights.ts): passed it on (the agent call's answer), or else */
  began(call: string, app: string, what: { passed?: Promise<ToolResult>; effect?: boolean }): void;
  /** the agent service asked as the platform */
  askService(op: string, args: Record<string, unknown>): Promise<unknown>;
  grants: Grants;
  /** whether the user touched the agent `channel` (relationships/marks/touched.ts) */
  touched(channel: string): boolean;
}

type Dict = Record<string, unknown>;
const isDict = (v: unknown): v is Dict => typeof v === "object" && v !== null && !Array.isArray(v);
const textPart = (r: ToolResult): string => (r.content[0] as { text?: string } | undefined)?.text ?? "";
/** a watch as the agent layer takes it: without its grant */
const bare = (w: Dict): Dict => Object.fromEntries(Object.entries(w).filter(([k]) => k !== "grant"));

export class Coordinate {
  private p: CoordinateParts;

  constructor(parts: CoordinateParts) {
    this.p = parts;
  }

  answers(): Record<string, (c: CallContext, a: Dict) => unknown> {
    return {
      "actors.call_as": (c, a) => this.callAs(c, a),
      "grants.mint": (c, a) => this.mint(c, a),
      "actors.shown": (c, a) => this.shown(c, a),
      "grants.revoke": (c, a) => this.revoke(c, a),
      "grants.handover": (c) => this.handover(c),
      "grants.handed": (c, a) => this.handed(c, a),
      "watches.look": (c, a) => this.look(c, a),
      "watches.tell": (c, a) => this.tell(c, a),
      "subagents.look": (c, a) => this.subagentsLook(c, a),
      "subagents.close": (c, a) => this.subagentClose(c, a),
    };
  }

  private async callAs(c: CallContext, a: Dict): Promise<Dict> {
    const row = this.p.forCall(textOf(a.call), c.who.name);
    const op = textOf(a.op);
    if (!CALL_AS.includes(op))
      throw new AppError(
        `${op || "(none)"}: not an agent call an app makes for its agent (${CALL_AS.join(", ")})`,
        403,
      );
    const args = isDict(a.args) ? a.args : {};
    const asked = this.p.asAgent(row, `actors_${op}`, args, c.signal);
    this.p.began(textOf(a.call), c.who.name, { passed: asked });
    const got = await asked;
    const out: Dict = { ...got };
    if (got.isError || (op !== "new" && op !== "send")) return out;
    const me = actorOf(row);
    let answer: Dict;
    try {
      answer = JSON.parse(textPart(got)) as Dict;
    } catch {
      return out;
    }
    if (op === "new" && args.subagent === true && args.stay !== true) {
      const sub = textOf((answer.actor as Dict | undefined)?.channel);
      if (sub) Object.assign(out, { grant: this.p.grants.mint(c.who.name, CLOSE_ANSWERED, me, sub), subagent: sub });
    } else if (op === "send") {
      const to = textOf((answer.to as Dict | undefined)?.channel) || textOf((answer.to as Dict | undefined)?.id);
      const was = to ? this.p.grants.latest(c.who.name, CLOSE_ANSWERED, me, to) : null;
      if (was !== null && was.used_at !== null && was.revoked_at === null)
        Object.assign(out, { grant: this.p.grants.mint(c.who.name, CLOSE_ANSWERED, me, to), subagent: to });
    }
    return out;
  }

  private async mint(c: CallContext, a: Dict): Promise<Dict> {
    const me = actorOf(this.p.forCall(textOf(a.call), c.who.name));
    const found = (await this.p.askService("actors_find", { ref: textOf(a.ref), actor: me, shown: true })) as Dict;
    const target = textOf(found.channel) || textOf(found.id);
    if (!target) throw new AppError(`${textOf(a.ref)}: no such agent`, 404);
    if (target === me) throw new AppError("that is you: your turn is over when you end it");
    this.p.began(textOf(a.call), c.who.name, { effect: true });
    return {
      grant: this.p.grants.mint(c.who.name, TELL_END, me, target),
      target: found.shown,
      group: found.group,
      status: found.status,
    };
  }

  /** (37.3b) Each of `refs` as `lighthouse actors watches` shows it to the call's agent: {id} for one it does not reach. */
  private async shown(c: CallContext, a: Dict): Promise<Dict> {
    const me = actorOf(this.p.forCall(textOf(a.call), c.who.name));
    const refs = (Array.isArray(a.refs) ? a.refs : []).map((r) => textOf(r)).filter(Boolean);
    const out: Dict[] = [];
    for (const ref of refs) {
      try {
        const found = (await this.p.askService("actors_find", { ref, actor: me, shown: true })) as Dict;
        out.push(isDict(found.shown) && textOf(found.id) === ref ? found.shown : { id: ref });
      } catch (err) {
        const name = String((err as { name?: unknown })?.name);
        if (err instanceof AppError || ["RpcError", "Refused", "AgentAPIError"].includes(name)) out.push({ id: ref });
        else throw err; // (not reached, or gone: {id}, as the agent layer showed one -- any other trouble the call's)
      }
    }
    return { shown: out };
  }

  private revoke(c: CallContext, a: Dict): Dict {
    const me = actorOf(this.p.forCall(textOf(a.call), c.who.name));
    this.p.began(textOf(a.call), c.who.name, { effect: true });
    const g = this.p.grants.revoke(c.who.name, textOf(a.grant), "withdrawn", me);
    return { revoked: g.revoked_at !== null };
  }

  private async handover(c: CallContext): Promise<Dict> {
    const got = (await this.p.askService("watches_handover", {})) as { watches: Dict[]; next: number };
    const minted = this.p.grants.handOver(
      c.who.name,
      got.watches.map((w) => ({ id: Number(w.id), watcher: textOf(w.watcher), target: textOf(w.target) })),
    );
    const grantOf = new Map(minted.map((m) => [m.id, m.token]));
    const subs = ((await this.p.askService("subagents_handover", {})) as { subagents: Dict[] }).subagents;
    const subGrants = new Map(
      this.p.grants
        .handOverSubagents(
          c.who.name,
          subs.map((s) => ({ id: textOf(s.id), by: textOf(s.by) })),
          (id) => this.p.touched(id),
        )
        .map((m) => [m.id, m.token]),
    );
    return {
      watches: got.watches
        .filter((w) => grantOf.has(Number(w.id)))
        .map((w) => ({ ...w, grant: grantOf.get(Number(w.id)) })),
      next: got.next,
      subagents: subs
        .filter((s) => subGrants.has(textOf(s.id)))
        .map((s) => ({ ...s, grant: subGrants.get(textOf(s.id)) })),
    };
  }

  private async handed(c: CallContext, a: Dict): Promise<unknown> {
    const ids = (Array.isArray(a.ids) ? a.ids : []).map(Number).filter(Number.isInteger);
    const subs = (Array.isArray(a.subagents) ? a.subagents : []).map((x) => textOf(x)).filter(Boolean);
    this.p.grants.handedOver(c.who.name, ids);
    this.p.grants.handedOverSubagents(c.who.name, subs);
    const got = (await this.p.askService("watches_handed", { ids })) as Dict;
    return { ...got, subagents: subs };
  }

  /** A watch's grant, for the app `app`: its TELL_END, about its target, for its watcher. */
  private watchGrant(app: string, w: Dict, claim: boolean): Grant {
    const g = claim
      ? this.p.grants.claim(app, textOf(w.grant), TELL_END, textOf(w.target))
      : this.p.grants.check(app, textOf(w.grant), TELL_END, textOf(w.target));
    if (g.asker !== textOf(w.watcher)) {
      if (claim) this.p.grants.release(g);
      throw new AppError("grant refused: it is another agent's", 403, "refused");
    }
    return g;
  }

  private async look(c: CallContext, a: Dict): Promise<Dict> {
    const watches = (Array.isArray(a.watches) ? a.watches : []).filter(isDict);
    const valid: Dict[] = [];
    const refused: Dict[] = [];
    for (const w of watches) {
      if (w.ended === true) {
        // The app ended this watch itself (told with its grant left open, or not told at all): the grant closed,
        // so it is no longer shown as waiting. Another app's, or one already used or revoked: left as it is.
        const kept = this.p.grants.find(textOf(w.grant));
        if (kept !== null && kept.app === c.who.name && kept.act === TELL_END)
          this.p.grants.revoke(c.who.name, textOf(w.grant), "ended by its app");
        refused.push({ id: w.id, why: "ended by its app" });
        continue;
      }
      let grant: Grant;
      try {
        grant = this.watchGrant(c.who.name, w, false);
      } catch (err) {
        if (!(err instanceof AppError && err.kind === "refused")) throw err;
        refused.push({ id: w.id, why: err.message });
        continue;
      }
      if (grant.source === "call") this.p.grants.sawWatch(grant);
      valid.push(bare(w));
    }
    const looked = valid.length
      ? ((await this.p.askService("watch_look", { watches: valid })) as { looked: Dict[] }).looked
      : [];
    return { looked, refused };
  }

  private async tell(c: CallContext, a: Dict): Promise<Dict> {
    const w = isDict(a.watch) ? a.watch : {};
    const retry = (err: unknown): Dict => ({ told: false, due: false, look: null, retry: (err as Error).message });
    let g: Grant;
    try {
      g = this.watchGrant(c.who.name, w, true);
    } catch (err) {
      // Refused for good (revoked, used, another's): said. Not claimed -- the database not answering, or an earlier
      // claim of it still standing: nothing was told, asked again at a later look.
      if (err instanceof AppError && err.kind === "refused" && !err.message.includes(UNDER_WAY)) throw err;
      return retry(err);
    }
    let look: Dict | undefined;
    try {
      [look] = ((await this.p.askService("watch_look", { watches: [bare(w)] })) as { looked: Dict[] }).looked;
    } catch (err) {
      this.giveBack(g); // (only looked at: nothing told)
      return retry(err);
    }
    if (look === undefined || (!look.tell && !look.moved)) {
      this.giveBack(g);
      return { told: false, due: false, look: look ?? null };
    }
    let told: Dict;
    try {
      told = (await this.p.askService("watch_tell", {
        watch: bare(w),
        tell: look.tell ?? null,
        moved: look.moved ?? null,
        told_in: look.told_in ?? null,
      })) as Dict;
    } catch (err) {
      // Whether its watcher was told is not known: never told twice, so not tried again -- its grant closed, so the
      // watch is not shown waiting for good (not closed now: the app says it ended, `look`'s `ended`).
      this.settle(g);
      throw err;
    }
    if (typeof told.busy === "string") {
      this.giveBack(g);
      return { ...told, due: true, look };
    }
    // (told -- or not tellable at all, as today: not tried again)
    return this.settle(g) ? { ...told, due: true, look } : { ...told, due: true, look, unsettled: true };
  }

  /** A claimed grant given back; where that cannot be written now, its claim goes stale by itself. */
  private giveBack(g: Grant): void {
    try {
      this.p.grants.release(g);
    } catch {
      // (the database not answering: claimable again once the claim is stale)
    }
  }

  /** A claimed grant used -> whether that was written (not: the app says so at a later look, `ended`). */
  private settle(g: Grant): boolean {
    try {
      this.p.grants.done(g);
      return true;
    } catch {
      return false;
    }
  }

  /** A subagent's grant, for the app `app`: its CLOSE_ANSWERED, about it, for its starter. */
  private subGrant(app: string, s: Dict, claim: boolean): Grant {
    const g = claim
      ? this.p.grants.claim(app, textOf(s.grant), CLOSE_ANSWERED, textOf(s.id))
      : this.p.grants.check(app, textOf(s.grant), CLOSE_ANSWERED, textOf(s.id));
    if (g.asker !== textOf(s.by)) {
      if (claim) this.p.grants.release(g);
      throw new AppError("grant refused: it is another agent's", 403, "refused");
    }
    if (this.p.touched(textOf(s.id))) {
      if (claim) this.p.grants.release(g);
      this.p.grants.revoke(app, textOf(s.grant), "touched by the user");
      throw new AppError("grant refused: revoked (touched by the user)", 403, "refused");
    }
    return g;
  }

  private async subagentsLook(c: CallContext, a: Dict): Promise<Dict> {
    const subs = (Array.isArray(a.subagents) ? a.subagents : []).filter(isDict);
    const asked: Record<string, string> = {};
    const refused: Dict[] = [];
    for (const s of subs) {
      try {
        this.subGrant(c.who.name, s, false);
        asked[textOf(s.id)] = textOf(s.by);
      } catch (err) {
        refused.push({ id: s.id, why: (err as Error).message });
      }
    }
    const looked = Object.keys(asked).length
      ? ((await this.p.askService("subagents_look", { subagents: asked })) as { looked: Dict[] }).looked
      : [];
    return { looked, refused };
  }

  private async subagentClose(c: CallContext, a: Dict): Promise<Dict> {
    const s = { id: a.id, by: a.by, grant: a.grant };
    const g = this.subGrant(c.who.name, s, true);
    try {
      const got = (await this.p.askService("subagents_look", { subagents: { [g.target]: g.asker } })) as {
        looked: Dict[];
      };
      if (!got.looked.some((l) => l.id === g.target && l.answered === true)) {
        this.p.grants.release(g);
        return { closed: false };
      }
      await this.p.askService("stop", { agent: g.target });
    } catch (err) {
      this.p.grants.release(g);
      throw err;
    }
    this.p.grants.done(g);
    return { closed: true };
  }
}
