import { describe, expect, it, vi } from "vitest";
import { key } from "@lighthouse/ui/home/keys";

// the page's layout.watch, as the test tells it
let tell: (item: unknown) => void = () => {};
vi.mock("./features", () => ({
  lighthouse: {
    system: {
      layout: {
        watch: (fn: (item: unknown) => void) => {
          tell = fn;
          return { done: new Promise(() => {}) };
        },
      },
    },
  },
}));

import { appSelected, followShown, pressed, selectedTask } from "./shown";

const appShown = { shown: [{ group: "g", item: "app:n1", focus: true }], task: null, front: true };

describe("a row pressed is marked at once, till the page has answered it", () => {
  const draw = vi.fn();
  followShown(draw);

  it("keeps it over what the page says before its answer -- its word on a row pressed just before", () => {
    tell(appShown);
    expect(appSelected()).toBe("n1");
    const answered = pressed("g", "t5");
    expect(selectedTask()).toBe(key("g", "t5"));
    expect(appSelected()).toBeNull();
    tell({ ...appShown, front: false }); // (the app's panel come into focus: the page's word, from before the press)
    expect(selectedTask()).toBe(key("g", "t5"));
    expect(appSelected()).toBeNull();
    draw.mockClear();
    answered(); // the page answered, never having shown it (a refusal): what it says it shows, again
    expect(draw).toHaveBeenCalledOnce();
    expect(selectedTask()).toBeNull();
    expect(appSelected()).toBe("n1");
  });

  it("takes what the page says once it has answered; a press answered after a later one's changes nothing", () => {
    const first = pressed("g", "t5");
    const second = pressed("g", "t6");
    tell({ shown: [{ group: "g", item: "t6", focus: true }], task: { group: "g", item: "t6" } });
    first();
    expect(selectedTask()).toBe(key("g", "t6"));
    second();
    tell({ shown: [], task: null }); // (shown, then closed on the page)
    expect(selectedTask()).toBeNull();
  });
});
