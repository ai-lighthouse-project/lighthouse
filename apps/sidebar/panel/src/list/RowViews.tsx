// The list's ROWS (model.ts's Row): an actor's, a task's (an app with its own agents: DESIGN.md step 44), an app's, a
// terminal's -- each its item's state at its left, its name, its buttons over its face while hovered (list.css), its face
// or faces at its right; pressed, its item shown; dragged, put in a folder (nothing is put in an app's row by hand). A row
// is a box (`.agent`, what is dragged) holding its main button (`.a-main`: its state, name and face; what a press, a key
// or a right-click on the row does) and, beside it, its own buttons (bookmark, ×, a selected actor's check): no button
// inside another, each one the keys reach in turn. A row being named is a box in place of its name, its main part a div.
import { type DragEvent, type MouseEvent, type ReactNode } from "react";
import { firstLine } from "@lighthouse/ui/format";
import { frameOf } from "@lighthouse/ui/stage/model";
import { Html } from "../page/PageNode";
import type { ListHost } from "./host";
import { Badges, offeredButton, taskOfferedButton } from "./Offered";
import { bgLines } from "./bg";
import { peerSaid, type Peer } from "./peer";
import { Face, NameBox, RowButton, TabMark } from "./Parts";
import type { ActorRow, TaskRow } from "./rows";
import type { Actor, Gatherer } from "./types";

/** What a row's own buttons and drags call of the page: the list's, or the rail's. */
export type RowHost = Pick<
  ListHost,
  "snapshot" | "saveIcon" | "closeIcon" | "icon" | "setSaved" | "togglePick" | "dragEnd"
>;

/** A row dragged -- by the pointer, carry.ts's (`data-carry`: the browser's own drag is not carried out of a frame) --:
 * `start` says what. */
export const drags = (host: RowHost, start: (ev: DragEvent) => void) =>
  host.snapshot
    ? {}
    : {
        "data-carry": "",
        onDragStart: (ev: DragEvent) => {
          ev.stopPropagation();
          start(ev);
        },
        onDragEnd: () => host.dragEnd(),
      };
/** A row's name double-clicked (or F2 on its row): named in a box in its place. */
const namedOnDouble = (host: ListHost, g: Gatherer, k: string) =>
  host.snapshot
    ? {}
    : {
        onDoubleClick: (ev: MouseEvent) => {
          if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
          ev.stopPropagation();
          host.cardHide(ev);
          host.startItemRename(g, k);
        },
      };

/** A row's buttons (bookmark, ×), one group -- shown over its face while it is hovered; none: nothing. */
const acts = (...bs: ReactNode[]) => (bs.some(Boolean) ? <span className="a-acts">{bs}</span> : null);
/** A bookmark: saved (filled), or to be; in a snapshot, filled if saved, and nothing to press. */
export function saveButton(
  host: RowHost,
  saved: boolean,
  title: [string, string],
  label: [string, string],
  run: () => void,
) {
  if (host.snapshot)
    return saved ? (
      <span key="save" className="save-btn on" title="Saved for later">
        <Html node={host.saveIcon(true)} />
      </span>
    ) : null;
  return (
    <RowButton
      key="save"
      className={"save-btn" + (saved ? " on" : "")}
      aria-pressed={saved ? "true" : "false"}
      title={saved ? "Saved for later · click to unsave" : title[1]}
      aria-label={saved ? label[0] : label[1]}
      run={run}
    >
      <Html node={host.saveIcon(saved)} />
    </RowButton>
  );
}
/** An actor's bookmark (a coordinator agent's too: saved, it is in its node's saved line once closed). */
export function actorSave(host: RowHost, g: Gatherer, a: Actor, saved: boolean): ReactNode {
  return saveButton(host, saved, ["", "Save for later"], ["Unsave", "Save for later"], () =>
    host.setSaved(g.name, a, !saved),
  );
}
/** A ×: `title`, `label` what it says, `run` what it does. */
export const closeButton = (host: Pick<ListHost, "closeIcon">, title: string, label: string, run: () => void) => (
  <RowButton key="close" className="close-btn" title={title} aria-label={label} run={run}>
    <Html node={host.closeIcon()} />
  </RowButton>
);

export const minimizeButton = (host: Pick<ListHost, "icon">, label: string, run: () => void) => (
  <RowButton
    key="minimize"
    className="minimize-btn"
    title={`${label} · remove from the tab`}
    aria-label={label}
    run={run}
  >
    <Html node={host.icon("M4 8h8", 13)} />
  </RowButton>
);

/** A selected actor's check, over its face's corner, once two or more are selected: a click on it leaves it out. A
 * button of the row's own, beside its main one (list.css places it on the face). */
