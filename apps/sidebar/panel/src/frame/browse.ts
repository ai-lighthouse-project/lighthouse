// A START BOX'S BROWSE… in the Sidebar's own frame (the list's form for a new agent, starts.ts's newForm; the start
// boxes' popup draws its own, popup/start.tsx): a button beside the directory box and, pressed, @lighthouse/ui's
// FolderBrowser under it -- the folders of the machine the box starts on (This Mac: docs.listing; another machine:
// machines.listing, its folders only; another Lighthouse of this server: its own, listed there for a start in the
// group the box starts in), the one gone into put in the box.
import { createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { FolderBrowser } from "@lighthouse/ui/FolderBrowser";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { listFoldersOn } from "../list/start-popup";
import { el } from "../page/dom";
import { state } from "../page/state";

/** What a box's Browse… walks for a start on `machine`: that machine's folders, from its home folder there (This Mac's:
 * this home's; another machine's, or another Lighthouse's of this server: "~" there). */
export const browseFrom = (machine: string | undefined): string => {
  if (!machine || machine === LOCAL) return state.home?.home_dir || "";
  return "~";
};

/** Browse… for directory box `input` (a start on `machine`; another Lighthouse's, for a start in `scope`'s group): its
 * button, and where the browser opens under it; `picked`, told of each folder put in the box. Both null where there is
 * none to browse. */
export function browseFor(
  input: HTMLInputElement,
  machine: string | undefined,
  picked: () => void,
  scope?: { group: string; alone?: boolean },
): { button: HTMLButtonElement | null; at: HTMLElement | null } {
  const home = browseFrom(machine);
  if (!home) return { button: null, at: null };
  const at = el("div", { class: "browse-at" });
  let shown: Root | null = null;
  const button = el(
    "button",
    {
      type: "button",
      class: "browse-btn",
      "aria-expanded": "false",
      title: "Pick a folder on this machine",
      onclick: () => {
        button.setAttribute("aria-expanded", shown ? "false" : "true");
        if (shown) {
          shown.unmount();
          shown = null;
          return;
        }
        shown = createRoot(at);
        shown.render(
          createElement(FolderBrowser, {
            from: input.value,
            home,
            list: listFoldersOn(machine, scope),
            onPick: (d: string) => {
              input.value = d;
              picked();
            },
          }),
        );
      },
    },
    "Browse…",
  );
  return { button, at };
}
