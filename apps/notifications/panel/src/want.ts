// What wants the reader in a home, worked out apart from whoever draws it (notify.ts says it): an actor waiting for them
// or stopped on an error, an app's notification not yet seen -- each by a token naming it, the same home after home --
// what of it is new, and where it is said.
import type { Actor, Group, Home, Notice } from "./types";

/** What wants the reader: an actor (`a`, waiting: `why` "asking", or "error"), or an app instance's notification
 * (`id`, `n`; `app`, its app's name). */
export interface Want {
  g: Group;
  a?: Actor;
  why?: "asking" | "error";
  id?: string;
  n?: Notice;
  app?: string | null;
}

/** Why an actor wants the reader, as the list says its status: waiting for them ("asking") or stopped on an error
 * ("error") -- but while the platform's session of it is starting, running a message or has failed (its status says
 * that first: the page's core/model/session.ts's sessionStatus); null, nothing. */
export function wantOf(a: Actor): "asking" | "error" | null {
  const s = a.session;
  if (s && (s.status === "starting" || s.status === "running" || s.status === "failed" || (s.queued || []).length))
    return null;
  return a.status === "asking" ? "asking" : a.status === "error" ? "error" : null;
}

/** When the reader last looked at an item of a group (the home's `seen`: an actor's channel, "app:<id>"). */
export const seenAt = (home: Home, group: string, item: string): number => (home.seen || {})[group]?.[item] || 0;

/** What wants the reader in `home`, by a token naming it. (Step 43, I5a) An actor another Lighthouse instance of this
 * server runs (its record's `instance`) is that instance's to say: the page of the instance that holds it alerts, every
 * other shows its state alone -- a whole home's actors carry none, so it says what it always said. (I5b) So is an app
 * instance's notification, where another Lighthouse instance opened it and runs it (its home entry's `elsewhere`). */
export function wanting(home: Home): Map<string, Want> {
  const out = new Map<string, Want>();
  for (const g of home.gatherers) {
    for (const a of g.agents) {
      if (a.instance) continue;
      const why = wantOf(a);
      if (why === "asking")
        out.set(["ask", g.name, a.channel, (a.asking && (a.asking.call || a.asking.at)) || ""].join("\u0000"), {
          g,
          a,
          why,
        });
      else if (why === "error")
        out.set(
          ["error", g.name, a.channel, (a.stopped && a.stopped.at) || (a.failing && a.failing.at) || ""].join("\u0000"),
          { g, a, why },
        );
    }
    for (const [id, got] of Object.entries(g.apps || {})) {
      if ((home.instances || {})[id]?.elsewhere) continue;
      const since = seenAt(home, g.name, `app:${id}`);
      for (const n of got.notices || [])
        if ((n.at || 0) > since) out.set(["notice", g.name, id, n.id].join("\u0000"), { g, id, n, app: got.app });
    }
  }
  return out;
}

/** What wants the reader now and did not in the last home taken (`was`; null: none taken yet, so nothing is new), but
 * an actor's while the reader keeps actors' pop-ups (`actors`), nor what they have in front of them. */
export const freshOf = (
  now: Map<string, Want>,
  was: ReadonlySet<string> | null,
  actors: boolean,
  inFront: (w: Want) => boolean,
): [string, Want][] =>
  was === null ? [] : [...now].filter(([k, w]) => !was.has(k) && (!w.a || actors) && !inFront(w));

/** Whether it is said `where` -- "ag" (the pop-up) or "system" (the computer's): an actor's, always; an app's
 * notification, where it asked. */
export const saidWhere = (w: Want, where: string): boolean => !!w.a || (w.n?.show || []).includes(where);
