// The list's BOXES (model.ts's nodes): a folder's line and what is in it, a fold's line ("▸ 2 closed") and what it shows,
// the rows -- one tree from the list's top (step 35) -- each drawn where the model puts it, by its key, so a row stays
// the same element from one draw to the next.
import type { DragEvent, KeyboardEvent, MouseEvent } from "react";
import { plural } from "@lighthouse/ui/format";
import { key } from "@lighthouse/ui/home/keys";
import type { TreeFolder } from "@lighthouse/ui/home/list";
import type { ListHost } from "./host";
import { AskClose, FoldMark, FolderBox, StateChips, useFilled } from "./Parts";
import { CLOSED_PAGE, type FoldNode, type FolderNode, type Node } from "./rows";
import { FolderActs } from "./Menus";
import { ActorRowView, TaskRowView } from "./RowViews";

/** A folder's name: as long as the server keeps. */
const FOLDER_CHARS = 60;
const stop = (ev: MouseEvent) => ev.stopPropagation();

/** What a folder's line, the list's head or a rail's name does with what is dragged over it: filed in folder `id`
 * (null: the list's top); held over it a moment, `open` opens it. */
export const drops = (
  host: Pick<ListHost, "snapshot" | "dropEnter" | "dropOver" | "dropLeave" | "drop">,
  id: number | null,
  open: () => void,
) =>
  host.snapshot
    ? {}
    : {
        onDragEnter: (ev: DragEvent) => host.dropEnter(ev, id, open),
        onDragOver: (ev: DragEvent) => host.dropOver(ev, id),
        onDragLeave: (ev: DragEvent) => host.dropLeave(ev),
        onDrop: (ev: DragEvent) => host.drop(ev, id),
      };
/** A folder's line dragged: put in another folder, or at the list's top. */
const dragsFolder = (host: ListHost, f: TreeFolder) =>
  host.snapshot
    ? {}
    : { "data-carry": "", onDragStart: (ev: DragEvent) => host.dragFolder(ev, f), onDragEnd: () => host.dragEnd() }; // (carry.ts)
/** F2 on a folder's button: named in its line. */
const renames = (host: ListHost, id: number) => (ev: KeyboardEvent) => {
  if (ev.key === "F2" && !host.snapshot) {
    ev.preventDefault();
    host.startFolderEdit(id);
  }
};

/** A node of the list, drawn. */
export function NodeView({ host, n }: { host: ListHost; n: Node }) {
  switch (n.kind) {
    case "folder-new":
      return (
        <div className="folder-line editing" data-key={n.key}>
          <FolderBox host={host} max={FOLDER_CHARS} />
        </div>
      );
    case "folder":
      return <FolderRows host={host} n={n} />;
    case "fold":
      return <Fold host={host} n={n} />;
    case "actor":
      return <ActorRowView host={host} r={n} />;
    case "task":
      return <TaskRowView host={host} r={n} />;
  }
}

export const Kids = ({ host, kids }: { host: ListHost; kids: Node[] }) =>
  kids.map((k) => <NodeView key={k.key} host={host} n={k} />);

/** The form for a new actor, under the line of the folder it starts in (or at the list's top): the page's, made again
 * only when what it shows changes, so what is typed in it stays. */
export function NewForm({ host, at }: { host: ListHost; at: string }) {
  const ref = useFilled<HTMLDivElement>(() => [host.newForm()], [at]);
  return <div style={{ display: "contents" }} ref={ref} />;
}

/** A folder's line, and under it, while its × asks first, the question; open, its box, set in -- a closed one's all it
 * holds -- or, folded, its actors open in a pane (its coordinator agent too, if it is open in one). */
