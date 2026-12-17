// What is around Notifications in its frame (notify.ts's NotifyHost), through the panel's `lighthouse`: what the page
// shows (layout.watch, followed again a second after it ends), a notification opened (notify.open), an actor shown
// (layout.show), the computer's notification (notify.system), a word in the page (notify.say), the reader's choices
// (its [[settings]]: actors, system), and the pop-ups drawn here -- the panel as tall as they are, and a margin
// (ui.compact_height; 0: none, the corner out of sight).
import { createRoot } from "react-dom/client";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import type { Heed, NotifyLighthouse, NotifyHost } from "./notify";
import type { Shown } from "./types";

/** The margin around the pop-ups, inside the panel: room for their shadows (notify.css's body padding). */
export const MARGIN = 12;
/** How long after a stream of the page's ends it is followed again. */
const AGAIN_MS = 1000;

/** The reader's choices, from the app's settings: on unless set off. */
export const heedOf = (s: Record<string, unknown>): Heed => ({
  actors: s.actors !== false,
  system: s.system !== false,
});

/** What the page around the frame does for Notifications, through the panel's `lighthouse`. */
export function frameHost(g: LighthouseFirstParty, box: HTMLElement, heed: () => Heed): NotifyHost {
  const root = createRoot(box);
  return {
    lighthouse: g as unknown as NotifyLighthouse,
    origin: g.origin,
    followShown(fn) {
      let stopped = false,
        s: { close(): void } | null = null;
      const open = () => {
        if (stopped) return;
        const now = g.system.layout.watch((item) => fn(item as unknown as Shown));
        s = now;
        void now.done.then(() => !stopped && setTimeout(open, AGAIN_MS));
      };
      open();
      return () => {
        stopped = true;
        s?.close();
      };
    },
    heed,
    openNotice: (group, id, which) => g.system.notify.open(group, id, which),
    showActor: (group, channel) => g.system.layout.show(group, channel),
    sayOnComputer(title, body, tag, clicked) {
      const s = g.system.notify.system(title, { text: body, tag }, (item) => {
        if (item.event !== "clicked") return;
        s.close(); // (the computer's notification closed: it was clicked)
        clicked();
      });
      void s.done; // (refused without the reader's leave: none said)
    },
    say: (text) => void g.system.notify.say(text).catch(() => {}),
    pops: {
      box,
      render: (el) => root.render(el),
      sized: (px) => void g.ui.compactHeight(px ? px + 2 * MARGIN : 0).catch(() => {}),
    },
    ready() {
      document.body.dataset.readyAt = String(performance.timeOrigin + performance.now());
      document.body.dataset.ready = "1";
    },
  };
}
