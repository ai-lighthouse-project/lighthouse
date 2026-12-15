// The panel's `galaxia` (the panel kit's, /_galaxia/galaxia.js: `Galaxia.connect()`), a first party app's -- its
// system tier's calls among it (`galaxia.system`: config, manage_apps, notifications, organize, layout; and the public
// machines.list, `machines`) -- held here
// for every part of the panel, filled once it has connected (main.tsx), or by a test with a fake's
// (@galaxia/kit/testing's FakeGalaxia: `setGalaxia`).
import type { GalaxiaGlobal } from "@galaxia/kit/galaxia";
import type { GalaxiaFirstParty } from "@galaxia/kit/galaxia-system";

declare global {
  interface Window {
    Galaxia?: GalaxiaGlobal;
    /** What the page's head asked as the panel's own script still loaded (index.html): its connection, and ag's
     * settings read over it. */
    settingsEarly?: { galaxia: Promise<unknown>; config: Promise<unknown> };
  }
}

export type PanelGalaxia = GalaxiaFirstParty;

let held: PanelGalaxia | null = null;

/** The panel's `galaxia`, once it has connected. */
export function galaxia(): PanelGalaxia {
  if (!held) throw new Error("Settings: not connected to Lighthouse yet");
  return held;
}

/** `g` the panel's `galaxia` from now on (main.tsx, as it connects; a test, a fake's). */
export function setGalaxia(g: PanelGalaxia): void {
  held = g;
}
