// (step 36's (B)) A long latest turn as the view sends it: the replies of its far part -- read as outlines, their words
// not read -- one `outlined` reply in their place, saying what each is and how many (@lighthouse/turns' outline.ts). The
// panel counts and folds them as the steps they stand for, behind the turn's + (view.ts's `unfold`), never drawing one:
// a fold of them opened, or "Expand all", reads the turn whole first, "Loading this turn…" in their place meanwhile.
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeLighthouse, replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { forgetEarlier } from "./earlier";
import { foldsOf } from "./store";
import { AT, showEveryKind, testPage, turn } from "./testing";
import type { Reply } from "./types";
import { isOutlined, unfold } from "./view";

const NOW = AT + 3600;
const update = (text: string) => replyOf({ kind: "text", text, message_type: "progress_update" });
const plain = (text: string) => replyOf({ kind: "text", text });
/** What the view sends for a run of `n` progress updates and `k` thoughts read as outlines. */
const outlined = (n: number, k: number): Reply =>
  ({
    kind: "outlined",
    after: 0,
    n: n + k,
    steps: [
      [{ kind: "text", message_type: "progress_update" }, n],
      [{ kind: "thinking" }, k],
    ],
  }) as unknown as Reply;

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  showEveryKind();
  forgetEarlier();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("a turn's replies sent outlined", () => {
  it("are put back as the steps they stand for, each its kind alone, at the place of the run", () => {
    const t = turn(0, { replies: [update("first"), outlined(3, 2), plain("Done.")] });
    const got = unfold(t);
    expect(got.replies!.map((r) => [r.kind, (r as { outline?: boolean }).outline ?? false])).toEqual([
      ["text", false],
      ["text", true],
      ["text", true],
      ["text", true],
      ["thinking", true],
      ["thinking", true],
      ["text", false],
    ]);
    expect(isOutlined(got)).toBe(true);
    expect(unfold(t)).toBe(got); // (the same each draw)
    expect(unfold(turn(1, { replies: [plain("a")] })).replies!.length).toBe(1);
  });

  it("are counted behind the turn's +, never drawn, and read whole once it is opened", async () => {
    const fake = fakeLighthouse();
    const asked: unknown[] = [];
    fake.answers.request = (args: Record<string, unknown>) => {
      asked.push([args.path, (args.options as { query?: unknown } | undefined)?.query]);
      return new Promise(() => {}); // (the read under way: its turn not come yet)
    };
    const replies = [update("u0"), outlined(4, 2), update("u7"), update("u8"), plain("Done.")];
    const { page } = testPage([turn(0, { replies })]);
    const node = page.draw();
    // the turn's end shown as ever: its reply whole, the latest two before it; the rest behind its + -- the outlined six
    // among them, counted as the messages and thoughts they are
    expect(node.querySelector("#fl-turn-0 .fl-more")!.textContent).toBe("+7 other messages");
    expect(node.querySelector("#fl-turn-0 .fl-reading")).toBeNull();
    expect(asked).toEqual([]);
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    // opened: the first drawn, the outlined ones one line saying the turn is read, and the turn asked for whole
    expect([...node.querySelectorAll("#fl-turn-0 .fl-reading")].map((x) => x.textContent)).toEqual([
      "Loading this turn…",
    ]);
    expect(node.querySelector("#fl-r-0-0")).not.toBeNull();
    expect(node.querySelector("#fl-r-0-1")).toBeNull();
    await vi.waitFor(() => expect(asked.length).toBe(1));
    const [path, query] = asked[0] as [string, Record<string, unknown>];
    expect(path).toBe(`chat/${page.feed.key.split("\0")[1]}`);
    expect([query.from, query.to]).toEqual([0, 1]);
  });

  it("are read whole under Expand all", async () => {
    const fake = fakeLighthouse();
    const asked: unknown[] = [];
    fake.answers.request = (args: Record<string, unknown>) => {
      asked.push(args.path);
      return new Promise(() => {});
    };
    const { page } = testPage([turn(0, { replies: [outlined(5, 0), update("u6"), plain("Done.")] })]);
    const node = page.draw();
    expect(asked).toEqual([]);
    act(() => foldsOf(page.feed.key).getState().expandAll());
    expect(node.querySelector("#fl-turn-0 .fl-reading")!.textContent).toBe("Loading this turn…");
    await vi.waitFor(() => expect(asked).toEqual([`chat/${page.feed.key.split("\0")[1]}`]));
  });
});
