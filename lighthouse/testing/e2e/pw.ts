// Playwright, as the tests that import these helpers run it -- their own: an app repository's node_modules, or Lighthouse's
// frontend's -- found from where the run is (its working directory, or LIGHTHOUSE_E2E_FROM), not from beside this file: an
// installed Lighthouse keeps it in a Python package, with no node_modules of its own. The one Playwright the runner loaded,
// so `test` and `expect` here are the run's own.
import { createRequire } from "node:module";
import path from "node:path";
import type * as Playwright from "@playwright/test";

const from = process.env.LIGHTHOUSE_E2E_FROM || process.cwd();
const pw = createRequire(path.join(from, "package.json"))(
  "@playwright/test",
) as typeof Playwright;

export const test = pw.test;
export const expect = pw.expect;
export type {
  Frame,
  FrameLocator,
  Locator,
  Page,
  WebSocketRoute,
} from "@playwright/test";
