// The panel's `lighthouse` (the panel kit's, /_lighthouse/lighthouse.js: `Lighthouse.connect()`), a first party app's -- its
// system tier's calls among it (`lighthouse.system`: config, manage_apps, notifications, organize, layout; and the public
// machines.list, `machines`) -- held here
// for every part of the panel, filled once it has connected (main.tsx), or by a test with a fake's
// (@lighthouse/kit/testing's FakeLighthouse: `setLighthouse`).
import type { LighthouseGlobal } from "@lighthouse/kit/lighthouse";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";

declare global {
  interface Window {
    Lighthouse?: LighthouseGlobal;
    /** What the page's head asked as the panel's own script still loaded (index.html): its connection, and ag's
     * settings read over it. */
    settingsEarly?: { lighthouse: Promise<unknown>; config: Promise<unknown> };
  }
}

export type PanelLighthouse = LighthouseFirstParty;

let held: PanelLighthouse | null = null;

/** The panel's `lighthouse`, once it has connected. */
export function lighthouse(): PanelLighthouse {
  if (!held) throw new Error("Settings: not connected to Lighthouse yet");
  return held;
}

/** `g` the panel's `lighthouse` from now on (main.tsx, as it connects; a test, a fake's). */
export function setLighthouse(g: PanelLighthouse): void {
  held = g;
}
