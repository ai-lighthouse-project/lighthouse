// The panel's `galaxia` (the panel kit's, /_galaxia/galaxia.js: `await Galaxia.connect()`), typed as a first party
// panel's (@galaxia/kit's galaxia-system.d.ts): what Chat and the pane's other views talk to Lighthouse through -- the
// system tier's calls over the panel's own connection, and `ui` to the page around it. Filled as the panel starts
// (main.tsx), before any part starts; a test fills it with a fake's (core/api/testing.ts: @galaxia/kit/testing's
// FakeGalaxia).
import type { GalaxiaFirstParty } from "@galaxia/kit/galaxia-system";

export type PanelGalaxia = GalaxiaFirstParty;
/** (what the views were written against in the page: the same calls, a part of the panel's) */
export type PageGalaxia = PanelGalaxia;

export const galaxia = {} as PanelGalaxia;
