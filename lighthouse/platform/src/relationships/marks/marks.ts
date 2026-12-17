// READER (DESIGN.md, step 15, section 2): what the reader chose -- actors saved for later (saved.ts), looked at
// (seen.ts), groups hidden or kept in view (hiding.ts), each actor's avatar (avatars.ts), the actors and folders the
// reader touched (touched.ts, step 26) -- the only part that writes lighthouse.db's `saved`, `seen`, `hiding`, `avatars`
// and `touched`; and saved actors' processes put away when left unused (rest.ts). Its answers (the Python server's
// apps/organize.py's save and hide, apps/home.py's `looked`, api/home.py's /api/saved and /api/seen,
// application_side.py's saved, save, unsave):
//
//     agents.save {group, channel, saved}     POST /api/saved {gatherer, channel, saved}: saved for later, or no
//                                             longer -> every one saved; every open page's list rung; the actor
//                                             touched (the reader's own: an agent's `lighthouse actors save` is not)
//     home.seen {seen}                        POST /api/seen {seen: [[gatherer, channel, last], ...]}: those actors
//                                             looked at -> every one seen. Not rung: the page that looked has it, the
//                                             others with their next home
//     groups.hide {group, choice}             "hidden" / "shown" / "" kept for the group -> every choice; rung
//     application.saved, save, unsave         the agent layer's asking (`lighthouse actors save`): a group's saved
//                                             marks; one saved, one no longer
//     application.touched {group}             (step 26) the group's actors the reader touched (touched.ts): the agent
//                                             service never closes a subagent among them once it has answered
//
// A caller's mistake (MarkError: a ValueError's) is a route's 400 {error}, a call's "invalid".
import type { Calls, CallContext } from "../../interfaces/dispatch.ts";
import { AppError } from "../../interfaces/dispatch.ts";
import type { Routes, Req } from "../../interfaces/http.ts";
import type { Callbacks } from "../../interfaces/services.ts";
import type { Marks as Offered, SavedMarks } from "../../interfaces/relationships.ts";
import type { Changes } from "../../shared/changes.ts";
import { answer, HttpError, jsonBody } from "../../shared/http_answers.ts";
import { textOf } from "../../shared/text.ts";
import { truthy } from "../../shared/arguments.ts";
import type { Store } from "../../shared/store.ts";
import { MarkError } from "../errors.ts";
import { Hiding } from "./hidden_groups.ts";
import { Saved } from "./saved.ts";
import { Seen } from "./seen.ts";
import { Touched } from "./touched.ts";

export const PART = "relationships";

export class Marks implements Offered {
  readonly savedMarks: Saved;
  readonly seenMarks: Seen;
  readonly hidden: Hiding;
  readonly touchedMarks: Touched;
  private changes: Changes;

  constructor(o: { store: Store; changes: Changes }) {
    this.changes = o.changes;
    this.savedMarks = new Saved(o.store);
    this.seenMarks = new Seen(o.store);
    this.hidden = new Hiding(o.store);
    this.touchedMarks = new Touched(o.store);
  }

  /** (step 26) The items of `group` the reader touched now (touched.ts): actors by their channels, folders as
   * "folder:<n>". */
  touch(group: string | null | undefined, items: Iterable<string>): void {
    this.touchedMarks.touch(group, items);
  }

  /** (the reader's own, after a call the agent layer already took: a message, an answer, a rename) The same, kept
   * off the platform's thread: never waits on the database (touched.ts's `touchLater`). */
  touchLater(group: string | null | undefined, items: Iterable<string>): number {
    return this.touchedMarks.touchLater(group, items);
  }

  /** `touchLater`, refused aloud: an Error where too many of the reader's touches wait to be kept (relationships.ts's
   * `touched`, after a call the agent layer already took). */
  touchOrRefuse(group: string | null | undefined, items: Iterable<string>): void {
    if (this.touchLater(group, items))
      throw new Error("too many of the reader's touches wait to be kept: this one was not accepted");
  }

  /** Every item the reader touched, whatever its group. */
  touched(): Set<string> {
    return this.touchedMarks.items();
  }

  // -- what it offers the other parts

  saved(): SavedMarks {
    return this.savedMarks.stored();
  }

  choose(group: string, channel: string, save: boolean): SavedMarks {
    return this.savedMarks.choose(group, channel, save);
  }

  seen(): Record<string, Record<string, number>> | null {
    return this.seenMarks.stored();
  }

  hiding(): Record<string, string> {
    return this.hidden.stored();
  }

  // -- its answers

  private ring(): void {
    this.changes.ring(null, "list"); // every open page's list
  }

  /** {gatherer, channel, saved}: the actor saved for later, or no longer -> every one saved (organize.py's `save`). */
  save(body: Record<string, unknown>): SavedMarks {
    const kept = this.savedMarks.choose(textOf(body.gatherer), textOf(body.channel), truthy(body.saved));
    this.touch(textOf(body.gatherer), [textOf(body.channel)]); // (the reader's own: the page's call, its route)
    this.ring();
    return kept;
  }

  /** {gatherer, choice}: keep "hidden" / "shown" / "" for it -> every choice (organize.py's `hide`). */
  hide(body: Record<string, unknown>): Record<string, string> {
    const kept = this.hidden.choose(textOf(body.gatherer), textOf(body.choice));
    this.ring();
    return kept;
  }

  /** The calls it answers, registered with the gate; its routes, with connections/http/; its calls back, with
   * connections/services/. */
  register(gate: Calls, routes: Routes, callbacks: Callbacks): void {
    gate.answer(PART, {
      "agents.save": call((a) => this.save(renamed(a, { group: "gatherer" }))),
      "home.seen": call((a) => this.seenMarks.look(a.seen)),
    });
    routes.add(
      "POST",
      "/api/saved",
      route((body) => this.save(body)),
      PART,
    );
    routes.add(
      "POST",
      "/api/seen",
      route((body) => this.seenMarks.look(body.seen)),
      PART,
    );
    callbacks.answer("application", {
      saved: (a) => this.saved()[String(a.group)] ?? {},
      save: (a) => {
        this.savedMarks.choose(String(a.group), String(a.agent), true);
        return null;
      },
      unsave: (a) => {
        this.savedMarks.choose(String(a.group), String(a.agent), false);
        return null;
      },
      touched: (a) => this.touchedMarks.actors(String(a.group ?? "")),
    });
  }
}

/** A call's arguments as its route's body: each given, under the route's name where it has another (organize.py's
 * `_set`). */
export function renamed(a: Record<string, unknown>, names: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(a)) if (v !== null && v !== undefined) out[names[k] ?? k] = v;
  return out;
}

/** A call of the system tier: its argument's mistakes (a ValueError's, as a route answers 400) invalid. */
function call(fn: (a: Record<string, unknown>) => unknown) {
  return (_c: CallContext, a: Record<string, unknown>) => {
    try {
      return fn(a);
    } catch (err) {
      if (err instanceof MarkError) throw new AppError(err.message, 400);
      throw err;
    }
  };
}

/** A route of the platform's own origin: its body a JSON object, its answer JSON; a caller's mistake 400 {error}. */
function route(fn: (body: Record<string, unknown>) => unknown) {
  return (req: Req) => {
    const body = jsonBody(req.body);
    try {
      return answer(fn(body));
    } catch (err) {
      if (err instanceof MarkError) throw new HttpError(400, err.message);
      throw err;
    }
  };
}
