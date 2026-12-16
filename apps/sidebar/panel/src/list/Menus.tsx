// A FOLDER'S BUTTONS in the list (over its counts while hovered): "+" starts agents, and "⋯" opens the folder
// actions (new folder, rename, hide, delete); its × closes it. A menu is a popup of the Sidebar's own (menu-popup.ts: the list's column is all its
// frame has, which would cut a menu off at its edge), its keys there -- arrows, Home/End, a letter, Esc giving the
// focus back; in a popup's page (the hover card's "+"), it opens in place, under its button. An item that opens a box
// of its own (an app's box) opens it from the same button, the menu closed: its second step.
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Html } from "../page/PageNode";
import { AgentLine } from "./AgentLine";
import { listFoldersOn } from "./listing";
import type { ListHost, MenuInfo, StartMenu } from "./host";
import { focusBack, menuWire, openMenu } from "./menu-popup";
import { rowPop, watchPop } from "./start-popup";
import type { FolderNode } from "./rows";
import type { Folder, Gatherer } from "./types";
import { inPopupPage, menuShown } from "./where";

/** The event the page sends when a press it never hears is made (a pane's frame, an app's panel). */
export const PRESSED_AWAY = "ag-pressed-away";

const stop = (ev: { stopPropagation(): void }) => ev.stopPropagation();

interface MenuProps {
  host: Pick<ListHost, "icon">;
  trigger: { className: string; "data-pop": string; title: string; "aria-label"?: string; disabled?: boolean };
  children: ReactNode;
  menu: () => MenuInfo | null;
  opening?: () => void;
  closed?: () => void;
  activate?: (ev: React.MouseEvent<HTMLButtonElement>) => void;
  buttonProps?: React.ButtonHTMLAttributes<HTMLButtonElement> & {
    "data-open"?: boolean;
    "data-background"?: boolean;
    "data-status"?: string;
  };
}

/** A button with a menu of the page's (`menu`, made as it opens): the page's own drop-down look (.br-menu.row-menu, its
 * heading, its items, its separators). `opening`: what a press does first, before the menu opens; `closed`, what its
 * closing does after. */
export function PageMenu(p: MenuProps) {
  return inPopupPage() ? <MenuHere {...p} /> : <MenuPopup {...p} />;
}

/** The menu a popup of the Sidebar's, below its button: a press on the button again shuts it; the list scrolled under
 * it, or the window resized, too (it no longer hangs where it should). */
function MenuPopup({ host, trigger, children, menu, opening, closed, activate, buttonProps }: MenuProps) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const shut = useRef<(() => void) | null>(null);
  // a box one of its items opened (an app's, the directory's) hanging from it: its menu closed as the box opened, its
  // button still says it has something open (start-popup.ts's popOpen)
  const [boxed, setBoxed] = useState(false);
  useEffect(() => watchPop(() => setBoxed(!!button.current && rowPop.el === button.current)), []);
  useEffect(() => () => shut.current?.(), []); // (its button gone: its menu too)
  useEffect(() => {
    if (!open) return;
    const away = () => shut.current?.();
    const scrolled = (ev: Event) => {
      const t = ev.target;
      if (t instanceof Node && button.current && t.contains(button.current)) away();
    };
    window.addEventListener(PRESSED_AWAY, away);
    window.addEventListener("resize", away);
    window.addEventListener("scroll", scrolled, true);
    return () => {
      window.removeEventListener(PRESSED_AWAY, away);
      window.removeEventListener("resize", away);
      window.removeEventListener("scroll", scrolled, true);
    };
  }, [open]);
  const show = () => {
    const b = button.current;
    if (!b) return;
    opening?.();
    const m = menu();
    if (!m || !m.items.length) return;
    setOpen(true);
    shut.current = openMenu(
      b,
      menuWire(m, host.icon),
      (i, picked, act) => {
        const it = m.items[i];
        if (!it || it.sep) return;
        if (act === undefined) it.run(b, picked);
        else it.acts?.[act]?.run(b);
      },
      (why) => {
        shut.current = null;
        setOpen(false);
        closed?.();
        if (why === "esc") focusBack(b); // (the keys the popup's: given back to its button)
      },
    );
  };
  return (
    <button
      ref={button}
      type="button"
      {...trigger}
      {...buttonProps}
      disabled={trigger.disabled || undefined}
      aria-haspopup="menu"
      aria-expanded={open || boxed ? "true" : "false"}
      onClick={(ev) => {
        stop(ev);
        if (shut.current) shut.current();
        else if (activate) activate(ev);
        else show();
      }}
      onContextMenu={
        activate
          ? (ev) => {
              ev.preventDefault();
              stop(ev);
              if (!shut.current) show();
            }
          : undefined
      }
      onKeyDown={(ev) => {
        buttonProps?.onKeyDown?.(ev);
        const menuKey =
          ev.key === "ArrowDown" || (activate && (ev.key === "ContextMenu" || (ev.shiftKey && ev.key === "F10")));
        if (ev.defaultPrevented || !menuKey || shut.current) return;
        ev.preventDefault();
        show();
      }}
    >
      {children}
    </button>
  );
}

