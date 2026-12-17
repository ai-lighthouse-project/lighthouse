// What wants the reader, worked out apart (want.ts), in words (words.ts); the pop-ups that say it (Pops.tsx); and the
// whole of it on a fake `lighthouse` (notify.ts: the home followed, what is new popped up, said on the computer, opened).
import { act, fireEvent } from "@testing-library/react";
import { createRoot, type Root } from "react-dom/client";
import { FakeLighthouse } from "@lighthouse/kit/testing";
import { afterEach, describe, expect, it, vi } from "vitest";
import { startNotify, type NotifyLighthouse, type NotifyHost } from "./notify";
import { mountPops, POP_MOST, POP_SECONDS, popUp, usePops } from "./Pops";
import { actorOf, appListedOf, gathererOf, openInstanceOf, sessionOf } from "@lighthouse/ui/home/testing";
import type { Ask, Home, Notice } from "./types";
import { freshOf, saidWhere, wanting } from "./want";
import { Words } from "./words";

const asked = (call: string, question: string): Ask => ({
  id: call,
  kind: "question",
  harness: "claude",
  async: false,
  at: null,
  call,
  questions: [{ id: null, header: null, question, multiSelect: false, options: [] }],
});
const notice = (id: string, more: Partial<Notice> = {}): Notice => ({
  id,
  key: null,
  title: null,
  text: null,
  show: null,
  where: null,
  at: null,
  ...more,
});
const home = (): Home => ({
  gatherers: [
    gathererOf(
      "g",
      [
        actorOf("c1", { status: "asking", asking: asked("x1", "Which fruit?") }),
        actorOf("c2", {
          status: "error",
          stopped: { kind: "error", text: "Overloaded", at: 50 },
          name: { text: "Fixer", by: "user" },
        }),
        actorOf("c3", { status: "idle" }),
        actorOf("c4", { status: "asking", session: sessionOf({ status: "running" }) }), // (its message running)
      ],
      {
        title: "Group g",
        apps: {
          i1: {
            app: "notepad",
            notices: [
              notice("n1", { title: "Build failed", text: "3 tests", at: 10, show: ["ag"] }),
              notice("n2", { title: "Old", at: 2 }),
            ],
            last: 10,
          },
        },
      },
    ),
  ],
  seen: { g: { "app:i1": 5 } },
  instances: { i1: openInstanceOf("i1", "notepad", "g", { title: "g" }) },
});

describe("what wants the reader", () => {
  it("an agent asking or stopped, an app's notification not yet seen -- each by its token", () => {
    expect([...wanting(home()).keys()].map((k) => k.split("\u0000"))).toEqual([
      ["ask", "g", "c1", "x1"],
      ["error", "g", "c2", "50"],
      ["notice", "g", "i1", "n1"], // n2 is older than the reader's last look
    ]);
  });

  it("(step 43, I5a) an agent another Lighthouse instance runs: that instance's to say, not this page's", () => {
    const h = home();
    const there = { name: "b", home: "/h/b", up: true };
    h.gatherers[0].agents = h.gatherers[0].agents.map((a) => (a.channel === "c1" ? { ...a, instance: there } : a));
    expect([...wanting(h).keys()].map((k) => k.split("\u0000")[0] + ":" + k.split("\u0000")[2])).toEqual([
      "error:c2",
      "notice:i1",
    ]);
  });
  it("(step 43, I5b) an app's notification, where another Lighthouse instance opened it: that instance's to say", () => {
    const h = home();
    h.instances!.i1 = { ...h.instances!.i1, elsewhere: { name: "b", home: "/h/b", up: true } };
    expect([...wanting(h).keys()].map((k) => k.split("\u0000")[0] + ":" + k.split("\u0000")[2])).toEqual([
      "ask:c1",
      "error:c2",
    ]);
  });

  it("is new only after the first home, and not in front of the reader, nor an agent's with agents' pop-ups off", () => {
    const now = wanting(home());
    expect(freshOf(now, null, true, () => false)).toEqual([]);
    const ask = [...now.keys()][0];
    expect(freshOf(now, new Set([ask]), true, () => false).map(([, w]) => w.why || w.id)).toEqual(["error", "i1"]);
    expect(freshOf(now, new Set(), false, () => false).every(([, w]) => !w.a)).toBe(true);
    expect(freshOf(now, new Set(), true, (w) => !!w.a)).toHaveLength(1);
  });

  it("is said where it asks: an agent's always, an app's where its `show` says", () => {
    const [ask, , n1] = [...wanting(home()).values()];
    const n2 = { ...n1, n: notice("n2") };
    expect([saidWhere(ask, "system"), saidWhere(n1, "ag"), saidWhere(n1, "system"), saidWhere(n2, "ag")]).toEqual([
      true,
      true,
      false,
      false,
    ]);
  });

  it("in its words: who, what, where; and its face", () => {
    const h = home();
    const words = new Words(h, [appListedOf("notepad", { label: "Notepad", mark: true })], "http://d");
    const [ask, err, n1] = [...wanting(h).values()];
    expect(words.said(ask)).toEqual(["Waiting for you: No message yet", "Which fruit?", "Group g"]);
    expect(words.said(err)).toEqual(["Stopped on an error: Fixer", "Overloaded", "Group g"]);
    expect(words.said(n1)).toEqual(["Build failed", "3 tests", "Notepad · Group g"]);
    expect(words.face(n1)).toEqual({ kind: "mark", src: "http://d/apps/mark/notepad.svg", title: "Notepad" });
    h.instances!.i1.name = "Shopping";
    expect(words.said(n1)[2]).toBe("Shopping · Group g"); // the user's name for it
    expect(new Words(h, [], "").said({ ...n1, id: "gone" })[2]).toBe("notepad · Group g"); // its instance closed
    expect(words.face({ ...ask, a: actorOf("c1", { avatar: "a7" }) })).toEqual({
      kind: "avatar",
      src: "http://d/avatars/a7.svg",
    });
  });
});

