// THE RAIL (nav#rail): the list folded, small, from its view-model (rail-model.ts) -- one tree from the list's top: its
// folders folded to their names and counts or open in place (a square bracket down their left; hovered, a folder's card
// has its buttons), its saved and closed lines, its tiles; drilled into a folder, Up and Root and the path over its
// name; at its foot, "Show…": what it shows. Each node drawn where the model puts it, by
// its key, so a tile stays the same element from one draw to the next -- hovered, in focus or dragged, it stays so.
import { Fragment, useState, type MouseEvent } from "react";
import { plural } from "@lighthouse/ui/format";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import { key } from "@lighthouse/ui/home/keys";
import { Html } from "../page/PageNode";
import { drops } from "./Boxes";
import type { ListHost, PageParts } from "./host";
import { FoldMark, StateChips } from "./Parts";
import type { RailAt, RailModel, RFold, RFolder, RHere, RNode } from "./rail-model";
import { ActorTile, TaskTile } from "./RailTiles";
import { AppDock, type DockHost } from "./PinnedApps";
import type { Tally } from "./tree";
import type { ListCtx } from "./types";

/** What the rail calls of the page around it (features/list/modes.ts's RAIL_HOST): the list's own presses and drags,
 * and the rail's -- drilled in or out, a busy folder folded, what its foot shows. */
export interface RailHost
  extends
    DockHost,
    PageParts,
    Pick<
      ListHost,
      | "pick"
      | "pickBeside"
      | "togglePick"
      | "cardHide"
      | "openTask"
      | "selectApp"
      | "setSaved"
      | "closeActor"
      | "saveTask"
      | "closeTask"
      | "closeApp"
      | "minimize"
      | "toggleFolder"
      | "toggleFold"
      | "foldMore"
      | "dragActor"
      | "dragItems"
      | "dragEnd"
      | "dropEnter"
      | "dropOver"
      | "dropLeave"
      | "drop"
    > {
  ctx: ListCtx;
  /** the rail drilled in there (null: the list's top); or there, unless it is there already */
  railGo(at: RailAt | null): void;
  railDrill(at: RailAt): void;
  /** a folder folded or opened in the rail: a busy one in the rail alone */
  railFold(id: number, busy: boolean): void;
  /** held over, it opens */
  railSpring(id: number, busy: boolean): void;
  setRailShow(what: "folders" | "saved" | "closed", on: boolean): void;
}

export function Rail({ m, host }: { m: RailModel; host: RailHost }) {
  const drilled = m.nodes.length === 1 && m.nodes[0].kind === "here";
  return (
    <>
      <div className="r-actors">
        <AppDock host={host} rail />
        {drilled ? (
          <Nodes nodes={m.nodes} host={host} />
        ) : (
          // the list's top: one box, its tree set in the rail's gutter as a drilled-in folder's is
          <section className="r-gatherer open r-top" aria-label="Agents">
            <Nodes nodes={m.tasks} host={host} />
            <Nodes nodes={m.nodes} host={host} />
          </section>
        )}
      </div>
      {m.foot ? <Foot show={m.show} host={host} /> : null}
    </>
  );
}

const Nodes = ({ nodes, host }: { nodes: RNode[]; host: RailHost }) =>
  nodes.map((n) => <NodeView key={n.key} n={n} host={host} />);

function NodeView({ n, host }: { n: RNode; host: RailHost }) {
  switch (n.kind) {
    case "actor":
      return <ActorTile n={n} host={host} />;
    case "task":
      return <TaskTile n={n} host={host} />;
    case "folder":
      return <FolderView n={n} host={host} />;
    case "fold":
      return <FoldView n={n} host={host} />;
    case "more":
      return (
        <button
          className="r-more"
          type="button"
          title={`Show more: ${n.more} older closed agents not listed`}
          onClick={() => host.foldMore(n.foldKey)}
        >
          {`+${n.more}`}
        </button>
      );
    case "none":
      return <div className="r-none">{n.text}</div>;
    case "here":
      return <HereView n={n} host={host} />;
  }
}

const nameClick = (host: RailHost, fold: () => void, at: RailAt) => (ev: MouseEvent) => {
  host.cardHide();
  fold();
  if (ev.detail === 2) host.railDrill(at);
};
/** A name in a narrow column, broken after its _, - or . where it must break: "making_" over "ag", not "making_a"
 * over "g". */
const breakable = (text: string) =>
  String(text)
    .split(/(?<=[_\-.])/)
    .map((part, i) => (
      <Fragment key={i}>
        {i ? <wbr /> : null}
        {part}
      </Fragment>
    ));
const NameText = ({ name }: { name: string }) => (
  <span className="tx">
    <span className="caret" aria-hidden="true">
      ▶
    </span>
    <span className="nm">{name}</span>
  </span>
);
const folderSays = (f: TreeFolder, t: Tally) =>
  `${f.name}: ${plural(t.open, "agent")} open${t.saved ? `, ${t.saved} saved` : ""}${t.closed ? `, ${t.closed} closed` : ""}`;
function CountsView({ t }: { t: Tally }) {
  return (
    <div className="r-counts">
      <StateChips t={t} of={t.open} idle={false} />
    </div>
  );
}

/** A folder: open, its name over what is in it, set in; folded, as a folded gatherer is -- its name, how many actors it
 * holds open, and under it how many of those wait on the reader, stopped on an error, run. Dropped on, what is dragged
 * goes in it; held over folded, it opens. A closed one, greyed, in its closed line. */
