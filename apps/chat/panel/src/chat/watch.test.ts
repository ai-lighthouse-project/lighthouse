// Chat following its actors itself (watch.ts), through the page's `lighthouse` -- a fake's (@lighthouse/kit/testing): for
// each actor a pane shows, its view from Chat's backend (`chat/<agent>/watch`, frames) and agents.view, their items kept
// (its view, its record as the home lists it, the harnesses' facts) and the panes drawn again; let go of once no pane shows it, none while the page is not live, followed again a
// second after the platform ends it; and an actor read once, the page paused. And what else Chat reaches the server
// by: a pasted image kept (upload.ts), a call's image shown (side/image.tsx).
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { failure } from "@lighthouse/protocol";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { actorOf, backendAnswers, currentOf, fakeLighthouse, harnessInfoOf, sessionOf } from "../core/api/testing";
import { harnessesOf, infoOf, recordOf, recordSeq, useChatData, viewOf } from "./data";
import { harnessName, hasChat, runnableNames } from "./harnesses";
import { setChatHost, type ChatHost } from "./link";
import { imageUrl } from "./side/image";
import type { Actor, ChatView } from "./types";
import { withRecord } from "./provide";
import { upload } from "./upload";
import type { FeedDef } from "./views";
import {
  AGAIN_MS,
  detailWhen,
  follow,
  followedNow,
  onDetail,
  onHarnesses,
  readOnce,
  settle,
  viewsReadAgain,
} from "./watch";
import { Patches, type Frame } from "@lighthouse/turns/patch";

const A = "g\u0000a",
  B = "g\u0000b";
const view = (n: number): ChatView => ({
  turns: [],
  opening: null,
  current: currentOf({ state: "idle", turn: null }),
  waiting: [],
  taken_back: null,
  version: [n],
});
/** The actor's view as Chat's backend's watch sends it: a frame. */
const pushView = (fake: FakeLighthouse, v: ChatView) => fake.push("stream", { head: { view: v }, data: null });
const HARNESSES = { info: { claude: harnessInfoOf({ label: "Claude Code", runs: true }) }, default: "claude" };

let fake: FakeLighthouse, live: boolean, shown: string[], redrawn: number, wanted: Set<string>;

beforeEach(() => {
  fake = fakeLighthouse();
  live = true;
  shown = [];
  redrawn = 0;
  wanted = new Set(); // (the frame's: whose detail Details, or a view drawing from it, shows)
  detailWhen((actor) => wanted.has(actor));
  useChatData.setState({ views: new Map(), records: new Map(), harnesses: undefined, harnessesSeq: 0 });
  setChatHost({
    live: () => live,
    snapshot: false,
    shownActors: () => shown,
    redraw: () => redrawn++,
    pageHarnesses: () => null,
    paneOf: () => null,
  } as unknown as ChatHost);
});
afterEach(() => {
  shown = [];
  settle();
  onDetail(() => {});
  detailWhen(() => true);
  vi.useRealTimers();
});

/** Each microtask and the fake's answers run. */
const settled = () => new Promise((r) => setTimeout(r, 0));

