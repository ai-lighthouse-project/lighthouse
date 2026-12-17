// (step 36) A conversation's earlier turns held by their messages alone (a first read's: what each did counted, read
// once asked for): one opened says it loads -- how far the read has come -- and asks for itself; a link into one waits
// for its read, never landing on its place before.
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { backendAnswers, fakeLighthouse } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { showTurn } from "./pull";
import { AT, showEveryKind, testPage, turn, withTurns } from "./testing";

const NOW = AT + 3600;
const turns = (n: number) => Array.from({ length: n }, (_, i) => turn(i));

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  showEveryKind();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("an earlier turn held by its message alone", () => {
  it("opens an earlier turn held by its message alone (step 36): says it loads, asks for it, says how far the read is", async () => {
    const asked: Record<string, unknown>[] = [];
    backendAnswers(fakeLighthouse(), {
      view: (_channel, q) => {
        asked.push(q);
        return { turns: [], turns_from: q.from };
      },
    });
    const all = turns(6).map((t, i) => (i < 3 ? { ...t, replies: [], bare: true, calls: 4, replied: true } : t));
    const { page } = testPage(all);
    const node = page.draw();
    expect(node.querySelector("#fl-turn-2")!.className).toBe("fl-turn folded"); // folded: nothing read
    expect(asked).toEqual([]);
    act(() => node.querySelector<HTMLElement>("#fl-turn-2 .fl-files-btn")!.click()); // opened (with its files)
    expect(node.querySelector("#fl-turn-2 .fl-reading")!.textContent).toBe("Loading this turn…");
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(asked).toEqual([expect.objectContaining({ from: 2, to: 3 })]); // it and the turns after it, read
    page.draw({ view: { ...page.feed.view!, reading: { from: 0, done: 16, total: 40 } } });
    expect(node.querySelector("#fl-turn-2 .fl-reading")!.textContent).toBe(
      "Loading this turn… 40 turns to read, 16 read",
    );
    page.draw(withTurns(turns(6))); // read: drawn whole
    expect(node.querySelector("#fl-turn-2 .fl-reading")).toBeNull();
  });

  it("goes to an earlier turn held by its message alone once it is read, never to its place before (pull.ts's showTurn)", async () => {
    const asked: Record<string, unknown>[] = [];
    backendAnswers(fakeLighthouse(), {
      view: (_channel, q) => {
        asked.push(q);
        return { turns: [], turns_from: q.from };
      },
    });
    const all = turns(6).map((t, i) => (i < 3 ? { ...t, replies: [], bare: true, calls: 4, replied: true } : t));
    const { page } = testPage(all);
    page.draw();
    let landed: HTMLElement | null | undefined;
    const going = showTurn(page.feed.key, 2).then((x) => (landed = x));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(asked).toEqual([expect.objectContaining({ from: 2, to: 3 })]);
    expect(landed).toBeUndefined(); // (not while it is read)
    page.draw(withTurns(turns(6))); // read: its view has it whole
    await act(async () => {
      await going;
    });
    expect(landed!.id).toBe("fl-turn-2");
    expect(landed!.querySelector(".fl-reading")).toBeNull();
  });
});