function FolderView({ n, host }: { n: RFolder; host: RailHost }) {
  const { f, tally: t } = n;
  const fold = () => host.railFold(f.id, n.busy);
  const at = { f: f.id };
  if (n.open)
    return (
      <div
        className={"r-fopen" + (n.closed ? " closed" : "")}
        role="group"
        aria-label={n.closed ? `${f.name} (closed)` : f.name}
      >
        <button
          className="r-fhead"
          type="button"
          aria-expanded="true"
          data-card={n.card}
          title={`${f.name}${n.closed ? " (closed)" : ""} · double-click to show only this folder`}
          onClick={nameClick(host, fold, at)}
          {...drops(host, f.id, () => {})}
        >
          <NameText name={f.name} />
        </button>
        <div className="r-kids">
          <Nodes nodes={n.kids} host={host} />
        </div>
      </div>
    );
  const counts = !n.closed && (t.asking || t.error || t.notified || t.running);
  return (
    <div className={"r-ffold" + (n.closed ? " closed" : "")}>
      <button
        className="r-fname"
        type="button"
        aria-expanded="false"
        data-card={n.card}
        aria-label={`${f.name}, a folder: ${plural(t.open, "agent")} open`}
        title={host.hovers() ? undefined : folderSays(f, t)}
        onClick={nameClick(host, fold, at)}
        {...drops(host, f.id, () => host.railSpring(f.id, n.busy))}
      >
        <NameText name={f.name} />
      </button>
      {counts ? <CountsView t={t} /> : null}
    </div>
  );
}

/** A box's saved or closed line: "▸ N closed", opening what it holds in place. */
function FoldView({ n, host }: { n: RFold; host: RailHost }) {
  return (
    <button
      className="r-fold"
      type="button"
      aria-expanded={n.shown ? "true" : "false"}
      title={n.title}
      onClick={() => host.toggleFold(n.name, n.foldKey)}
    >
      <FoldMark open={n.shown} />
      {` ${n.says}`}
    </button>
  );
}

/** The rail drilled into a folder: Up and Root -- what is dragged dropped on either, filed in the folder it is in, or at
 * the list's top -- where it is (the path to it small over its name, its card hovered; the name a button folding or
 * opening what is in it), then what is in it -- folded, its counts, and its actors open in a pane. */
function HereView({ n, host }: { n: RHere; host: RailHost }) {
  const { f } = n;
  const fold = () => host.railFold(f.id, n.busy);
  return (
    <section className="r-gatherer open r-drilled" aria-label={n.name}>
      <div className="r-nav">
        <button
          className="r-navb up"
          type="button"
          title={n.up}
          onClick={() => host.railGo(n.upAt)}
          {...drops(host, n.upAt ? n.upAt.f : null, () => {})}
        >
          <Html node={host.icon("up", 13)} />
          <span>Up</span>
        </button>
        <button
          className="r-navb root"
          type="button"
          title="Root: the list's top"
          onClick={() => host.railGo(null)}
          {...drops(host, null, () => {})}
        >
          <Html node={host.icon("home", 13)} />
          <span>Root</span>
        </button>
      </div>
      <div className="r-here folder">
        {n.steps.length ? (
          <div className="r-path" role="group" aria-label="Path">
            {n.steps.map((s) => (
              <button
                key={s.at.f}
                className="r-step"
                type="button"
                title={`Show only ${s.name}`}
                onClick={() => host.railGo(s.at)}
                {...drops(host, s.at.f, () => {})}
              >
                <span className="nm">{s.name}</span>
                <span className="sep" aria-hidden="true">
                  ›
                </span>
              </button>
            ))}
          </div>
        ) : null}
        <button
          className="r-hname"
          type="button"
          aria-expanded={n.open ? "true" : "false"}
          data-card={key("", `folder:${f.id}`)}
          title={`${n.open ? "Fold" : "Open"} ${n.name}`}
          onClick={() => {
            host.cardHide();
            fold();
          }}
          {...drops(host, f.id, () => host.railSpring(f.id, n.busy))}
        >
          <span className="caret" aria-hidden="true">
            ▶
          </span>
          <span className="nm">{breakable(n.name)}</span>
        </button>
      </div>
      {n.counts ? <CountsView t={n.counts} /> : null}
      <Nodes nodes={n.kids} host={host} />
    </section>
  );
}

/** The rail's foot: "Show…", folded; hovered, in focus from the keys, or pressed (where there is no hovering), a box
 * each for folders, saved and closed opens over the word, which stays where it is -- opened or not as the reader left
 * it, the rail drawn again above it. */
let footOpen = false;
function Foot({ show, host }: { show: RailModel["show"]; host: RailHost }) {
  const [open, setOpen] = useState(footOpen);
  const box = (what: "folders" | "saved" | "closed", says: string) => (
    <label className="r-check" title={says}>
      <input
        type="checkbox"
        data-show={what}
        aria-label={`Show ${what}`}
        checked={show[what]}
        onChange={(ev) => host.setRailShow(what, ev.currentTarget.checked)}
      />
      <span>{what}</span>
    </label>
  );
  return (
    <div className={"r-show" + (open ? " open" : "")} role="group" aria-label="What the rail shows">
      <div className="r-checks">
        {box("folders", "Show every folder, not only those with open agents")}
        {box("saved", "Show saved agents that are closed")}
        {box("closed", "Show closed agents")}
      </div>
      <button
        className="r-show-hd"
        type="button"
        aria-expanded={open ? "true" : "false"}
        title="Choose what the rail shows"
        onClick={() => setOpen((footOpen = !open))}
      >
        Show…
      </button>
    </div>
  );
}