describe("Chat's own streams", () => {
  it("hands on the agent's detail and the harnesses' facts as they come: Chat's and Details' streams", async () => {
    const details: [string, unknown][] = [],
      facts: unknown[] = [];
    onDetail((actor, d) => details.push([actor, d]));
    onHarnesses((h) => facts.push(h));
    wanted.add(A);
    shown = [A];
    follow(A);
    const [own, detail] = fake.streams("agents.view");
    detail.push({ detail: { reads: [1] } });
    own.push({ harnesses: { ...HARNESSES, terminals: false } });
    await settled();
    expect(details).toEqual([[A, { reads: [1] }]]);
    expect(facts).toEqual([{ ...HARNESSES, terminals: false }]);
    onDetail(() => {});
    onHarnesses(() => {});
  });

  it("follows each agent shown by agents.view, its view, record and the harnesses' facts kept and drawn", async () => {
    shown = [A];
    follow(A);
    follow(A); // once
    expect(fake.streams("agents.view")).toHaveLength(1);
    expect(fake.stream("agents.view").args).toEqual({ channel: "a", group: "g", actor: true }); // (its detail not wanted)
    expect(fake.stream("stream").args).toEqual({ path: "chat/a/watch", query: { group: "g", visible: "5" } });
    expect(fake.stream("agents.live_reply").args).toEqual({ channel: "a", group: "g" });
    const record = actorOf("a", { status: "running", session: sessionOf({ session_id: "a", terminal: true }) });
    pushView(fake, view(1));
    fake.push("agents.view", { actor: record });
    fake.push("agents.view", { harnesses: { ...HARNESSES, available: ["claude"] } });
    await settled();
    expect(viewOf(A)?.version).toEqual([1]);
    expect(recordOf(A)).toMatchObject({ channel: "a", status: "running", key: A }); // keyed, as the list keys its own
    expect(harnessesOf()).toEqual({ harness_info: HARNESSES.info, harness_default: "claude", harnesses: ["claude"] });
    expect(redrawn).toBeGreaterThan(0);
    // what Chat draws: the actor as its stream lists it, else as the page has it
    const page = actorOf("a", { status: "idle" });
    expect(infoOf(A, page).status).toBe("running");
    expect(infoOf(B, page)).toBe(page);
    const seq = recordSeq(A);
    fake.push("agents.view", { actor: null }); // the home lists it no more: the page's stands
    await settled();
    expect(recordSeq(A)).toBeGreaterThan(seq);
    expect(infoOf(A, page)).toBe(page);
  });

  it("draws the pane again when the harnesses' facts come after its view: messageable then", async () => {
    shown = [A];
    follow(A);
    fake.push("agents.view", { actor: actorOf("a", { harness: "claude", cwd: "/w", session: undefined }) });
    pushView(fake, view(1));
    await settled();
    const sig = withRecord({ render: () => null } as unknown as FeedDef).signature!;
    const pane = { g: "g", c: "a" } as unknown as Parameters<typeof sig>[0];
    const before = JSON.stringify(sig(pane));
    expect(hasChat(recordOf(A))).toBe(false); // the facts not here yet: not messageable as drawn
    fake.push("agents.view", { harnesses: HARNESSES }); // the facts after the view, as on a big home
    await settled();
    expect(JSON.stringify(sig(pane))).not.toEqual(before); // the pane drawn again
    expect(hasChat(recordOf(A))).toBe(true); // and it can be messaged
    expect(useChatData.getState().harnessesSeq).toBe(1);
    fake.push("agents.view", { harnesses: HARNESSES }); // the same again: not drawn again for it
    await settled();
    expect(useChatData.getState().harnessesSeq).toBe(1);
  });

  it("reads the harnesses as the stream sent them, else as the page has them", () => {
    expect(harnessName("claude")).toBe("Unknown harness");
    useChatData.setState({ harnesses: { harness_info: HARNESSES.info, harness_default: "claude" } });
    expect(harnessName("claude")).toBe("Claude Code");
    expect(runnableNames("and")).toBe("Claude Code");
    expect(hasChat(actorOf("x", { harness: "claude", cwd: "/w", session: undefined }) as Actor)).toBe(true);
    expect(hasChat(actorOf("x", { harness: "other", cwd: "/w", session: undefined }) as Actor)).toBe(false);
  });

  it("treats an explicit harness clear differently from a stream item without harness facts", async () => {
    const stale = { harness_info: HARNESSES.info, harness_default: "claude" };
    shown = [A];
    follow(A);
    fake.push("agents.view", { actor: actorOf("a") });
    await settled();
    expect(harnessesOf(stale)).toBe(stale);

    fake.push("agents.view", { harnesses: null });
    await settled();
    expect(harnessesOf(stale)).toBeNull();
    expect(useChatData.getState().harnessesSeq).toBe(1);

    fake.push("agents.view", { harnesses: HARNESSES });
    await settled();
    expect(harnessesOf(stale)).toEqual(stale);
    fake.push("agents.view", { harnesses: null });
    await settled();
    expect(harnessesOf(stale)).toBeNull();

    const seq = useChatData.getState().harnessesSeq;
    fake.push("agents.view", { actor: actorOf("a"), harnesses: null });
    fake.push("agents.view", { actor: actorOf("a") });
    await settled();
    expect(harnessesOf(stale)).toBeNull();
    expect(useChatData.getState().harnessesSeq).toBe(seq);
  });

  it("lets go of an agent no pane shows, and follows none while the page is not live", async () => {
    shown = [A, B];
    follow(A);
    follow(B);
    expect(followedNow()).toEqual([A, B]);
    shown = [B];
    follow(B); // the next draw: A's pane gone
    await settled();
    expect(followedNow()).toEqual([B]);
    expect(fake.streams("agents.view")[0].closed).toBe(true);
    live = false; // paused
    follow(B);
    await settled();
    expect(followedNow()).toEqual([]);
    follow(A);
    expect(fake.streams("agents.view")).toHaveLength(2);
  });

  it("lets go of an agent whose item comes once the page is paused, or no pane shows it, and draws nothing of it", async () => {
    shown = [A];
    follow(A);
    live = false; // paused, no draw since
    pushView(fake, view(3));
    await settled();
    expect(viewOf(A)).toBeNull();
    expect(followedNow()).toEqual([]);
    expect(fake.streams("agents.view")[0].closed).toBe(true);
    expect(fake.streams("stream")[0].closed).toBe(true);
    live = true;
    follow(A);
    shown = []; // its pane closed, no draw since
    pushView(fake, view(4));
    await settled();
    expect(viewOf(A)).toBeNull();
    expect(followedNow()).toEqual([]);
  });

  it("follows an agent's detail in a stream of its own only while it is wanted, what came let go of with it", async () => {
    const details: [string, unknown][] = [];
    onDetail((actor, d) => details.push([actor, d]));
    shown = [A];
    follow(A);
    await settled();
    expect(fake.streams("agents.view").map((s) => s.args)).toEqual([{ channel: "a", group: "g", actor: true }]);
    wanted.add(A); // Details opened: the pane drawn again
    follow(A);
    await settled();
    const detail = fake.streams("agents.view")[1];
    expect(detail.args).toEqual({ channel: "a", group: "g", detail: true });
    detail.push({ detail: { reads: [1] } });
    await settled();
    expect(details).toEqual([[A, { reads: [1] }]]);
    wanted.delete(A); // Details closed, Chat's view shown
    follow(A);
    await settled();
    expect(detail.closed).toBe(true);
    expect(fake.streams("agents.view")[0].closed).toBe(false); // the actor still followed
    expect(details).toEqual([
      [A, { reads: [1] }],
      [A, null], // what came of it kept up to date no more: forgotten, drawn stale never
    ]);
    // wanted again (Details, or Messages, shown again), then another actor shown in the pane, it open
    wanted.add(A).add(B);
    follow(A);
    await settled();
    expect(fake.streams("agents.view")).toHaveLength(3);
    shown = [B];
    follow(B);
    await settled();
    expect(fake.streams("agents.view")[2].closed).toBe(true);
    expect(details.at(-1)).toEqual([A, null]);
    expect(
      fake
        .streams("agents.view")
        .filter((s) => !s.closed)
        .map((s) => s.args),
    ).toEqual([
      { channel: "b", group: "g", actor: true },
      { channel: "b", group: "g", detail: true },
    ]);
  });

  it("follows the agent, its detail too, again a second after the platform ends its detail's stream", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout"] });
    const details: [string, unknown][] = [];
    onDetail((actor, d) => details.push([actor, d]));
    wanted.add(A);
    shown = [A];
    follow(A);
    await vi.advanceTimersByTimeAsync(0);
    fake.streams("agents.view")[1].end(failure("gone", "the platform restarted"));
    await vi.advanceTimersByTimeAsync(0);
    expect(fake.streams("agents.view").every((s) => s.closed)).toBe(true); // the actor let go of, all of it
    await vi.advanceTimersByTimeAsync(AGAIN_MS + 10);
    expect(
      fake
        .streams("agents.view")
        .filter((s) => !s.closed)
        .map((s) => s.args),
    ).toEqual([
      { channel: "a", group: "g", actor: true },
      { channel: "a", group: "g", detail: true },
    ]);
    expect(details).toEqual([]); // (what came kept meanwhile: drawn as it was till it comes again)
  });

  it("follows an agent again a second after the platform ends its stream, not one refused", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout"] });
    shown = [A];
    follow(A);
    fake.stream("agents.view").end(failure("gone", "the platform restarted"));
    await vi.advanceTimersByTimeAsync(AGAIN_MS + 10);
    expect(fake.streams("agents.view")).toHaveLength(2);
    expect(followedNow()).toEqual([A]);
    fake.stream("agents.view").end(failure("refused", "no such agent"));
    await vi.advanceTimersByTimeAsync(AGAIN_MS * 3);
    expect(fake.streams("agents.view")).toHaveLength(2);
    expect(followedNow()).toEqual([]);
  });

  it("reads an agent once, the page paused, till its view and record came", async () => {
    live = false;
    backendAnswers(fake, { view: () => view(7) });
    fake.onStream("agents.view", (s) => s.push({ actor: actorOf("a", { status: "idle" }) }));
    await readOnce(A);
    expect(viewOf(A)?.version).toEqual([7]);
    expect(recordOf(A)?.status).toBe("idle");
    expect(fake.streams("agents.view")[0].closed).toBe(true);
  });
});

