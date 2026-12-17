// The panel's `lighthouse` (the panel kit's, /_lighthouse/lighthouse.js: `await Lighthouse.connect()`), typed as a first party
// panel's (@lighthouse/kit's lighthouse-system.d.ts): what Chat and the pane's other views talk to Lighthouse through -- the
// system tier's calls over the panel's own connection, and `ui` to the page around it. Filled as the panel starts
// (main.tsx), before any part starts; a test fills it with a fake's (core/api/testing.ts: @lighthouse/kit/testing's
// FakeLighthouse).
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";

export type PanelLighthouse = LighthouseFirstParty;
/** (what the views were written against in the page: the same calls, a part of the panel's) */
export type PageLighthouse = PanelLighthouse;

export const lighthouse = {} as PanelLighthouse;
