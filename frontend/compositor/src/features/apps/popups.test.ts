// Where an app's popup goes (popups.ts's placePopup): below its anchor, or above it where that has more room and below
// too little -- or as asked the other way round -- as wide as asked within the window, as tall as its page within what
// was asked and the room on its side; and what a panel may ask (popupAsk).
import { describe, expect, it } from "vitest";
import { appListedOf } from "../../core/lighthouse/testing";
import { GAP, HEIGHT, MARGIN, placePopup, popupAsk, WIDTH } from "./popups";

const view = { w: 1300, h: 900 };
const ask = { place: "below" as const, width: [240, 360] as [number, number], height: [48, 420] as [number, number] };

describe("a popup placed", () => {
  it("goes below its anchor, at its left, as wide as the most asked, as tall as its page", () => {
    const at = placePopup({ x: 100, y: 100, w: 200, h: 30 }, view, ask, 150);
    expect(at).toEqual({ side: "below", x: 100, y: 130 + GAP, w: 360, h: 150 });
  });

  it("goes above where below has too little room and above more; as asked, above, unless the same", () => {
    const low = { x: 100, y: 800, w: 200, h: 30 };
    expect(placePopup(low, view, ask, 200)).toMatchObject({ side: "above", y: 800 - GAP - 200, h: 200 });
    const high = { x: 100, y: 40, w: 200, h: 30 };
    expect(placePopup(high, view, { ...ask, place: "above" }, 200)).toMatchObject({ side: "below", y: 70 + GAP });
    expect(placePopup({ ...low, y: 500 }, view, { ...ask, place: "above" }, 200)).toMatchObject({ side: "above" });
  });

  it("is as tall as its page within the range asked and the room on its side; none said yet, the most", () => {
    const a = { x: 100, y: 100, w: 200, h: 30 };
    expect(placePopup(a, view, ask, 10).h).toBe(48);
    expect(placePopup(a, view, ask, 900).h).toBe(420);
    expect(placePopup(a, view, ask, null).h).toBe(420);
    const tight = { x: 100, y: 280, w: 200, h: 30 }; // in 600: 280 - 6 - 8 above, 600 - 310 - 6 - 8 below
    expect(placePopup(tight, { w: 1300, h: 600 }, ask, 600)).toMatchObject({
      side: "below",
      h: 600 - 310 - GAP - MARGIN,
    });
  });

  it("stays in the window: at its anchor's left, moved in from the right edge, never wider than the window", () => {
    expect(placePopup({ x: 1200, y: 100, w: 50, h: 30 }, view, ask, 100).x).toBe(1300 - MARGIN - 360);
    expect(placePopup({ x: -40, y: 100, w: 50, h: 30 }, view, ask, 100).x).toBe(MARGIN);
    expect(placePopup({ x: 0, y: 100, w: 50, h: 30 }, { w: 300, h: 900 }, ask, 100)).toMatchObject({
      x: MARGIN,
      w: 300 - 2 * MARGIN,
    });
  });
});

describe("what a panel may ask", () => {
  const app = appListedOf("notepad", { label: "Notepad", popups: ["notes"] });

  it("one of its manifest's popups, its ranges a number or [least, most], the defaults otherwise", () => {
    expect(popupAsk(app, { name: "notes" })).toEqual({
      name: "notes",
      anchor: null,
      place: "below",
      width: WIDTH,
      height: HEIGHT,
      hover: false,
    });
    expect(
      popupAsk(app, {
        name: "notes",
        anchor: { x: 1, y: 2, w: 3, h: 4 },
        width: 300,
        height: [400, 100],
        place: "above",
        close: "hover",
      }),
    ).toEqual({
      name: "notes",
      anchor: { x: 1, y: 2, w: 3, h: 4 },
      place: "above",
      width: [300, 300],
      height: [100, 400],
      hover: true,
    });
  });

  it("refuses what it can't be, saying why", () => {
    expect(() => popupAsk(app, { name: "card" })).toThrow(
      /Notepad has no popup "card" \(its manifest's \[panel\] popups: notes\)/,
    );
    expect(() => popupAsk(appListedOf("shelf"), { name: "x" })).toThrow(/says no popups/);
    expect(() => popupAsk(app, { name: "notes", place: "left" })).toThrow(/"below" or "above"/);
    expect(() => popupAsk(app, { name: "notes", close: "never" })).toThrow(/"press" or "hover"/);
    expect(() => popupAsk(app, { name: "notes", width: "wide" })).toThrow(/a number, or \[least, most\]/);
  });
});
