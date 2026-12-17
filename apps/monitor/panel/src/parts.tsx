// What the Monitor's cards draw as the page's list draws it (its features/list/Parts.tsx, faces.ts; core/page/harness.ts,
// icons.ts): an actor's face -- its avatar, served by the platform (lighthouse.origin's), or its harness's mark -- the
// bookmark of the saved, a folder's icon, and the glyph of an actor at work on one clock.
import { avatarSrc } from "@lighthouse/ui/stage/model";
import type { Actor, Home } from "./types";

/** A folder of actors (the page's ICONS.folder). */
export const FOLDER_ICON = "M1.75 4a1 1 0 0 1 1-1h3.4l1.5 1.6h5.6a1 1 0 0 1 1 1v6.65a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z";

/** A bookmark: the actor saved for later (filled), or to be. */
export function SaveIcon({ on }: { on: boolean }) {
  return (
    <svg
      viewBox="0 0 16 16"
      width="12"
      height="12"
      aria-hidden="true"
      fill={on ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinejoin="round"
    >
      <path d="M4.25 2.25h7.5v11.5L8 11l-3.75 2.75z" />
    </svg>
  );
}

/** Each harness's mark (harness_kit's, in the home's harness_info): its logo, white, on its colour, in a 24x24 circle --
 * an actor with no avatar's face; a harness with none, a grey circle with "?" -- named for a person, as the page's
 * (core/page/harness.ts's harnessMark). Each mark's SVG parsed once. */
const NS = "http://www.w3.org/2000/svg";
const MARKS = new Map<string, SVGSVGElement | null>();
function markNode(home: Home, h: string | null | undefined): SVGSVGElement {
  const info = (home.harness_info || {})[h ?? ""];
  const name = info?.label || "Unknown harness";
  let src = info?.mark ? MARKS.get(info.mark) : null;
  if (info?.mark && src === undefined) {
    const root = new DOMParser().parseFromString(info.mark, "image/svg+xml").documentElement;
    MARKS.set(info.mark, (src = root && root.nodeName === "svg" ? (root as unknown as SVGSVGElement) : null));
  }
  let svg: SVGSVGElement;
  if (src) svg = document.importNode(src, true);
  else {
    svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    const c = document.createElementNS(NS, "circle");
    for (const [k, v] of Object.entries({ cx: "12", cy: "12", r: "12", fill: "#898781" })) c.setAttribute(k, v);
    const t = document.createElementNS(NS, "text");
    for (const [k, v] of Object.entries({
      x: "12",
      y: "16",
      "text-anchor": "middle",
      fill: "#fff",
      "font-size": "12",
      "font-weight": "700",
      "font-family": "system-ui, sans-serif",
    }))
      t.setAttribute(k, v);
    t.textContent = "?";
    svg.append(c, t);
  }
  svg.querySelectorAll("title").forEach((t) => t.remove());
  const title = document.createElementNS(NS, "title");
  title.textContent = name;
  svg.prepend(title);
  for (const [k, v] of Object.entries({ class: "logo", role: "img", "aria-label": name })) svg.setAttribute(k, v);
  return svg;
}
/** Harness `harness`'s mark, put in its place (the mark itself is the box's child: `display: contents`). */
function HarnessMark({ home, harness }: { home: Home; harness: string | null | undefined }) {
  return <span style={{ display: "contents" }} ref={(n) => void n?.replaceChildren(markNode(home, harness))} />;
}

/** An actor's face: its avatar (in its frame: a coordinator agent's in a hexagon); one with none, its harness's mark. */
export function Face({ home, a }: { home: Home; a: Actor }) {
  const src = avatarSrc(a);
  if (!src) return <HarnessMark home={home} harness={a.harness} />;
  return (
    <span className="logo avatar">
      <img src={src} alt="" draggable="false" />
    </span>
  );
}
