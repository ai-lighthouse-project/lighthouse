// What an agent made for the user to look at, as Chat's view keeps it -- the agent layer's `artifacts` on a part
// (lighthouse/agents/knowledge/history/artifacts.py: a page it published, a visualization drawn live in its reply), each
// whatever found it:
//
//   keep(head, found, o, at, row)  a part's artifacts into its turn's head: `artifacts`, once each by its key (its latest
//                                  version, the first action kept: made stays made, deleted wins); and, of a kind its
//                                  reply does not show already (SHOWN_IN_REPLY: an html page, drawn live where said),
//                                  a reply of its own ({kind: "artifact", artifact}) where it was first said
//   sessionArtifacts(turns)        the session's, folded the same across its turns, the latest changed first, each with
//                                  its turn (`n`): what Chat lists below the conversation and in Details
//
// A kind is only a name here: what showing one takes is the Chat panel's (chat/artifacts/registry.ts), by its kind.
import type { Artifact as Found } from "./agent_api.gen.ts";
import type { Obj } from "./types.ts";

/** An artifact as a turn keeps it: when it was last said (`at`), the event that said it (`row`), its turn (`n`). */
export type Artifact = Found & { at: number | null; row: number | null; n?: number | null };

/** The reply kind of an artifact's card among a turn's replies. */
export const ARTIFACT = "artifact";
/** The kinds a reply shows where it says them (an html page, drawn live there): no card of their own in the turn. */
export const SHOWN_IN_REPLY: ReadonlySet<string> = new Set(["html"]);

/** `a` said again after `was` (none: said first): its latest title, version and link, the first action kept -- a
 * change of one made in the same turn stays made; deleted, whatever came before. */
export function folded(was: Artifact | undefined, a: Found, at: number | null, row: number | null): Artifact {
  if (!was) return { ...a, at, row };
  const url = (a.show as { url?: unknown }).url;
  return {
    ...was,
    ...a,
    title: a.title || was.title,
    version: a.version ?? was.version,
    action: a.action === "deleted" ? "deleted" : was.action === "deleted" ? a.action : was.action,
    show: url === null && was.show ? was.show : a.show,
    at,
    row,
  };
}

/** A part's artifacts (`found`, said at `at` in event `row`) into its turn's `head` (module doc); `o`, where among the
 * turn's calls a card of one goes (heads.ts's `_o`). */
export function keep(head: Obj, found: Found[], o: number, at: number | null, row: number | null): void {
  const kept = (head.artifacts ||= []) as Artifact[];
  const replies = head.replies as Obj[];
  for (const a of found) {
    const k = kept.findIndex((x) => x.key === a.key);
    const now = folded(k >= 0 ? kept[k] : undefined, a, at, row);
    if (k >= 0) kept[k] = now;
    else kept.push(now);
    if (SHOWN_IN_REPLY.has(a.kind)) continue;
    const card = replies.find((r) => r.kind === ARTIFACT && (r.artifact as Artifact).key === a.key);
    if (card) card.artifact = now;
    else replies.push({ kind: ARTIFACT, artifact: now, _o: o });
  }
}

/** The session's artifacts, from its turns' (`artifacts` on each head), folded by key across them, the latest said
 * first, each with the turn it was last said in. */
export function sessionArtifacts(turns: Obj[]): Artifact[] {
  const byKey = new Map<string, Artifact>();
  for (const t of turns)
    for (const a of (t.artifacts as Artifact[] | undefined) || []) {
      const was = byKey.get(a.key);
      byKey.delete(a.key); // (put back last: the latest said last)
      byKey.set(a.key, { ...folded(was, a, a.at, a.row), n: (t.n as number | undefined) ?? null });
    }
  return [...byKey.values()].reverse();
}