function FolderRows({ host, n }: { host: ListHost; n: FolderNode }) {
  return (
    <>
      {n.editing ? (
        <div className="folder-line editing" data-key={n.key}>
          <FolderBox host={host} max={FOLDER_CHARS} />
        </div>
      ) : (
        <FolderLine host={host} n={n} />
      )}
      {n.asking ? <CloseAsk host={host} f={n.f} /> : null}
      {n.adding ? <NewForm host={host} at={host.formAt()} /> : null}
      {n.kids ? (
        <div className="f-kids">
          {n.kids.length ? <Kids host={host} kids={n.kids} /> : <div className="f-empty">{n.empty}</div>}
        </div>
      ) : n.peek.length ? (
        <div className="f-kids peek">
          <Kids host={host} kids={n.peek} />
        </div>
      ) : null}
    </>
  );
}

/** A folder's line: its caret and name, a button opening or folding it; at its right how many of the actors it holds
 * wait on the reader, stopped on an error, run, are idle; hovered or in focus, its buttons over those (the page's). A
 * closed one, greyed, says how many actors it holds. Dragged: put in another folder; actors dropped on it, put in it. */
function FolderLine({ host, n }: { host: ListHost; n: FolderNode }) {
  const { f, closed, held } = n,
    t = n.tally;
  const toggle = () => host.toggleFolder(f.id);
  const says = closed
    ? `${f.name}: closed, ${plural(held, "agent")} in it`
    : `${f.name}: ${plural(t.open, "agent")} open${t.saved ? `, ${t.saved} saved` : ""}${t.closed ? `, ${t.closed} closed` : ""}`;
  return (
    <div
      className={"folder-line" + (closed ? " closed" : "")}
      data-key={n.key}
      data-card={key("", `folder:${f.id}`)}
      {...dragsFolder(host, f)}
      {...drops(host, f.id, () => host.openFolder(f.id))}
    >
      <button
        className="fbtn"
        type="button"
        aria-expanded={n.open ? "true" : "false"}
        title={host.hovers() ? undefined : says}
        onClick={toggle}
        onKeyDown={renames(host, f.id)}
      >
        <span className="caret" aria-hidden="true">
          ▶
        </span>
        <span className="fname">{f.name}</span>
      </button>
      <span className="fill" onClick={toggle}>
        {closed ? (
          held ? (
            <span className="count closed" title={plural(held, "closed agent")}>
              <i aria-hidden="true" />
              {String(held)}
            </span>
          ) : null
        ) : (
          <StateChips t={t} of={t.open} />
        )}
        {host.snapshot ? null : (
          <span className="f-acts" onClick={stop}>
            <FolderActs host={host} n={n} />
          </span>
        )}
      </span>
    </div>
  );
}

/** A folder's × asking first, under its line (Parts.tsx's AskClose). */
function CloseAsk({ host, f }: { host: ListHost; f: TreeFolder }) {
  const { said, where } = host.closeAsk(f);
  return (
    <AskClose
      f={f}
      said={said}
      where={where}
      go={() => host.closeFolderGo(f)}
      cancel={() => host.closeAskCancel()}
      focus={(which) => host.askFocus(which)}
    />
  );
}

/** A box's fold: its line ("▸ N closed"), and under it what it shows -- open, all in it (a closed line, its newest, and
 * at their foot a Show more listing the next of them); folded, those open in a pane. */
function Fold({ host, n }: { host: ListHost; n: FoldNode }) {
  return (
    <>
      <button
        className="agent-group fold-line"
        type="button"
        aria-expanded={n.shown ? "true" : "false"}
        data-key={n.key}
        title={n.title}
        onClick={() => host.toggleFold(n.name, n.foldKey)}
      >
        <FoldMark open={n.shown} /> {n.says}
      </button>
      <Kids host={host} kids={n.kids} />
      {n.more ? (
        <button
          className="agent-group fold-more"
          type="button"
          data-key={`${n.key}/more`}
          title={`${n.more} older ${n.name.toLowerCase()} agents not listed`}
          onClick={() => host.foldMore(n.foldKey)}
        >
          {`Show ${Math.min(CLOSED_PAGE, n.more)} more of ${n.more}`}
        </button>
      ) : null}
    </>
  );
}
