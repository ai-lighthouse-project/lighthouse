// The page's `galaxia` (core/galaxia/galaxia.ts): the interface a feature ported to it talks to Lighthouse through -- the
// system tier's calls and the public ones that need no instance, as a first party panel has them -- in place of the
// page's own routes it had before (an HTTP client and a stream of its own), so that moving the feature into a frame is a change of transport,
// not a rewrite (DESIGN.md, "The end", step 3). Filled as the page starts (app/start.ts), before any feature starts; a
// test fills it with a fake's (core/galaxia/testing.ts's `fakeGalaxia`: @galaxia/kit/testing's FakeGalaxia).
import type { PageGalaxia } from "../galaxia/galaxia";

export type { PageGalaxia };

export const galaxia = {} as PageGalaxia;