describe("an agent's view as what changed (step 36's 3a)", () => {
  /** Views as the backend makes them, one after another: a reply grows, one comes, the state moves. */
  const views = (): ChatView[] => {
    const a = { kind: "text", text: "Taken." },
      b = { kind: "thinking", texts: ["Then?"] };
    const turns = (...replies: unknown[][]) =>
      replies.map(
        (r, n) => ({ n, row_id: n + 1, at: n, text: `t${n}`, replies: r }) as unknown as ChatView["turns"][0],
      );
    return [
      { ...view(1), turns: turns([a]) },
      { ...view(1), turns: turns([a, b]) },
      { ...view(2), turns: turns([a, b], []), current: currentOf({ state: "working", turn: 1 }) },
      { ...view(3), turns: turns([a, b], [{ kind: "text", text: "Done." }]) },
    ];
  };
  /** The frames a backend's stream sends of `vs` (@lighthouse/turns' Patches), as they go over the connection. */
  const framesOf = (vs: ChatView[]) => {
    const p = new Patches();
    return vs.map((v) => JSON.parse(JSON.stringify(p.next(v as unknown as Record<string, unknown>))) as Frame);
  };
  const push = (s: { push: (x: unknown) => void }, f: Frame) => s.push({ head: f, data: null });
  const json = (v: unknown) => JSON.parse(JSON.stringify(v)) as unknown;

  it("takes each patch on the view before it: the view the whole one would be, every time", async () => {
    shown = [A];
    follow(A);
    const vs = views(),
      fs = framesOf(vs);
    expect(fs.slice(1).every((f) => "patch" in f)).toBe(true);
    for (let i = 0; i < vs.length; i++) {
      push(fake.stream("stream"), fs[i]);
      await settled();
      expect(json(viewOf(A))).toEqual(json(vs[i]));
    }
    expect(viewsReadAgain()).toBe(0);
  });

  it("takes patches come together, before the pane is drawn again, the last view the whole one", async () => {
    shown = [A];
    follow(A);
    const vs = views(),
      fs = framesOf(vs);
    const s = fake.stream("stream");
    for (const f of fs) push(s, f); // (all in one go: no draw between them)
    const drawn = redrawn;
    await settled();
    expect(json(viewOf(A))).toEqual(json(vs[vs.length - 1]));
    expect(redrawn - drawn).toBeGreaterThan(0);
    expect(viewsReadAgain()).toBe(0);
  });

  it("reads the view whole again on a patch of another base, or one that does not fit: never a view a whole one would not be", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    shown = [A];
    follow(A);
    const vs = views(),
      fs = framesOf(vs);
    push(fake.stream("stream"), fs[0]);
    await settled();
    const again = viewsReadAgain();
    push(fake.streams("stream")[0], fs[2]); // (its base the second view, the pane's the first: one lost)
    await settled();
    expect(json(viewOf(A))).toEqual(json(vs[0])); // as it was, not a patch on the wrong view
    expect(viewsReadAgain()).toBe(again + 1);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("read whole again"));
    const [first, second] = fake.streams("stream");
    expect(first.closed).toBe(true);
    expect(second.args).toEqual({
      path: "chat/a/watch",
      query: { group: "g", visible: "5", again: expect.stringContaining("a patch on view") },
    });
    push(second, framesOf([vs[2]])[0]); // (a new stream: the view whole first)
    await settled();
    expect(json(viewOf(A))).toEqual(json(vs[2]));
    push(first, fs[3]); // (the stream let go of: what it still sends taken no more)
    await settled();
    expect(json(viewOf(A))).toEqual(json(vs[2]));
    // one of its base that does not fit (its turn's replies kept, more than the view has): whole again too
    const bad = framesOf([vs[2], vs[3]])[1] as { patch: { grew?: { keep: number } } };
    bad.patch.grew!.keep = 9;
    push(second, bad as unknown as Frame);
    await settled();
    expect(json(viewOf(A))).toEqual(json(vs[2]));
    expect(viewsReadAgain()).toBe(again + 2);
    expect(fake.streams("stream")).toHaveLength(3);
    warn.mockRestore();
  });

  it("starts whole again on a stream opened again (the platform gone, the laptop asleep, its pane shown again): never on the base before", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout"] });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    shown = [A];
    follow(A);
    const vs = views(),
      fs = framesOf(vs);
    push(fake.stream("stream"), fs[0]);
    push(fake.stream("stream"), fs[1]);
    await vi.advanceTimersByTimeAsync(0);
    fake.streams("stream")[0].end(failure("gone", "the platform restarted"));
    await vi.advanceTimersByTimeAsync(AGAIN_MS + 10);
    const again = fake.streams("stream")[1];
    expect(again.closed).toBe(false);
    // its first frame a patch of the stream before (the connection's base gone with it): not taken on what was kept
    push(again, fs[2]);
    await vi.advanceTimersByTimeAsync(0);
    expect(json(viewOf(A))).toEqual(json(vs[1]));
    expect(fake.streams("stream")).toHaveLength(3); // read whole again
    push(fake.streams("stream")[2], framesOf([vs[3]])[0]);
    await vi.advanceTimersByTimeAsync(0);
    expect(json(viewOf(A))).toEqual(json(vs[3]));
    // its pane closed and shown again: a stream of its own, whole first
    shown = [];
    settle();
    shown = [A];
    follow(A);
    const fourth = fake.streams("stream")[3];
    push(fourth, fs[3]); // (a patch, no view yet on this stream)
    await vi.advanceTimersByTimeAsync(0);
    expect(fake.streams("stream")).toHaveLength(5);
    warn.mockRestore();
  });
});

