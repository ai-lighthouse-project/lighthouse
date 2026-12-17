// What is around Notifications in its frame (frame.ts), on the panel kit's FakeLighthouse as Notifications' own (its
// manifest's capabilities, first party): what the page shows followed, and again after it ends; a notification
// opened, an actor shown, the computer's notification and its click, a word said, the reader's choices, the panel's
// height asked with its margin.
import { act } from "@testing-library/react";
import { FakeLighthouse } from "@lighthouse/kit/testing";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import { afterEach, describe, expect, it, vi } from "vitest";
import { frameHost, heedOf, MARGIN } from "./frame";
import { usePops } from "./Pops";

const fakeOf = () =>
  new FakeLighthouse({
    manifest: {
      name: "notifications",
      label: "Notifications",
      capabilities: { home: true, layout: true, notifications: true, contributions: true },
    },
    firstParty: true,
    instance: {
      app: "notifications",
      label: "Notifications",
      group: "g",
      id: "n000000000000001",
      title: "",
      folder: null,
    },
  });

describe("Notifications in its frame", () => {
  afterEach(() => {
    act(() => usePops.setState({ pops: [] }));
    document.body.replaceChildren();
  });

  it("follows what the page shows, and again a second after it ends", async () => {
    vi.useFakeTimers();
    try {
      const fake = fakeOf();
      const host = frameHost(fake.lighthouse as unknown as LighthouseFirstParty, document.createElement("div"), () =>
        heedOf({}),
      );
      const told: unknown[] = [];
      const stop = host.followShown((s) => told.push(s));
      await vi.advanceTimersByTimeAsync(0);
      expect(told).toEqual([{ tabs: [], shown: [], front: true }]); // (the fake's: what is now first)
      fake.stream("layout.watch").end();
      await vi.advanceTimersByTimeAsync(1000);
      expect(fake.made("layout.watch")).toHaveLength(2);
      stop();
      expect(fake.streams("layout.watch").every((s) => s.closed)).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("opens what it is about, says on the computer and in the page, through the system tier", async () => {
    const fake = fakeOf();
    const host = frameHost(fake.lighthouse as unknown as LighthouseFirstParty, document.createElement("div"), () =>
      heedOf({ actors: false }),
    );
    expect(host.heed()).toEqual({ actors: false, system: true });
    await host.openNotice("g", "i1", "n1");
    await host.showActor("g", "c1");
    expect(fake.made("notify.open")).toEqual([{ group: "g", id: "i1", which: "n1" }]);
    expect(fake.made("layout.show")).toEqual([{ group: "g", item: "c1" }]);
    let clicked = 0;
    host.sayOnComputer("Waiting for you", "A question", "ask\u0000g\u0000c1", () => clicked++);
    await vi.waitFor(() => expect(fake.streams("notify.system")).toHaveLength(1));
    const s = fake.stream("notify.system");
    expect(s.args).toEqual({ title: "Waiting for you", text: "A question", tag: "ask\u0000g\u0000c1" });
    s.push({ event: "clicked" });
    await vi.waitFor(() => expect(clicked).toBe(1));
    expect(s.closed).toBe(true); // (closed on the computer once clicked)
    host.say("That app is closed");
    await vi.waitFor(() => expect(fake.made("notify.say")).toEqual([{ text: "That app is closed" }]));
  });

  it("asks for the pop-ups' height and its margin; none: 0", async () => {
    const fake = fakeOf();
    const host = frameHost(fake.lighthouse as unknown as LighthouseFirstParty, document.createElement("div"), () =>
      heedOf({}),
    );
    host.pops.sized!(130);
    host.pops.sized!(0);
    await vi.waitFor(() => expect(fake.made("ui.compact_height")).toEqual([{ px: 130 + 2 * MARGIN }, { px: 0 }]));
    host.ready!();
    expect(document.body.dataset.ready).toBe("1");
  });
});