export function PickCheck({ host, g, a, name }: { host: RowHost; g: Gatherer; a: Actor; name: string }) {
  return (
    <button
      className="pick"
      type="button"
      title="Selected · click to deselect"
      aria-label={`Deselect ${name}`}
      onClick={(ev) => {
        ev.stopPropagation();
        host.togglePick(g, a);
      }}
    >
      <Html node={host.icon("M4.25 8.25l2.5 2.5 5-5.25", 11)} />
    </button>
  );
}

/** An actor's row: its state at its left, its name -- else what it was last asked -- its face at its right. Its name
 * double-clicked once it is the one shown (or F2): named there. Shift+click selects it with others. */
export function ActorRowView({ host, r }: { host: ListHost; r: ActorRow }) {
  const { g, a, naming, named, asked, current } = r,
    [cls, label] = r.status;
  const hovers = host.hovers(),
    snap = host.snapshot;
  const nameIt =
    snap || !current
      ? {}
      : {
          title: hovers ? undefined : `${host.nameNote(g, a)}Double-click to ${named ? "rename" : "name"} it`,
          onDoubleClick: (ev: MouseEvent) => {
            if (ev.metaKey || ev.ctrlKey || ev.shiftKey) return;
            ev.stopPropagation();
            host.startRename(g, a);
          },
        };
  const close =
    r.close &&
    closeButton(
      host,
      r.close === "close" ? "Close this session, even mid-turn" : "Never started · remove it from the list",
      "Close session",
      () => host.closeActor(g, a, r.close!),
    );
  const bg = a.background || [];
  const check = r.checked ? <PickCheck host={host} g={g} a={a} name={r.label.text} /> : null;
  const kids = (
    <>
      <span className={`dot ${cls}`} aria-label={label} />
      <div>
        {naming ? (
          <NameBox host={host} />
        ) : (
          <div className={"name" + (r.label.cls ? ` ${r.label.cls}` : "")} {...nameIt}>
            {r.label.text}
          </div>
        )}
        {r.onInstance || r.peer ? <RowSub on={r.onInstance} peer={r.peer} /> : null}
        {bgLines(bg).map((l) => (
          <div
            key={l.left ? "left" : "bg"}
            className={"bgline" + (l.left ? " left" : "")}
            title={l.tasks.map((t) => `${host.taskKind(t.kind)}: ${t.label || t.id}`).join("\n")}
          >
            {l.text}
          </div>
        ))}
      </div>
      <span className="a-face">
        <Badges host={host} g={g} a={a} />
        <TabMark at={r.tab} />
        <Face host={host} a={a} />
      </span>
    </>
  );
  const cl =
    "agent" + (naming ? " renaming" : "") + (r.coordinator ? " coordinator" : "") + (r.picked ? " picked" : "");
  // its state on its box too (data-current), as list.css draws it; its main button's for a screen reader (aria-current)
  const box = {
    "data-key": r.key,
    "data-group": r.group,
    "data-open": r.open ? "true" : undefined,
    "data-current": current ? "true" : undefined,
    "data-of-app": r.ofApp ? "true" : undefined, // (DESIGN.md 44.8: an app's own agent, its app in the Apps part)
  } as const;
  const title = hovers
    ? undefined
    : `${host.harnessName(a.harness)} · ${label} · ${a.channel}${a.cwd ? "\n" + a.cwd : ""}` +
      (asked && named ? `\nAsked: ${firstLine(asked, 300)}` : "") +
      (a.recap && a.recap.text ? `\nRecap, ${host.ago(a.recap.at)}: ${a.recap.text}` : "") +
      (snap
        ? ""
        : `\n${host.besideKey}+click to open side by side${r.coordinator ? "" : "\nShift+click to select several"}`);
  if (naming)
    return (
      <div className={cl} {...box}>
        <div className="a-main" aria-current={current ? "true" : "false"} title={title}>
          {kids}
        </div>
        {check}
      </div>
    );
  const drag = r.coordinator ? {} : drags(host, (ev) => host.dragActor(ev, g, a));
  return (
    <div className={cl} {...box} data-card={`${g.name}\u0000${a.channel}`} {...drag}>
      <button
        className="a-main"
        type="button"
        aria-current={current ? "true" : "false"}
        title={title}
        onClick={(ev) => {
          if (ev.shiftKey && !snap && !r.coordinator) {
            ev.preventDefault();
            host.togglePick(g, a);
            return;
          }
          // (DESIGN.md 44.8) its card put away, as a task's or an app's row's click does: an app's own agent opens its
          // app's panel beside the list, which a card left up would cover (a native page hidden under it)
          host.cardHide(ev);
          host.pick(g.name, a.channel, ev);
        }}
        onContextMenu={(ev) => host.pickBeside(g.name, a.channel, ev)}
        onKeyDown={(ev) => {
          if (ev.key === "F2" && !snap) {
            ev.preventDefault();
            host.startRename(g, a);
          }
        }}
      >
        {kids}
      </button>
      {acts(
        offeredButton(host, g, a, cls),
        r.ofApp && !r.saved ? null : actorSave(host, g, a, r.saved),
        !snap && (current || r.open || (r.tab && !r.ofApp))
          ? minimizeButton(host, "Minimize agent", () => host.minimize(g.name, a.channel))
          : null,
        close,
      )}
      {check}
    </div>
  );
}