const pop = (want: string, opened = () => {}) => ({
  want,
  cls: "asking",
  title: `Waiting: ${want}`,
  line: "",
  where: "g",
  tip: "Show this agent",
  face: { kind: "app" as const, title: "An app" },
  open: opened,
});

/** The roots each test made: unmounted after it (each follows the one store of pop-ups). */
const roots: Root[] = [];
const rootIn = (node: HTMLElement): Root => {
  const r = createRoot(node);
  roots.push(r);
  return r;
};
afterEach(() => {
  for (const r of roots.splice(0)) act(() => r.unmount());
});

/** A box of the pops, drawn by a root of its own, its heights kept. */
function box(): { node: HTMLElement; heights: number[] } {
  const node = document.createElement("div");
  document.body.append(node);
  const heights: number[] = [];
  const root = rootIn(node);
  mountPops(
    node,
    (el) => root.render(el),
    (px) => heights.push(px),
  );
  return { node, heights };
}

describe("the pop-ups", () => {
  afterEach(() => {
    act(() => usePops.setState({ pops: [] }));
    vi.useRealTimers();
    document.body.replaceChildren();
  });

  it("pops up, the same thing once, the latest few; a click opens it; its height told", () => {
    const { node, heights } = box();
    let opened = 0;
    popUp(pop("a", () => opened++));
    expect(node.id).toBe("pops");
    expect(node.getAttribute("role")).toBe("region");
    expect(node.querySelector(".pop.asking[data-want=a] .pop-face > .logo + i.pop-dot")).not.toBeNull();
    expect(node.querySelector(".pop-line")).toBeNull(); // no line: none drawn
    popUp(pop("a"));
    expect(node.querySelectorAll(".pop")).toHaveLength(1);
    for (const k of ["b", "c", "d"]) popUp(pop(k));
    expect([...node.querySelectorAll<HTMLElement>(".pop")].map((n) => n.dataset.want)).toEqual(["b", "c", "d"]);
    expect(POP_MOST).toBe(3);
    act(() => (node.querySelector(".pop[data-want=b] .pop-x") as HTMLElement).click());
    expect(node.querySelectorAll(".pop")).toHaveLength(2);
    popUp(pop("e", () => opened++));
    act(() => (node.querySelector(".pop[data-want=e] .pop-open") as HTMLElement).click());
    expect(opened).toBe(1);
    expect(node.querySelector(".pop[data-want=e]")).toBeNull();
    act(() => usePops.setState({ pops: [] }));
    expect(heights.at(-1)).toBe(0); // (jsdom lays nothing out: told 0 throughout, but told as it goes to none)
  });

  it("goes after POP_SECONDS, not while the pointer is on it", () => {
    vi.useFakeTimers();
    const { node } = box();
    popUp(pop("t"));
    const p = node.querySelector(".pop[data-want=t]") as HTMLElement;
    fireEvent.pointerEnter(p);
    act(() => vi.advanceTimersByTime(POP_SECONDS * 1000 + 10));
    expect(node.querySelector(".pop[data-want=t]")).not.toBeNull();
    fireEvent.pointerLeave(p);
    act(() => vi.advanceTimersByTime(POP_SECONDS * 1000 + 10));
    expect(node.querySelector(".pop[data-want=t]")).toBeNull();
  });

  it("draws an app's notification's actions; one pressed runs it and puts the pop-up away", () => {
    const { node } = box();
    let ran = 0;
    popUp({ ...pop("n"), actions: [{ title: "Snooze", run: () => ran++ }] });
    act(() => (node.querySelector(".pop[data-want=n] .pop-acts .pop-act") as HTMLElement).click());
    expect(ran).toBe(1);
    expect(node.querySelector(".pop[data-want=n]")).toBeNull();
  });
});

