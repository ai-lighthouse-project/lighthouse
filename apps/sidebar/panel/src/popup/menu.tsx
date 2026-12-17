// A menu's own page (list/menu-popup.ts): the Sidebar's popup "menu", this app's page again in a frame the page places
// below the button it hangs from. No connection of its own: its heading and items come from the panel that opened it
// (MenuWire), the one chosen goes back (its index; a new agent's line, with what its harness and machine drop-downs say:
// list/AgentLine.tsx) -- the panel runs it; a line's Where's Browse… asks the panel for a folder's folders (StartBoxList,
// answered StartBoxListed). Its keys its own as it opens (the page asked for them): the first item in focus, arrows,
// Home and End between them (a box or a drop-down in focus keeps them, to type or pick in it), a letter to the next item
// it starts, Enter or Space choosing; Esc is the page's, which closes it.
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import { createElement, Fragment } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import type { Listed } from "@lighthouse/ui/FolderBrowser";
import { LOCAL } from "@lighthouse/ui/home/executors";
import type { MenuSaid, MenuWire, StartBoxList, StartBoxListed } from "../list/card-wire";
import { AgentLine, type ListOn } from "../list/AgentLine";
import { takeKeys } from "./keys";

const h = createElement;

/** The menu drawn from what the panel hands it, the item chosen handed back. */
export function startMenu(popup: LighthousePopupSelf): void {
  const node = document.createElement("div");
  node.className = "br-menu row-menu popup";
  node.setAttribute("role", "menu");
  document.body.prepend(node);
  const root = createRoot(node);
  const chose = (i: number) => popup.post({ chose: i } satisfies MenuSaid);
  const items = () => [...node.querySelectorAll<HTMLElement>("[role=menuitem]")];
  node.addEventListener("keydown", (ev) => {
    // (a drop-down's keys its own, arrows picking in it; a box's, typed in it)
    if (ev.target instanceof HTMLSelectElement || ev.target instanceof HTMLInputElement) return;
    const all = items(),
      at = all.indexOf(document.activeElement as HTMLElement);
    const go = (i: number) => all[(i + all.length) % all.length]?.focus();
    if (ev.key === "ArrowDown") go(at + 1);
    else if (ev.key === "ArrowUp") go(at < 0 ? -1 : at - 1);
    else if (ev.key === "Home") go(0);
    else if (ev.key === "End") go(all.length - 1);
    else if (ev.key.length === 1 && /\S/.test(ev.key) && !ev.metaKey && !ev.ctrlKey) {
      const k = ev.key.toLowerCase();
      const next = [...all.slice(at + 1), ...all.slice(0, at + 1)].find((b) =>
        (b.querySelector(".nm")?.textContent || "").trim().toLowerCase().startsWith(k),
      );
      next?.focus();
    } else return;
    ev.preventDefault();
  });
  // Browse…'s listings, asked of the panel and answered by their number
  const waiting = new Map<number, { ok: (got: Listed) => void; no: (e: Error) => void }>();
  let asks = 0;
  const list: ListOn = (dir, machine, scope) =>
    new Promise<Listed>((ok, no) => {
      const ask = ++asks;
      waiting.set(ask, { ok, no });
      popup.post({
        list: { n: ask, dir, ...(machine !== LOCAL ? { machine } : {}), ...(scope ?? {}) },
      } satisfies StartBoxList);
    });
  let first = true;
  popup.onMessage((m) => {
    const listed = (m as Partial<StartBoxListed> | null)?.listed;
    if (listed && typeof listed === "object") {
      const asked = waiting.get(listed.n);
      waiting.delete(listed.n);
      if (listed.got) asked?.ok(listed.got);
      else asked?.no(new Error(listed.error || "not listed"));
      return;
    }
    const w = m as MenuWire;
    node.setAttribute("aria-label", w.head);
    const kids = [
      h(
        "div",
        { key: "hd", className: "hd", title: w.title || undefined },
        w.head,
        w.sub ? h("span", { className: "sub" }, w.sub) : null,
      ),
      ...w.items.map((it, i) =>
        it.sep
          ? h("div", { key: `sep${i}`, className: "sep", role: "separator" })
          : it.picks
            ? h(AgentLine, {
                key: `${i}:${it.text}`,
                picks: it.picks,
                text: it.text || "",
                note: it.note,
                button: { tabIndex: -1, onPointerMove: (ev) => ev.currentTarget.focus() },
                go: (picked) => popup.post({ chose: i, picked } satisfies MenuSaid),
                list,
              })
            : (() => {
                const main = h(
                  "button",
                  {
                    key: `${i}:${it.text}`,
                    type: "button",
                    role: "menuitem",
                    tabIndex: -1,
                    className: it.small ? "small" : undefined,
                    style: it.depth ? { paddingLeft: `${10 + it.depth * 14}px` } : undefined,
                    onClick: () => chose(i),
                    onPointerMove: (ev: { currentTarget: HTMLElement }) => ev.currentTarget.focus(), // (as a menu's: the pointer's item in focus)
                    ...(it.data || {}),
                  },
                  // (its mark as the panel drew it: in the button's grid as it is)
                  h("span", {
                    className: "mk",
                    style: { display: "contents" },
                    dangerouslySetInnerHTML: { __html: it.html || "" },
                  }),
                  h("span", { className: "nm" }, it.text),
                  it.note ? h("span", { className: "at" }, it.note) : null,
                );
                if (!it.acts?.length) return main;
                return h(
                  "div",
                  { key: `line${i}`, className: "menu-line" },
                  main,
                  ...it.acts.map((a, n) =>
                    h("button", {
                      key: a.label,
                      type: "button",
                      role: "menuitem",
                      tabIndex: -1,
                      className: "act",
                      title: a.label,
                      "aria-label": a.label,
                      onClick: () => popup.post({ chose: i, act: n } satisfies MenuSaid),
                      onPointerMove: (ev: { currentTarget: HTMLElement }) => ev.currentTarget.focus(),
                      dangerouslySetInnerHTML: { __html: a.html },
                    }),
                  ),
                );
              })(),
      ),
    ];
    flushSync(() => root.render(h(Fragment, null, ...kids)));
    if (!first) return;
    first = false;
    takeKeys(() => items()[0]); // the keys asked of the page, the first item given them
  });
}
