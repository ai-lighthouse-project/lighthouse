// The colours the platform gives a panel (@lighthouse/tokens' PANEL_COLOURS: kit.css's, and what the page hands it as its
// theme changes) are its own, light and dark. (That a panel reads none it is not given -- one left out falls back to the
// panel's light value, and stays light in the dark theme -- is each panel's own tests': Lighthouse comes with no app, and
// lighthouse-fileedit checks its panel's against kit.css.)
import { DARK, declared, LIGHT, PANEL_COLOURS, PANEL_DARK } from "@lighthouse/tokens";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { kitCss } from "../build.mjs";

const ROOT = path.resolve(import.meta.dirname, "../../../..");
const THEME = "frontend/packages/tokens/theme.css";
const read = (f: string) => readFileSync(path.join(ROOT, f), "utf8");

// The kit's colours (kit.css, as build.mjs makes it: linked before each panel's own stylesheets): each one given, light
// and dark, as the platform has it -- so a panel reads var(--ink) with no fallback, and is drawn right before the host's
// colours come.
describe("the kit's colours", () => {
  const base = read(THEME);
  const kit = kitCss();
  const light = declared(base, LIGHT),
    dark = declared(base, DARK);

  it("are the platform's, light and dark, every one the host gives a panel", () => {
    const kitLight = declared(kit, LIGHT),
      kitDark = declared(kit, PANEL_DARK);
    for (const v of PANEL_COLOURS) {
      expect(kitLight.get(v), v).toBe(light.get(v));
      expect(kitDark.get(v), v).toBe(dark.get(v)); // (one the dark theme leaves as it is: in neither)
    }
    expect([...kitLight.keys()].sort()).toEqual(PANEL_COLOURS.filter((v) => light.has(v)).sort());
  });
});