describe("what else Chat reaches the server by", () => {
  it("keeps a pasted file for the agent by agents.upload, its bytes as they are", async () => {
    fake.answers["agents.upload"] = { path: "/home/u/.lighthouse/uploads/x.png" };
    const f = new File([new Uint8Array([137, 80, 78, 71])], "shot.png", { type: "image/png" });
    expect(await upload(f, "g\0actor")).toBe("/home/u/.lighthouse/uploads/x.png");
    const [made] = fake.made("agents.upload");
    expect([made.channel, made.type, made.name, [...(made.data as Uint8Array)]]).toEqual([
      "actor",
      "image/png",
      "shot.png",
      [137, 80, 78, 71],
    ]);
  });

  it("shows a call's image from agents.image's bytes, fetched once", async () => {
    const made: Blob[] = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => (made.push(b), `blob:${made.length}`) });
    fake.answers["agents.image"] = { type: "image/png", data: new Uint8Array([1, 2, 3]) };
    const url = await imageUrl("g", 12, "call-1");
    expect(url).toBe("blob:1");
    expect(await imageUrl("g", 12, "call-1")).toBe(url);
    expect(fake.made("agents.image")).toEqual([{ row: 12, call: "call-1", group: "g" }]);
    expect(made[0].type).toBe("image/png");
    vi.unstubAllGlobals();
  });
});
