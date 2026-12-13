// A FOLDER'S HOVER CARD (Card.tsx): what a folder holds, as a tree, its first level shown -- every group's actors in it
// (step 35) -- live (in the rail), its buttons first, as its line's in the list ("+ actor", a new folder in it,
// rename, delete, close; a closed one's: rename, delete, reopen), its name box under them while one is named, the
// question its × asks first, a folder of the tree opened in place by a click, an actor shown by one, and at its foot,
// the folder opened in the rail or the rail drilled into it.
import { Fragment, type CSSProperties } from "react";
import type { TreeFolder } from "@galaxia/ui/home/list";
import { Html } from "../page/PageNode";
import { CardAct, EditBox, RowStatus, type CardEdit, type CardHost, type CardWhat } from "./CardParts";
import { AskClose } from "./Parts";
import { railName } from "./rail-model";
import { statusOf } from "./status";
import { boxGroups, closedSays, folderPath, folderTally, kidFolders, OPEN, parentOf, shownClosed } from "./tree";
import type { Gatherer } from "./types";

type FolderWhat = Extract<CardWhat, { kind: "folder" }>;

/** A card's "+ actor", started in its folder in `g` to begin with: the directory asked in a box beside it, if
 * none is known or starting there fails, the list being folded away. */
function StartAct({ host, g, f }: { host: CardHost; g: Gatherer; f: TreeFolder }) {
  const s = host.startInfo(g, f);
  if (!s) return null;
  return (
    <button
      className={"act start new-actor" + (s.busy ? " busy" : "")}
      type="button"
      data-pop={s.key || undefined}
      disabled={s.disabled || undefined}
      title={s.title}
      aria-label={s.label}
      aria-haspopup={(s.haspopup as "menu" | "dialog" | null) || undefined}
      aria-expanded={s.expanded === null ? undefined : s.expanded ? "true" : "false"}
      onClick={(ev) => host.startPress(g, f, ev.currentTarget)}
    >
      <span className="plus" aria-hidden="true">
        +
      </span>
      <Html node={host.icon("agent", 14)} />
    </button>
  );
}
const icon = (host: CardHost, name: string, size: number) => <Html node={host.icon(name, size)} />;

export function FolderCard({ host, w, edit }: { host: CardHost; w: FolderWhat; edit: CardEdit | null }) {
  const { ctx } = host,
    { g, f, live } = w;
  const up = parentOf(ctx, f),
    closed = shownClosed(ctx, f);
  const rows = <Tree host={host} id={f.id} depth={0} live={live} opened={w.opened} />;
  const has = treeHas(host, f.id);
  const rename = (
    <CardAct
      key="rename"
      cls="rename"
      title={`Rename ${f.name}`}
      icon={icon(host, "pencil", 13)}
      run={() => host.editIn({ g: "", id: f.id, parent: up })}
    />
  );
  const del = (
    <CardAct
      key="delete"
      cls="delete"
      title={`Delete ${f.name} · its contents move up a level`}
      icon={icon(host, "bin", 14)}
      run={() => {
        host.cardHide();
        host.deleteFolder(f.id);
      }}
    />
  );
  const ask = w.asking && live ? host.closeAsk(f) : null;
  return (
    <>
      <div className="c-who">
        <span className="c-folder">{icon(host, "folder", 18)}</span>
        <div className="tx">
          <div className="c-nm">{f.name}</div>
          <div className="c-sub">
            {[up === null ? "At the list's top" : folderPath(ctx, up), closed ? "closed" : null]
              .filter(Boolean)
              .join(" / ")}
          </div>
        </div>
      </div>
      {live ? (
        <div className="c-acts">
          {closed ? (
            <>
              {rename}
              {del}
              <CardAct
                cls="reopen"
                title={`Reopen ${f.name} · its agents stay closed`}
                icon={icon(host, "folderOpen", 14)}
                run={() => host.reopenFolder(f.id)}
              />
            </>
          ) : (
            <>
              {g ? <StartAct host={host} g={g} f={f} /> : null}
              <CardAct
                cls="new"
                title={`New folder in ${f.name}`}
                icon={icon(host, "folderNew", 14)}
                run={() => host.editIn({ g: "", id: null, parent: f.id })}
              />
              {rename}
              {del}
              <CardAct
                cls="close"
                title={`Close ${f.name} and every agent in it`}
                icon={<Html node={host.closeIcon()} />}
                run={() => host.pressClose(f)}
              />
            </>
          )}
        </div>
      ) : null}
      {ask ? (
        <AskClose
          f={f}
          said={ask.said}
          where={ask.where}
          go={() => host.closeGo(f)}
          cancel={() => host.closeCancel()}
          focus={(which) => host.askFocus(which)}
          out={(ev) => host.askOut(ev)}
        />
      ) : null}
      {live && edit ? <EditBox host={host} e={edit} /> : null}
      {has ? <div className="c-tree">{rows}</div> : <div className="c-st">Empty</div>}
      {/* in the rail: opened there, or, the rail drilled into it, nothing to open */}
      {live ? (
        w.here ? null : (
          <button
            className="c-more"
            type="button"
            onClick={() => {
              host.cardHide();
              host.openInRail(f.id);
            }}
          >
            Open in the rail ›
          </button>
        )
      ) : (
        <div className="c-hint">Click to open or fold it</div>
      )}
      {live && !w.here ? (
        <button className="c-more only" type="button" onClick={() => host.railDrill({ f: f.id })}>
          Show only this folder ›
        </button>
      ) : null}
    </>
  );
}

