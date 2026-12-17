// Whether this browser reaches the apps (reach.tsx), issue 2's way round: the apps' own origins refused, the page's
// port answering for each (p<its port>.localhost) -- chosen and the page loaded again only once the choice and the
// tab's mark are kept; where the browser keeps neither (storage off, full), nothing loaded again, the notice said
// instead (never a page loaded again and again); chosen once per tab at most; and back on their own ports when the
// page's port stops answering for them.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const held = vi.fn(() => ({ release: vi.fn() }));
vi.mock("../../core/ui/FrameHost", () => ({ hold: (...a: unknown[]) => held(...(a as [])), PAGE: null }));
import { page, watchReach } from "./reach";
import { throughOrigin } from "./through-page";

const WORD = "this-lighthouse";
const OWN = ["http://127.0.0.1:40439", "http://127.0.0.1:38779"];
const KEY = "lighthouse.apps-through-page";
const CHOSEN = "lighthouse.apps-through-page-chosen";

/** fetch answering WHOSE: the page's own origin, and the origins `answer` says answer, with this Lighthouse's word. */
function served(answer: (origin: string) => boolean) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      const origin = url.startsWith("/") ? "" : new URL(url).origin;
      if (origin && !answer(origin)) throw new TypeError("Failed to fetch");
      return new Response(JSON.stringify({ lighthouse: WORD }), { status: 200 });
    }),
  );
}
const isThrough = (o: string) => /^http:\/\/p\d+\.localhost/.test(o);

let reload: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  reload = vi.spyOn(page, "reload").mockImplementation(() => {});
  held.mockClear();
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});

describe("the apps through the page's port (issue 2)", () => {
  it("their own ports refused, the page's answering: chosen, kept, the page loaded again once -- nothing said", async () => {
    served(isThrough);
    await watchReach(() => OWN);
    expect(reload).toHaveBeenCalledOnce();
    expect([localStorage.getItem(KEY), sessionStorage.getItem(CHOSEN)]).toEqual(["1", "1"]);
    expect(held).not.toHaveBeenCalled();
  });

  it("the choice not kept (the browser keeps nothing for the page): never loaded again, the notice said", async () => {
    served(isThrough);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    await watchReach(() => OWN);
    expect(reload).not.toHaveBeenCalled();
    expect(held).toHaveBeenCalledOnce();
  });

  it("the tab's mark kept but not the choice (localStorage alone refusing it): never loaded again, the notice said", async () => {
    served(isThrough);
    const set = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, k: string, v: string) {
      if (this === localStorage) throw new DOMException("full", "QuotaExceededError");
      return set.call(this, k, v);
    });
    await watchReach(() => OWN);
    expect(sessionStorage.getItem(CHOSEN)).toBe("1");
    expect(reload).not.toHaveBeenCalled();
    expect(held).toHaveBeenCalledOnce();
  });

  it("chosen once in this tab already: not chosen again, the notice said", async () => {
    served(isThrough);
    sessionStorage.setItem(CHOSEN, "1");
    await watchReach(() => OWN);
    expect(reload).not.toHaveBeenCalled();
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(held).toHaveBeenCalledOnce();
  });

  it("framed through the page's port, that way gone, their own ports answering: back on them, loaded again once", async () => {
    localStorage.setItem(KEY, "1");
    served((o) => !isThrough(o));
    await watchReach(() => OWN.map(throughOrigin));
    expect(reload).toHaveBeenCalledOnce();
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("every app reached as it is framed: nothing done", async () => {
    served(() => true);
    await watchReach(() => OWN);
    expect(reload).not.toHaveBeenCalled();
    expect(held).not.toHaveBeenCalled();
  });
});
