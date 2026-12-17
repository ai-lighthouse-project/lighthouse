// A long conversation's earlier turns: the view carries its latest alone (`turns_from`), the rest are stubs until
// fetched (Chat's backend's view of them, `chat/<agent>?from=&to=`, through the page's `lighthouse`, played by a fake) -- a page at a time, once each, then kept and
// put in their place in every view of the actor after.
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { beforeEach, describe, expect, it } from "vitest";
import { backendAnswers, fakeLighthouse, turnOf } from "../core/api/testing";
import {
  PAGE,
  fetchEarlier,
  forgetEarlier,
  isStub,
  loadedAfter,
  missing,
  onEarlier,
  readTurn,
  reservedHeight,
  takeHistoryRevision,
  whole,
} from "./earlier";
import type { Turn } from "./types";

const turn = (n: number): Turn => turnOf(n, { text: `t${n}`, row_id: 10 * n, end: n });
const all = Array.from({ length: 100 }, (_, n) => turn(n));

let fake: FakeLighthouse, asked: Record<string, unknown>[], came: string[];

beforeEach(() => {
  forgetEarlier();
  asked = [];
  came = [];
  onEarlier((actor) => came.push(actor));
  fake = fakeLighthouse();
  backendAnswers(fake, {
    view: (channel, query) => {
      asked.push({ channel, ...query });
      const from = query.from as number,
        to = query.to as number;
      return { turns: all.slice(from, to), turns_from: from, turns_count: all.length };
    },
  });
});

describe("a long conversation's earlier turns", () => {
  it("are stubs in their place until fetched, the latest as the view has them", () => {
    const got = whole("g\0a", all.slice(80), 80);
    expect(got).toHaveLength(100);
    expect(got.slice(0, 80).every(isStub)).toBe(true);
    expect(got.slice(80)).toEqual(all.slice(80));
    expect(got[3].n).toBe(3);
    expect(missing(got, 70, 80)).toBe(true);
    expect(missing(got, 80, 90)).toBe(false);
    expect(loadedAfter(got, 10)).toBe(80);
    const short = all.slice(0, 5);
    expect(whole("g\0a", short, 0)).toBe(short); // a short one's: as it came
  });

  it("are fetched a page at a time, once, and kept for every view after", async () => {
    await Promise.all([fetchEarlier("g\0a", 75, 80), fetchEarlier("g\0a", 78, 80)]);
    expect(asked).toEqual([{ channel: "a", group: "g", from: 80 - PAGE, to: 80, summaries: 1 }]);
    expect(came).toEqual(["g\0a"]);
    const got = whole("g\0a", all.slice(80), 80);
    expect(got.slice(80 - PAGE, 80)).toEqual(all.slice(80 - PAGE, 80));
    expect(isStub(got[80 - PAGE - 1])).toBe(true);
    await fetchEarlier("g\0a", 70, 80); // kept: none asked
    expect(asked).toHaveLength(1);
    await fetchEarlier("g\0a", 50, 80); // only those not kept
    expect(asked[1]).toMatchObject({ from: 80 - 2 * PAGE, to: 80 - PAGE }); // a page before those kept
    expect(whole("g\0b", all.slice(80), 80).slice(0, 80).every(isStub)).toBe(true); // another actor's: its own
  });

  it("keeps a late page in its own agent and group even when revisions and row numbers match", async () => {
    const previous = "original\0actor-a";
    const otherActor = "original\0actor-b";
    const otherGroup = "destination\0actor-a";
    for (const key of [previous, otherActor, otherGroup]) takeHistoryRevision(key, "same-revision");
    let release!: () => void;
    const held = new Promise<void>((done) => (release = done));
    backendAnswers(fake, {
      view: async (channel, { group, from, to }) => {
        const source = group + "/" + channel;
        if (source === "original/actor-a") await held;
        const turns = all.slice(Number(from), Number(to)).map((t) => ({ ...t, text: source }));
        return { turns, turns_from: from, turns_count: all.length, history_revision: "same-revision" };
      },
    });
    const old = fetchEarlier(previous, 79, 80);
    try {
      await Promise.all([fetchEarlier(otherActor, 79, 80), fetchEarlier(otherGroup, 79, 80)]);
      expect(came).toEqual([otherActor, otherGroup]);
    } finally {
      release();
      await old;
    }
    expect(came).toEqual([otherActor, otherGroup, previous]);
    expect(whole(otherActor, all.slice(80), 80)[79].text).toBe("original/actor-b");
    expect(whole(otherGroup, all.slice(80), 80)[79].text).toBe("destination/actor-a");
    expect(whole(previous, all.slice(80), 80)[79].text).toBe("original/actor-a");
  });

  it.each([
    ["a summary page", (actor: string) => fetchEarlier(actor, 79, 80)],
    ["an expanded turn", (actor: string) => readTurn(actor, 79)],
  ] as const)("rejects a response from a different revision when reading %s", async (_label, read) => {
    const actor = "g\0a";
    takeHistoryRevision(actor, "current");
    let revision = "superseded";
    backendAnswers(fake, {
      view: (_channel, { from, to }) => ({
        turns: all.slice(Number(from), Number(to)),
        turns_from: from,
        turns_count: all.length,
        history_revision: revision,
      }),
    });

    await read(actor);
    expect(came).toEqual([]);
    expect(isStub(whole(actor, all.slice(80), 80)[79])).toBe(true);

    revision = "current";
    await read(actor);
    expect(came).toEqual([actor]);
    expect(whole(actor, all.slice(80), 80)[79]).toEqual(all[79]);
  });

  it("stay stubs when the fetch fails, and are asked for again", async () => {
    backendAnswers(fake, {
      view: () => {
        throw new Error("gone");
      },
    });
    await fetchEarlier("g\0a", 60, 80);
    expect(isStub(whole("g\0a", all.slice(80), 80)[70])).toBe(true);
    expect(came).toEqual([]);
  });

  it("hold the heights they were drawn at while a new revision reads them again, not after a source change", async () => {
    let revision = "r1";
    backendAnswers(fake, {
      view: (_channel, query) => {
        const from = query.from as number,
          to = query.to as number;
        return { turns: all.slice(from, to), turns_from: from, turns_count: all.length, history_revision: revision };
      },
    });
    takeHistoryRevision("g\0a", revision);
    await fetchEarlier("g\0a", 70, 80);
    expect(whole("g\0a", all.slice(80), 80)[70]).toEqual(all[70]);
    const drawn = document.createElement("div");
    drawn.id = "fl-turn-70";
    drawn.getBoundingClientRect = () => ({ height: 240 }) as DOMRect;
    document.body.append(drawn);
    try {
      revision = "r2";
      takeHistoryRevision("g\0a", revision);
      expect(isStub(whole("g\0a", all.slice(80), 80)[70])).toBe(true); // its old body not drawn
      expect(reservedHeight("g\0a", 70)).toBe(240); // its place held
      expect(reservedHeight("g\0a", 71)).toBeUndefined(); // (not drawn: none held)
      revision = "r3"; // another before it came: still held
      takeHistoryRevision("g\0a", revision);
      expect(reservedHeight("g\0a", 70)).toBe(240);
      await fetchEarlier("g\0a", 70, 80);
      expect(reservedHeight("g\0a", 70)).toBeUndefined(); // read again: let go
      await fetchEarlier("g\0a", 70, 80);
      revision = "r4";
      forgetEarlier("g\0a"); // (its source changed: takeChatView's)
      takeHistoryRevision("g\0a", revision);
      expect(reservedHeight("g\0a", 70)).toBeUndefined();
    } finally {
      drawn.remove();
    }
  });
});