/** Whether folder `id`'s tree has anything to show: a folder not closed, an actor open, a saved or closed one -- of
 * any group. */
function treeHas(host: CardHost, id: number): boolean {
  const { ctx } = host,
    groups = new Map<string, unknown[]>(boxGroups(ctx, id));
  return (
    kidFolders(ctx, id).some((k) => k.hidden !== "hidden" && !shownClosed(ctx, k)) ||
    !!(groups.get(OPEN) || []).length ||
    !!(groups.get("Saved") || []).length ||
    groups.has("Closed")
  );
}

/** What is in folder `id`, as the list has it, `depth` in: its folders, each with how many actors it holds open --
 * opened, what is in it under it -- then its actors open (every group's), then how many of its actors are saved and
 * closed. Live, a folder's row a button opening or folding it, an actor's one showing it. */
function Tree(p: { host: CardHost; id: number; depth: number; live: boolean; opened: ReadonlySet<number> }) {
  const { host, id, depth, live, opened } = p,
    { ctx } = host;
  const pad = { "--depth": depth } as CSSProperties;
  const groups = new Map(boxGroups(ctx, id));
  const actors = groups.get(OPEN) || [];
  const saved = groups.get("Saved") || [];
  const rest = [
    saved.length ? `${saved.length} saved` : null,
    groups.has("Closed") ? closedSays(ctx, id, (groups.get("Closed") || []).length) : null,
  ].filter(Boolean);
  return (
    <>
      {kidFolders(ctx, id)
        .filter((k) => k.hidden !== "hidden" && !shownClosed(ctx, k)) // said with the closed ones
        .map((k) => {
          const open = live && opened.has(k.id),
            n = folderTally(ctx, k.id).open;
          const parts = (
            <>
              <span className="caret" aria-hidden="true">
                ▶
              </span>
              <span className="g">{icon(host, open ? "folderOpen" : "folder", 14)}</span>
              <span className="nm">{k.name}</span>
              <span className="st">{n ? String(n) : ""}</span>
            </>
          );
          return (
            <Fragment key={`f${k.id}`}>
              {live ? (
                <button
                  className="c-row c-frow"
                  type="button"
                  aria-expanded={open ? "true" : "false"}
                  style={pad}
                  title={`${open ? "Fold" : "Open"} ${k.name}`}
                  onClick={(ev) => {
                    ev.stopPropagation();
                    host.treeToggle(k.id);
                  }}
                >
                  {parts}
                </button>
              ) : (
                <div className="c-row c-frow" style={pad}>
                  {parts}
                </div>
              )}
              {open ? <Tree {...p} id={k.id} depth={depth + 1} /> : null}
            </Fragment>
          );
        })}
      {actors.map(({ g, a }) => {
        const [cls, label] = statusOf(ctx, a);
        const parts = (
          <>
            <Html node={host.actorLogo(a)} />
            <span className="nm">{railName(a).text}</span>
            <RowStatus cls={cls} label={label} />
          </>
        );
        return live ? (
          <button
            key={`a${a.channel}`}
            className="c-row"
            type="button"
            style={pad}
            title={`Show it · ${host.besideKey}+click to open side by side`}
            onClick={(ev) => {
              host.cardHide();
              host.pick(g.name, a.channel, ev);
            }}
          >
            {parts}
          </button>
        ) : (
          <div key={`a${a.channel}`} className="c-row" style={pad}>
            {parts}
          </div>
        );
      })}
      {rest.length ? (
        <div className="c-rest" style={pad}>
          {rest.join(" · ")}
        </div>
      ) : null}
    </>
  );
}
