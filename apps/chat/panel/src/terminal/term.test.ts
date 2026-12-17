// A session's terminal (term.ts) over the page's `lighthouse` -- the system tier's agents.terminal, agents.type and
// agents.resize, as a first party panel makes them -- played by a fake Lighthouse (@lighthouse/kit/testing): opened at its
// fitted size and followed, what is kept drawn anew where it starts over, what is typed sent as typed in order, resized
// as its xterm is, its end said, and listened to again once the page's connection comes back. xterm.js is the page's
// vendored script: a stand-in here, keeping what it was told.
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { failure } from "@lighthouse/protocol";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeLighthouse } from "../core/api/testing";
import { shell } from "../core/features";
import type { PageActor } from "../core/page/types";
import { AGAIN_MS, termFor, termListen, termOpen, termsKept, type Term } from "./term";

/** xterm.js, as far as the page uses it: what it was written and told, and what it says it was typed and resized. */
class StandIn {
  cols = 80;
  rows = 24;
  options: { theme: unknown } = { theme: null };
  written = "";
  resets = 0;
  typed: (d: string) => void = () => {};
  resized: (s: { cols: number; rows: number }) => void = () => {};
  open() {}
  focus() {}
  dispose() {}
  loadAddon() {}
  reset() {
    this.resets++;
    this.written = "";
  }
  write(d: Uint8Array | string) {
    this.written += typeof d === "string" ? d : new TextDecoder().decode(d);
  }
  onData(f: (d: string) => void) {
    this.typed = f;
  }
  onResize(f: (s: { cols: number; rows: number }) => void) {
    this.resized = f;
  }
}
const xtermOf = (t: Term) => t.xterm as unknown as StandIn;

const tick = () => new Promise((r) => setTimeout(r, 0));
/** agents.type's calls made: each its channel and its bytes. */
const typed = () => fake.made("agents.type").map((a) => [a.channel, [...(a.data as Uint8Array)]]);
let fake: FakeLighthouse;
/** The actors the panes show, by channel: their session, as the home has it. */
let actors: Record<string, PageActor>;
const refresh = vi.fn(async () => {});
const running = (channel: string) =>
  (actors[channel] = { channel, session: { session_id: channel, terminal: true } } as unknown as PageActor);

beforeEach(() => {
  fake = fakeLighthouse();
  actors = {};
  refresh.mockClear();
  Object.assign(window, {
    Terminal: StandIn,
    FitAddon: {
      FitAddon: class {
        fit() {}
        proposeDimensions() {
          return { cols: 100, rows: 30 };
        }
      },
    },
  });
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
    },
  );
  Object.assign(shell, {
    paneWith: (c: string | null) => (c ? { c, g: "g" } : null),
    paneInfo: (p: { c: string } | null) => (p ? actors[p.c] || { channel: p.c } : null),
    render: refresh, // (the frame drawn again: the page's data read again, it was)
  });
});
afterEach(() => {
  termsKept([]);
  vi.useRealTimers();
});

describe("the terminal over the page's lighthouse", () => {
  it("is opened at its fitted size and followed, what is kept drawn anew", async () => {
    const t = termFor("c1");
    const opened = termOpen({ channel: "c1", harness: "claude" });
    await tick();
    expect(fake.stream("agents.terminal").args).toEqual({
      channel: "c1",
      cols: 100,
      rows: 30,
      open: true,
      fullscreen: true,
      group: "g", // not started here: by its group
    });
    fake.push("agents.terminal", { data: new TextEncoder().encode("ready ❯"), at: 9, reset: true });
    await opened;
    expect(xtermOf(t).resets).toBe(1);
    expect(xtermOf(t).written).toBe("ready ❯");
    expect(refresh).toHaveBeenCalled();
    fake.push("agents.terminal", { data: new TextEncoder().encode("!"), at: 10, reset: false });
    expect(xtermOf(t).written).toBe("ready ❯!");
    expect(fake.refused).toEqual([]);
  });

  it("types what is typed as UTF-8, a call at a time, what comes meanwhile together in the next", async () => {
    running("c1");
    const t = termFor("c1");
    let answer: () => void = () => {};
    fake.answers["agents.type"] = () => new Promise<void>((r) => (answer = r));
    xtermOf(t).typed("é");
    await tick();
    xtermOf(t).typed("a");
    xtermOf(t).typed("b");
    expect(typed()).toEqual([["c1", [0xc3, 0xa9]]]);
    answer();
    await tick();
    expect(typed()).toEqual([
      ["c1", [0xc3, 0xa9]],
      ["c1", [0x61, 0x62]], // "ab": one call
    ]);
    delete actors.c1; // not running: nothing goes
    xtermOf(t).typed("x");
    await tick();
    expect(fake.made("agents.type")).toHaveLength(2);
  });

  it("is resized as its xterm is, while it runs, and followed at its size once drawn", async () => {
    running("c1");
    const t = termFor("c1");
    termListen("c1");
    expect(fake.stream("agents.terminal").args).toEqual({ channel: "c1", cols: 0, rows: 0 }); // not drawn: as it is
    xtermOf(t).resized({ cols: 90, rows: 20 });
    expect(fake.made("agents.resize")).toEqual([{ channel: "c1", cols: 90, rows: 20 }]);
  });

  it("says its end, once", async () => {
    running("c1");
    const t = termFor("c1");
    termListen("c1");
    await tick();
    fake.push("agents.terminal", { data: new TextEncoder().encode("bye"), at: 3, reset: true });
    fake.push("agents.terminal", { exit: 0 });
    expect(t.exited).toBe(0);
    expect(xtermOf(t).written).toContain("[the session's process ended]");
    expect(t.es).toBeNull();
    expect(fake.streams("agents.terminal")[0].closed).toBe(true);
    expect(refresh).toHaveBeenCalled();
  });

  it("is listened to again once the page's connection is back, from all that is kept", async () => {
    vi.useFakeTimers();
    running("c1");
    const t = termFor("c1");
    t.opened = true; // drawn: followed at its size
    termListen("c1");
    await vi.advanceTimersByTimeAsync(0);
    fake.push("agents.terminal", { data: new TextEncoder().encode("one"), at: 3, reset: true });
    fake.drop(); // the platform restarted
    await vi.advanceTimersByTimeAsync(0);
    expect(t.es).toBeNull();
    fake.reopen();
    await vi.advanceTimersByTimeAsync(AGAIN_MS);
    expect(fake.streams("agents.terminal")).toHaveLength(2);
    expect(fake.stream("agents.terminal").args).toEqual({ channel: "c1", cols: 80, rows: 24 });
    fake.push("agents.terminal", { data: new TextEncoder().encode("one two"), at: 7, reset: true });
    expect(xtermOf(t).written).toBe("one two"); // drawn anew, not after what it had
    expect(xtermOf(t).resets).toBe(2);
  });

  it("says why it did not open", async () => {
    fake.onStream("agents.terminal", (s) => s.end(failure("invalid", "c1: no such folder")));
    const t = termFor("c1");
    await termOpen({ channel: "c1", harness: "claude", session: { session_id: "c1" } } as never);
    expect(t.error).toBe("c1: no such folder");
    expect(fake.stream.bind(fake, "agents.terminal")).toThrow(); // none open
    expect(fake.streams("agents.terminal")[0].args).not.toHaveProperty("group"); // started here: its session's
  });
});
