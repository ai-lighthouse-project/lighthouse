// The Sidebar's panel: the list of actors, or the rail, in the side slot (apps/sidebar; DESIGN.md, "The end", step 11).
// Connected first (the panel kit's `lighthouse`, /_lighthouse/lighthouse.js: the side slot's instance, the home's own -- asked by
// the panel's head, index.html, with the home, as this script loads), the list's modules handed what they take of what
// is around them (frame/page.ts), what the page shows, the apps found and what they add to rows followed, then the home
// (the head's stream adopted), the list drawn as each comes -- a press down on it, once the press is over
// (list/pressed.ts); the page's theme and shape followed.
import "@lighthouse/ui/old-keys"; // first: the keys this browser kept under the old name moved, before any is read
import "./styles";
import type { LighthouseGlobal } from "@lighthouse/kit/lighthouse";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import type { EarlyWatch, HomeFollow } from "@lighthouse/kit/home";
import { startClocks } from "@lighthouse/ui/clocks";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { setAvatarOrigin } from "@lighthouse/ui/stage/model";
import { onApps, readApps } from "./frame/apps";
import { contributions, followContributions, setLighthouse } from "./frame/features";
import { followTheHome } from "./frame/home";
import { framePage } from "./frame/page";
import { followedFolders, followShown, shown } from "./frame/shown";
import { setListPage, type PageHome } from "./list/link";
import { renderAgents, start as startList } from "./list/list";
import { start as startCarry } from "./list/carry";
import { start as startDrag } from "./list/drag";
import { openFollowed } from "./list/group-moves";
import { start as startModes } from "./list/modes";
import { start as startPressed, whenUnpressed } from "./list/pressed";
import { loadRail } from "./list/modes-mount";
import { markSeen, start as startSeen, takeHome } from "./list/seen";
import { Mounts } from "./page/mounts";
import { state } from "./page/state";

declare global {
  interface Window {
    Lighthouse?: LighthouseGlobal;
    /** What the panel's head asked as this script loaded (index.html): its connection, and the home (once connected). */
    sidebarEarly?: { lighthouse: Promise<unknown>; home: EarlyWatch | null };
    /** This page a popup's, in a snapshot's frame (src/snapshot.ts). */
    sidebarPopup?: boolean;
  }
}

// the panel's one React root: what the list draws into its nodes, each a portal of it (page/mounts.tsx)
const app = document.getElementById("app")!;
/** A popup's page (`?popup=1`; in a snapshot, the frame it says: src/snapshot.ts): the hover card or a menu, its own
 * chunk (popup/boot.ts) -- not the list's. */
const popupPage = new URLSearchParams(location.search).get("popup") === "1" || window.sidebarPopup === true;
if (!popupPage) flushSync(() => createRoot(app).render(<Mounts />));

async function boot(): Promise<void> {
  const early = window.sidebarEarly;
  const g = (await (early?.lighthouse ?? window.Lighthouse!.connect())) as unknown as LighthouseFirstParty;
  setLighthouse(g);
  setAvatarOrigin((g as unknown as { origin?: string }).origin || "");
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  // what comes from elsewhere drawn -- a press down on the list, once it is over (list/pressed.ts)
  const draw = () =>
    whenUnpressed("draw", () => {
      if (state.home) renderAgents();
    });
  let home: HomeFollow<PageHome> | null = null;
  setListPage(framePage(draw, () => home?.again()));
  startPressed(); // (first: a press down known before what follows it is asked)
  startSeen();
  startList();
  startDrag();
  startCarry();
  startModes();
  startClocks();
  followShown(() => {
    state.selected = shown.own ? [shown.own.group, shown.own.item] : null;
    if (state.home) followedFolders(openFollowed); // (else once the home comes)
    markSeen();
    draw();
  });
  onApps(draw);
  void readApps();
  followContributions();
  contributions.onChange(draw);
  // the home last: the head's may have come already, while this script loaded (on a loaded machine, often), and is
  // then taken at once, here -- by a list that has what it reads (its page above) and has started, as one that comes
  // later is. (Taken before, it threw on the page not yet set, and drew nothing till the home next changed.)
  let drawn = false;
  home = followTheHome(
    (h) =>
      whenUnpressed("home", () => {
        try {
          takeHome(h);
          followedFolders(openFollowed);
          renderAgents();
        } catch (e) {
          console.error("the Sidebar's list:", e); // (what follows the home goes on: the next home draws it again)
        }
        if (!drawn) {
          drawn = true;
          setTimeout(() => void loadRail().catch(() => {}), 50); // (the first draw done)
        }
      }),
    early?.home,
  );
}

void (
  popupPage
    ? import("./popup/boot").then((m) => m.bootPopup(window.sidebarEarly?.lighthouse ?? window.Lighthouse!.connect()))
    : boot()
).catch((e: unknown) => {
  document.body.textContent = `The Sidebar could not start: ${(e as Error).message || e}`;
  console.error(e);
});