describe("Notifications on a lighthouse", () => {
  afterEach(() => {
    act(() => usePops.setState({ pops: [] }));
    document.body.replaceChildren();
  });

  function started(front = false) {
    const fake = new FakeLighthouse({
      manifest: {
        name: "notifications",
        capabilities: { home: true, layout: true, notifications: true, contributions: true },
      },
      firstParty: true,
      answers: {
        "apps.list": { apps: [{ name: "notepad", label: "Notepad", mark: false }] },
        "commands.run": (a: Record<string, unknown>) => (a.command === "no" ? Promise.reject(new Error("not now")) : 1),
      },
    });
    const node = document.createElement("div");
    document.body.append(node);
    const root = rootIn(node);
    const told: string[] = [];
    type Told = { shown: { group: string; item: string }[]; front: boolean; quiet?: boolean };
    let shown: (s: Told) => void = () => {};
    const host: NotifyHost = {
      lighthouse: fake.lighthouse as unknown as NotifyLighthouse,
      origin: "",
      followShown: (fn) => {
        shown = fn;
        fn({ shown: [], front });
        return () => {};
      },
      heed: () => ({ actors: true, system: true }),
      openNotice: async (g, id, which) => void told.push(`open ${g} ${id} ${which}`),
      showActor: async (g, c) => void told.push(`show ${g} ${c}`),
      sayOnComputer: (title, _body, tag, clicked) => {
        told.push(`computer ${title} ${tag.split("\u0000")[0]}`);
        if (title.startsWith("Build")) clicked();
      },
      say: (text) => void told.push(`say ${text}`),
      pops: { box: node, render: (el) => root.render(el) },
    };
    const stop = startNotify(host);
    return { fake, node, told, stop, shown: (s: Told) => shown(s) };
  }

  it("follows the home's fields it reads; nothing for the first home, what comes after popped up and opened", async () => {
    const { fake, node, told, stop } = started();
    await new Promise((r) => setTimeout(r, 0)); // (the apps found read)
    expect(fake.made("home.watch")[0].topics).toContain("gatherers");
    const first = home();
    act(() => fake.push("home.watch", { home: first, v: 1 }));
    expect(node.querySelectorAll(".pop")).toHaveLength(0);
    // a notification sent: its change made into the home
    act(() =>
      fake.push("home.watch", {
        v: 2,
        base: 1,
        changes: [
          {
            kind: "notice",
            id: ["g", "i1", "n3"],
            put: { id: "n3", title: "Build passed", at: 20, show: ["ag", "system"] },
          },
          { kind: "app", id: ["g", "i1"], set: { notices: ["n1", "n2", "n3"], last: 20 } },
        ],
      }),
    );
    const p = node.querySelector(".pop.notified") as HTMLElement;
    expect(p.textContent).toContain("Build passed");
    expect(p.textContent).toContain("Notepad · Group g");
    expect(told).toContain(`computer Build passed notice`); // the page not in front: on the computer too
    expect(told).toContain("open g i1 n3"); // (its click there, the test's)
    act(() => (p.querySelector(".pop-open") as HTMLElement).click());
    expect(told.filter((t) => t === "open g i1 n3")).toHaveLength(2);
    stop();
  });

  it("nothing popped up nor put on the computer from a quiet page (another window's to say), the next said once in front", async () => {
    const { fake, node, told, shown, stop } = started();
    await new Promise((r) => setTimeout(r, 0)); // (the apps found read)
    shown({ shown: [], front: false, quiet: true });
    act(() => fake.push("home.watch", { home: home(), v: 1 }));
    const notice = (v: number, id: string, title: string) =>
      act(() =>
        fake.push("home.watch", {
          v,
          base: v - 1,
          changes: [
            { kind: "notice", id: ["g", "i1", id], put: { id, title, at: v * 10, show: ["ag", "system"] } },
            { kind: "app", id: ["g", "i1"], set: { notices: ["n1", "n2", id], last: v * 10 } },
          ],
        }),
      );
    notice(2, "n3", "Build passed");
    expect(node.querySelectorAll(".pop")).toHaveLength(0);
    expect(told.filter((t) => t.startsWith("computer"))).toEqual([]);
    shown({ shown: [], front: true, quiet: false }); // this window in front now
    notice(3, "n4", "Tests failed");
    const pops = [...node.querySelectorAll(".pop")].map((p) => p.textContent || "");
    expect(pops).toHaveLength(1); // the new one alone: n3 came while another window had it to say
    expect(pops[0]).toContain("Tests failed");
    expect(told.filter((t) => t.startsWith("computer"))).toEqual([]); // (in front: none on the computer)
    stop();
  });

  it("nothing for what is in front of the reader; changes that don't fit: the home whole again", async () => {
    const { fake, node, shown, stop } = started(true);
    act(() => fake.push("home.watch", { home: { gatherers: [{ name: "g", agents: [{ channel: "c9" }] }] }, v: 1 }));
    shown({ shown: [{ group: "g", item: "c9" }], front: true });
    act(() =>
      fake.push("home.watch", {
        v: 2,
        base: 1,
        changes: [{ kind: "agent", id: ["g", "c9"], set: { status: "asking" } }],
      }),
    );
    expect(node.querySelectorAll(".pop")).toHaveLength(0);
    act(() => fake.push("home.watch", { v: 9, base: 7, changes: [] })); // another base: opened again
    await vi.waitFor(() => expect(fake.made("home.watch")).toHaveLength(2));
    expect(fake.streams("home.watch")[0].closed).toBe(true);
    stop();
  });

  it("offers what apps add to a notification (`notice`) where their `when` holds; a refusal said", async () => {
    const { fake, node, told, stop } = started(true);
    await new Promise((r) => setTimeout(r, 0));
    act(() =>
      fake.push("contributions.watch", {
        commands: [
          { app: "notepad", label: "Notepad", name: "snooze", title: "Snooze" },
          { app: "other", label: "Other", name: "no", title: "Not mine" },
          { app: "other", label: "Other", name: "never", title: "Never" },
        ],
        menus: [
          { app: "notepad", command: "snooze", on: "notice", when: "own" },
          { app: "other", command: "no", on: "notice", when: 'app == "notepad"' },
          { app: "other", command: "never", on: "notice", when: "own" },
        ],
        badges: [],
        status: [],
      }),
    );
    const h = home();
    act(() => fake.push("home.watch", { home: { ...h, gatherers: [{ ...h.gatherers[0], apps: {} }] }, v: 1 }));
    act(() => fake.push("home.watch", { home: h, v: 2 }));
    const acts = [...node.querySelectorAll<HTMLElement>(".pop.notified .pop-act")];
    expect(acts.map((b) => b.textContent)).toEqual(["Snooze", "Not mine"]);
    await act(async () => acts[1].click());
    await vi.waitFor(() => expect(told).toContain("say Other: not now"));
    expect(fake.made("commands.run")[0]).toEqual({
      app: "other",
      command: "no",
      target: { point: "notice", app: "notepad", instance: "i1", notice: "n1" },
    });
    stop();
  });
});
