// THE PANELS' FRAMES STRETCHED while a bar between them is dragged (place.ts). Each panel's frame shows a page of a
// process of its own (application_layer/server/api/apps.py's Origin-Agent-Cluster); a frame given a new size is drawn by
// the page only once its own page has drawn itself at that size (Chromium's surface synchronization), and the page's
// next frame waits for it -- so frames resized at every move of the pointer cost the page about every second frame of
// the drag. A frame whose size stays as it is costs the page nothing, whatever its page draws.
//
// So as a bar is pressed, each frame beside it is made, once, as large as its pane can grow in the drag (by the length
// of the panes on the bar's other side), held against its pane's far side -- the side away from the bar -- and clipped
// by its pane; and its panel is told, at each move, what its pane shows of it: its kit (frontend/packages/kit's
// lighthouse.js, `showVisible`) lays the panel's page out to that, where it shows. The panel follows the bar, laid out
// anew at each move, and the page never waits for it. Let go, each frame takes its pane's size, once, and its panel
// lays itself out as before. A frame is made larger only once its panel says it lays itself out to what shows -- never,
// a moment, laid out at a size no part of which shows; a panel that doesn't say so (not connected yet) keeps its frame
// its pane's size, resized at each move as before.
import { openPanes } from "../apps/drag";
import type { AppPane } from "../apps/host";

type Shown = { w: number; h: number; endX: boolean; endY: boolean };
interface Item {
  frame: HTMLIFrameElement;
  box: HTMLElement;
  pane: AppPane;
  end: boolean;
  grow: number;
  told: string;
  stretched: boolean;
  was: string | null; // (the frame's own style, given back)
  placedBox: boolean; // (its box given a position to hold the frame in: taken off again)
}

/** The frames in `sides` -- each a panel's element on one side of a bar along `dir` (`end`: after the bar, its far
 * side its end), each able to grow `grow` px -- stretched as said above -> what follows each move (once the panels are
 * placed) and what ends it. */
export function stretch(
  dir: "row" | "col",
  sides: { el: HTMLElement; end: boolean; grow: number }[],
): { follow(): void; end(): void } {
  const row = dir === "row";
  const items: Item[] = [];
  for (const { el, end, grow } of sides)
    for (const frame of el.querySelectorAll<HTMLIFrameElement>("iframe.app-frame")) {
      const pane = [...openPanes].find((p) => p.frame === frame);
      const box = frame.parentElement;
      if (!pane || !box || !frame.checkVisibility() || box.classList.contains("mini") || grow < 1) continue;
      items.push({ frame, box, pane, end, grow, told: "", stretched: false, was: null, placedBox: false });
    }
  let over = false;
  const shown = (it: Item): Shown => ({
    w: it.box.clientWidth,
    h: it.box.clientHeight,
    endX: row && it.end,
    endY: !row && it.end,
  });
  const tell = (it: Item): Promise<boolean> | null => {
    const s = shown(it),
      k = JSON.stringify(s);
    if (k === it.told) return null;
    it.told = k;
    return it.pane.visible(s);
  };
  const enlarge = (it: Item): void => {
    if (over || it.stretched) return;
    it.stretched = true;
    it.was = it.frame.getAttribute("style");
    if (getComputedStyle(it.box).position === "static") {
      it.box.style.position = "relative";
      it.placedBox = true;
    }
    it.box.classList.add("frames-stretched");
    const f = it.frame.style,
      size = (row ? it.box.clientWidth : it.box.clientHeight) + it.grow;
    f.setProperty("position", "absolute");
    f.setProperty("flex", "none");
    f.setProperty("max-width", "none");
    f.setProperty("max-height", "none");
    // as large as its pane can grow along the bar's way, as large as its pane across it; held against its far side
    f.setProperty(row ? "top" : "left", "0");
    f.setProperty(row ? "height" : "width", "100%");
    f.setProperty(row ? (it.end ? "right" : "left") : it.end ? "bottom" : "top", "0");
    f.setProperty(row ? "width" : "height", `${size}px`);
  };
  // each panel told what shows of it (all of it, as yet), and its frame made larger once it says it lays itself out so
  for (const it of items) void tell(it)?.then((heard) => heard && enlarge(it));
  return {
    follow() {
      for (const it of items) void tell(it);
    },
    end() {
      over = true;
      for (const it of items) {
        if (it.stretched) {
          if (it.was === null) it.frame.removeAttribute("style");
          else it.frame.setAttribute("style", it.was);
          it.box.classList.remove("frames-stretched");
          if (it.placedBox) it.box.style.removeProperty("position");
        }
        void it.pane.visible(null);
      }
    },
  };
}