/** A task's actors' faces, where it shows no app (three at most, then how many more). */
function TaskFaces({ host, r }: { host: ListHost; r: TaskRow }) {
  return (
    <span className="t-faces">
      <TabMark at={r.tab} />
      {r.faces.map(({ a, status }) => {
        const src = host.avatarSrc(a);
        const said =
          (a.name && a.name.text) || (a.last_user_message ? firstLine(a.last_user_message, 120) : "No message yet");
        return src ? (
          <img
            key={a.channel}
            className={"t-face" + (frameOf(a) === "hexagon" ? " hexa" : "")}
            src={src}
            alt=""
            title={`${said} · ${status[1]}`}
            draggable="false"
          />
        ) : (
          <span key={a.channel} className="t-face none" title={said}>
            <Html node={host.harnessLogo(a.harness)} />
          </span>
        );
      })}
      {r.more ? <span className="t-more">{`+${r.more}`}</span> : null}
    </span>
  );
}

/** A task's row shows its lead's state, task name, and actors' faces. */
export function TaskRowView({ host, r }: { host: ListHost; r: TaskRow }) {
  const { g, t, name, first, naming } = r,
    [cls, label] = r.status;
  const k = `task:${t.id}`,
    snap = host.snapshot;
  const save =
    r.saved &&
    saveButton(host, true, ["", "Save the task for later"], ["Unsave the task", "Save the task for later"], () =>
      host.saveTask(g.name, t.id, false),
    );
  const close =
    !snap && r.closable
      ? closeButton(host, "Close the task · it reopens as it was", "Close the task", () => host.closeTask(g.name, t.id))
      : null;
  const minimize =
    !snap && (r.current || r.open || r.tab)
      ? minimizeButton(host, "Minimize task", () => host.minimize(g.name, `t${t.id}`))
      : null;
  const kids = (
    <>
      <span className={`dot ${cls}`} aria-label={label} />
      <div>
        {naming ? (
          <NameBox host={host} />
        ) : (
          <div className="name" {...namedOnDouble(host, g, k)}>
            {name}
          </div>
        )}
      </div>
      <TaskFaces host={host} r={r} />
    </>
  );
  const box = {
    "data-key": r.key,
    "data-group": r.group,
    "data-open": r.open ? "true" : undefined,
    "data-current": r.current ? "true" : undefined,
  } as const;
  const current = r.current ? "true" : "false";
  const title = host.hovers()
    ? undefined
    : `${name} · ${r.what || "empty"}${snap ? "" : `\n${host.besideKey}+click to open side by side\nDouble-click the name (or F2) to ${t.name ? "rename" : "name"} it`}`;
  if (naming)
    return (
      <div className="agent task renaming" {...box}>
        <div className="a-main" aria-current={current} title={title}>
          {kids}
        </div>
      </div>
    );
  const drag = first && !r.coordinator ? drags(host, (ev) => host.dragItems(ev, g, r.items)) : {};
  return (
    <div
      className={"agent task" + (r.coordinator ? " coordinator" : "")}
      {...box}
      data-card={`${g.name}\u0000${k}`}
      {...drag}
    >
      <button
        className="a-main"
        type="button"
        aria-current={current}
        title={title}
        // pressed, its card put away: a live card stays while the pointer is on the row, over the panels the task opens
        onClick={(ev) => {
          host.cardHide(ev);
          host.openTask(g.name, t.id, ev);
        }}
        onKeyDown={(ev) => {
          if (ev.key === "F2" && !snap) {
            ev.preventDefault();
            host.startItemRename(g, k);
          }
        }}
      >
        {kids}
      </button>
      {acts(taskOfferedButton(host, g, r), save || null, minimize, close)}
    </div>
  );
}

function RowSub({ on, peer }: { on?: string; peer?: Peer }) {
  const said = peer ? peerSaid(peer) : null;
  return (
    <div className="row-sub">
      {said ? (
        <span className={"row-on row-peer" + (peer!.down ? " down" : "")} title={said.title}>
          {said.text}
        </span>
      ) : null}
      {on ? (
        <span className="row-on" title={`It runs on ${on}, a client of this Lighthouse`}>
          on {on}
        </span>
      ) : null}
    </div>
  );
}
