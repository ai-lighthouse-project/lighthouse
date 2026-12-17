// An artifact's card (registry.ts: how its kind is shown) -- its icon, its kind and what was done to it, its title -- as
// a turn shows it among its replies (a page it published, where its call came back) and a list one line each
// (ArtifactList.tsx). A card with somewhere to go is a link (a page, a doc: Chat's link handler opens it in a Browser
// in the actor's task), one its display opens itself a button (an html page: to where its reply draws it), one with
// neither (deleted, its link gone) neither.
import { StrokeIcon } from "@lighthouse/ui/Icon";
import type { Artifact } from "../types";
import { ACTIONS, displayOf, hrefOf, titleOf } from "./registry";

/** What a card says of it: its kind's word, and what was done to it ("Page", "Page · Updated"). */
export function kindLine(a: Artifact): string {
  const did = ACTIONS[a.action] ?? "";
  return did ? `${displayOf(a.kind).word} · ${did}` : displayOf(a.kind).word;
}

function Body({ a, line }: { a: Artifact; line: boolean }) {
  const d = displayOf(a.kind);
  return (
    <>
      <span className="art-icon">
        <StrokeIcon d={d.icon} size={line ? 14 : 16} />
      </span>
      <span className="art-body">
        <span className="art-kind">{kindLine(a)}</span>
        <span className="art-title">{titleOf(a)}</span>
      </span>
    </>
  );
}

/** One artifact: a link, a button, or (nothing to open) neither. `line`: one line of a list. `actor`: the actor whose
 * artifact it is, whose conversation a button's click goes to it in. */
export function ArtifactCard({
  a,
  line = false,
  id,
  actor = null,
}: {
  a: Artifact;
  line?: boolean;
  id?: string;
  actor?: string | null;
}) {
  const d = displayOf(a.kind),
    href = hrefOf(a),
    cls = `art-card art-${a.kind}${line ? " line" : ""}${a.action === "deleted" ? " gone" : ""}`;
  const said = `${kindLine(a)}: ${titleOf(a)}`;
  if (href && a.action !== "deleted")
    return (
      <a className={cls} id={id} href={href} title={`Open ${titleOf(a)} (${href})`} aria-label={said}>
        <Body a={a} line={line} />
      </a>
    );
  if (d.open && a.action !== "deleted")
    return (
      <button type="button" className={cls} id={id} title={`Show ${titleOf(a)}`} onClick={() => d.open!(a, actor)}>
        <Body a={a} line={line} />
      </button>
    );
  return (
    <span className={cls} id={id} title={said}>
      <Body a={a} line={line} />
    </span>
  );
}
