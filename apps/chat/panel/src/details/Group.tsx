// (Step 35) THE AGENT'S GROUP, in Details' agent section (Own.tsx): who it shares context with -- its group's title and
// how many actors are in it, or "On its own" -- and Change…: every other group and on its own, each saying what changes
// for it and when (it shares context with that group's actors from its next call, its context rebuilt then, and stays
// where it is filed in the list); one picked asks once ("Put <it> in <group>?"), then is done (the host's regroup:
// tree.regroup, Chat's capability `regroup`, tree.* else not Chat's). Refused, said in the box, which stays. The list's
// rows say an agent's group where it differs from its folder's; changing it is here, a folder's in Manage groups.
import { useState } from "react";
import { StrokeIcon } from "@galaxia/ui/Icon";
import { parse } from "../core/model/keys";
import { ICONS } from "../core/page/icons";
import type { DetailsFeed, DetailsHost } from "./types";

/** An agent on its own's group's name ("self:<channel>"), and what the host's regroup takes for "on its own". */
export const ALONE = "self:";
type G = NonNullable<DetailsFeed["home"]>["gatherers"][number];
type A = G["agents"][number];
const titleOf = (g: G): string => (g as { title?: string }).title || g.name;
/** A group of one, an actor on its own's (the home's `alone`; the pane's actors, ui.all_actors, say it by its name). */
const isAlone = (g: G): boolean => !!g.alone || g.name.startsWith(ALONE);
/** Closed: the home's status, or the list's as the pane's actors say it ([cls, label]: ui.all_actors'). */
const closed = (a: A): boolean => {
  const s = a.status as unknown;
  return s === "closed" || (Array.isArray(s) && s[0] === "closed");
};
/** Its actors who share context in it: not closed, not a coordinator agent. */
const sharing = (g: G, but = ""): A[] =>
  g.agents.filter((a) => a.channel !== but && !closed(a) && a.role !== "coordinator");
const counted = (g: G): number => sharing(g).length;
const actors = (n: number) => `${n} agent${n === 1 ? "" : "s"}`;

/** What a pick does, said: the group it goes into (null: on its own) and the one it leaves. */
export function changeSaid(to: G | null, from: G | null): string {
  const into = to
    ? `It shares context with ${titleOf(to)}'s ${actors(counted(to))}` + (from ? `, no longer ${titleOf(from)}'s,` : "")
    : "It shares context with no one";
  return `${into} from its next call: its context is rebuilt then. It stays where it is filed in the list.`;
}

interface Pick {
  to: string;
  title: string;
  /** its line in the list of choices: who it would share context with */
  short: string;
  said: string;
}

/** The row, and under it while Change… is pressed: the choices, then the question for the one picked. */
export function GroupRow({ feed, host, name }: { feed: DetailsFeed; host: DetailsHost; name: string }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<Pick | null>(null);
  const [told, setTold] = useState({ busy: false, error: "" });
  const { group: gname, id: me } = parse(feed.key);
  const groups = feed.home?.gatherers || [];
  const now = groups.find((g) => g.name === gname) || null;
  if (!now) return null; // (its group not in the home the page has: nothing said of it)
  const alone = isAlone(now);
  const close = () => {
    setOpen(false);
    setPicked(null);
    setTold({ busy: false, error: "" });
  };
  const others = groups
    .filter((g) => !isAlone(g) && g.name !== gname)
    .sort((a, b) => titleOf(a).localeCompare(titleOf(b)));
  const from = alone ? null : now;
  const choices: Pick[] = [
    ...others.map((g) => ({ to: g.name, title: titleOf(g), short: actors(counted(g)), said: changeSaid(g, from) })),
    ...(alone ? [] : [{ to: ALONE, title: "On its own", short: "no one", said: changeSaid(null, from) }]),
  ];
  const go = (p: Pick) => {
    if (told.busy || !host.regroup) return;
    setTold({ busy: true, error: "" });
    host.regroup(p.to).then(close, (e: unknown) => setTold({ busy: false, error: String((e as Error)?.message || e) }));
  };
  const shares = from ? sharing(from, me).length : 0;
  return (
    <>
      <div
        className="own-row group"
        data-group={gname}
        title={
          alone
            ? "On its own: it shares context with no one"
            : `In the group ${titleOf(now)}: it shares context with its agents, wherever each is filed in the list`
        }
      >
        <StrokeIcon d={alone ? ICONS.alone : ICONS.group} size={14} />
        <span className="lbl">Group</span>
        <span className="nm">{alone ? "On its own" : titleOf(now)}</span>
        {alone ? null : <span className="via">{shares ? `with ${actors(shares)}` : "no one else yet"}</span>}
        {host.regroup && choices.length ? (
          <button
            type="button"
            className="change"
            aria-expanded={open}
            onClick={() => (open ? close() : setOpen(true))}
          >
            Change…
          </button>
        ) : null}
      </div>
      {open ? (
        <div
          className="executor-box group-box"
          role="group"
          aria-label="Its group"
          onKeyDown={(ev) => {
            if (ev.key !== "Escape") return;
            ev.preventDefault(); // (the box closed, not Details)
            close();
          }}
        >
          {picked ? (
            <>
              <div className="head">
                <b>{picked.to === ALONE ? `Put ${name} on its own?` : `Put ${name} in ${picked.title}?`}</b>
              </div>
              <div className="said">{picked.said}</div>
              {told.error ? (
                <div className="trouble" role="alert">
                  {`Not changed: ${told.error}`}
                </div>
              ) : null}
              <div className="row">
                <button type="button" disabled={told.busy} onClick={() => setPicked(null)}>
                  Cancel
                </button>
                <button type="button" className="primary" disabled={told.busy} onClick={() => go(picked)}>
                  {told.busy ? "Changing…" : picked.to === ALONE ? "Put it on its own" : `Put it in ${picked.title}`}
                </button>
              </div>
            </>
          ) : (
            <div className="folders">
              <div className="lbl">Put it in another group: who it shares context with</div>
              {choices.map((c) => (
                <button key={c.to} type="button" data-to={c.to} title={c.said} onClick={() => setPicked(c)}>
                  <span>{c.title}</span>
                  <span className="at">{c.short}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      ) : null}
    </>
  );
}
