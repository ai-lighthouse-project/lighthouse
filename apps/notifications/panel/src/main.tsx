// Notifications' panel (apps/notifications; DESIGN.md, "The end": Lighthouse's first party apps, step 6), in the screen's
// corner: connected first (the panel kit's `lighthouse`, /_lighthouse/lighthouse.js: bound to its one instance), the page's
// theme followed (ui.theme), the reader's choices read and followed (its [[settings]]), then what wants the reader
// followed and said (notify.ts), with what is around it in a frame (frame.ts).
import "@lighthouse/tokens/theme.css";
import "./notify.css";
import type { LighthouseGlobal } from "@lighthouse/kit/lighthouse";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import { frameHost, heedOf } from "./frame";
import { startNotify } from "./notify";

declare global {
  interface Window {
    Lighthouse?: LighthouseGlobal;
  }
}

async function boot(): Promise<void> {
  const g = (await window.Lighthouse!.connect()) as unknown as LighthouseFirstParty;
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  // the reader's choices as they come (before the second home: nothing is said of the first)
  let heed = heedOf({});
  void g.settings.get().then(
    (s) => void (heed = heedOf(s)),
    () => {},
  );
  g.settings.onChange((s) => void (heed = heedOf(s)));
  startNotify(frameHost(g, document.getElementById("pops")!, () => heed));
}

void boot().catch((e: unknown) => console.error(`Notifications could not start: ${(e as Error).message || e}`));