/** The menu opened in place, under its button (a popup's page: the hover card's): its items' buttons, arrows between
 * them, Esc shutting it, its button given the focus back. */
function MenuHere({ host, trigger, children, menu, opening, closed }: MenuProps) {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const m = open ? menu() : null;
  useEffect(() => {
    if (!open) return;
    menuShown(true);
    list.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => menuShown(false);
  }, [open]);
  const shut = (back: boolean) => {
    setOpen(false);
    closed?.();
    if (back) button.current?.focus();
  };
  const keys = (ev: KeyboardEvent<HTMLDivElement>) => {
    // (a drop-down's keys its own, arrows picking in it; a box's, typed in it -- but Esc, the menu's)
    const box = ev.target instanceof HTMLSelectElement || ev.target instanceof HTMLInputElement;
    if (box && ev.key !== "Escape") return;
    const items = [...(list.current?.querySelectorAll<HTMLElement>("[role=menuitem]") || [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    const go = (i: number) => items[(i + items.length) % items.length]?.focus();
    if (ev.key === "ArrowDown") go(at + 1);
    else if (ev.key === "ArrowUp") go(at - 1);
    else if (ev.key === "Home") go(0);
    else if (ev.key === "End") go(items.length - 1);
    else if (ev.key === "Escape") shut(true);
    else return;
    ev.preventDefault();
    ev.stopPropagation();
  };
  return (
    <>
      <button
        ref={button}
        type="button"
        {...trigger}
        disabled={trigger.disabled || undefined}
        aria-haspopup="menu"
        aria-expanded={open ? "true" : "false"}
        onClick={(ev) => {
          stop(ev);
          if (open) return shut(false);
          opening?.();
          setOpen(true);
        }}
      >
        {children}
      </button>
      {m ? (
        <div
          ref={list}
          className="br-menu row-menu here"
          role="menu"
          aria-label={m.head}
          onKeyDown={keys}
          onClick={stop}
        >
          <div className="hd" title={m.title || undefined}>
            {m.head}
            {m.sub ? <span className="sub">{m.sub}</span> : null}
          </div>
          {m.items.map((it, i) =>
            it.sep ? (
              <div key={`sep${i}`} className="sep" role="separator" />
            ) : it.picks ? (
              <AgentLine
                key={`${i}:${it.text}`}
                picks={it.picks}
                text={it.text}
                note={it.note}
                go={(picked) => {
                  shut(false);
                  if (button.current) it.run(button.current, picked);
                }}
                list={(dir, machine, scope) => listFoldersOn(machine, scope)(dir)}
              />
            ) : it.acts?.length ? (
              <div key={`${i}:${it.text}`} className="menu-line">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    shut(false);
                    if (button.current) it.run(button.current);
                  }}
                >
                  <Html node={it.mark || host.icon(it.icon || "app", 16)} />
                  <span className="nm">{it.text}</span>
                  {it.note ? <span className="at">{it.note}</span> : null}
                </button>
                {it.acts.map((a) => (
                  <button
                    key={a.label}
                    type="button"
                    role="menuitem"
                    className="act"
                    title={a.label}
                    aria-label={a.label}
                    onClick={() => {
                      shut(false);
                      if (button.current) a.run(button.current);
                    }}
                  >
                    <Html node={host.icon(a.icon, 14)} />
                  </button>
                ))}
              </div>
            ) : (
              <button
                key={`${i}:${it.text}`}
                type="button"
                role="menuitem"
                className={it.small ? "small" : undefined}
                style={it.depth ? { paddingLeft: `${10 + it.depth * 14}px` } : undefined}
                onClick={() => {
                  shut(false);
                  if (button.current) it.run(button.current);
                }}
              >
                <Html node={it.mark || host.icon(it.icon || "app", 16)} />
                <span className="nm">{it.text}</span>
                {it.note ? <span className="at">{it.note}</span> : null}
              </button>
            ),
          )}
        </div>
      ) : null}
    </>
  );
}

/** A folder's "+" starts agents in its group by default. */
function StartPlus({ host, g, f }: { host: ListHost; g: Gatherer; f: Folder }) {
  return <PlusMenu host={host} menu={() => host.startMenu(g, f)} opening={() => host.startOpening(f)} />;
}

/** A "+" and its menu (`menu`, made as it opens: a group's or a folder's startMenu, the list head's aloneMenu) -- one
 * look and one use for every "+" of the list; none can start: a button that says why; `menu` none: no button. `cls`:
 * a class of its own besides. */
export function PlusMenu({
  host,
  menu,
  opening,
  cls = "",
}: {
  host: Pick<ListHost, "icon">;
  menu: () => StartMenu | null;
  opening: () => void;
  cls?: string;
}) {
  const s = menu();
  if (!s) return null;
  const own = cls ? ` ${cls}` : "";
  if (!s.items.length)
    return (
      <button className={`act add${own}`} type="button" disabled title={s.title || ""} aria-label={s.label}>
        <Html node={host.icon("plus", 16)} />
      </button>
    );
  return (
    <PageMenu
      host={host}
      trigger={{
        className: "act start new-actor new-more" + own + (s.busy ? " busy" : ""),
        "data-pop": s.key,
        title: s.title || "",
        "aria-label": s.label,
        disabled: s.off,
      }}
      menu={menu}
      opening={opening}
    >
      <Html node={host.icon("plus", 16)} />
    </PageMenu>
  );
}

/** "⋯": what it can do besides start things, as a menu -- so its row, hovered, shows two buttons, not six. */
function RowMore({ host, k, name, menu }: { host: ListHost; k: string; name: string; menu: () => MenuInfo }) {
  return (
    <PageMenu
      host={host}
      trigger={{
        className: "act row-more",
        "data-pop": k,
        title: `More for ${name}`,
        "aria-label": `More for ${name}`,
      }}
      menu={menu}
      opening={() => host.closePops()}
    >
      <Html node={host.icon("more", 16)} />
    </PageMenu>
  );
}

/** A small button on a folder's line, beside its start buttons. */
export function FolderAct({ cls, title, icon, run }: { cls: string; title: string; icon: Node; run: () => void }) {
  return (
    <button
      className={`act folder-act ${cls}`}
      type="button"
      title={title}
      aria-label={title}
      onClick={(ev) => {
        ev.stopPropagation();
        run();
      }}
    >
      <Html node={icon} />
    </button>
  );
}

/** A folder's buttons, over its counts on its line while it is hovered or in focus: "+" (its coordinator agent too,
 * while it has none open), "⋯" -- a folder made in it, it renamed (F2), it deleted -- and its ×. A closed one's: rename,
 * delete, reopen. */
export function FolderActs({ host, n }: { host: ListHost; n: FolderNode }) {
  const { g, f } = n;
  const rename = (
    <FolderAct
      cls="rename"
      title={`Rename ${f.name} (F2)`}
      icon={host.icon("pencil", 13)}
      run={() => host.startFolderEdit(f.id)}
    />
  );
  const del = (
    <FolderAct
      cls="delete"
      title={`Delete ${f.name} · its contents move up a level`}
      icon={host.icon("bin", 14)}
      run={() => host.deleteFolder(f.id)}
    />
  );
  if (n.closed)
    return (
      <>
        {rename}
        {del}
        <FolderAct
          cls="reopen"
          title={`Reopen ${f.name} · its agents stay closed`}
          icon={host.icon("folderOpen", 14)}
          run={() => host.reopenFolder(f.id)}
        />
      </>
    );
  return (
    <>
      {g ? <StartPlus host={host} g={g} f={f} /> : null}
      <RowMore host={host} k={`fmore:${f.id}`} name={f.name} menu={() => host.folderMore(f, n.crew)} />
      <FolderAct
        cls="close"
        title={`Close ${f.name} and every agent in it`}
        icon={host.closeIcon()}
        run={() => host.pressClose(f)}
      />
    </>
  );
}
