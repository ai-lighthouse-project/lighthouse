// A message sent from Chat its session has not had for long (chat.ts's `unseenOf`: the view's opening `unseen`, which
// Chat says with the way to its terminal): counted from the send, or from an answer from the page that let it go in, or
// from when it was typed into its terminal -- never while what its terminal asks holds it.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { unseenOf, unstored, UNSEEN_SECONDS } from "./chat.ts";
import type { AgentNow, Obj } from "./types.ts";

const SENT = 1000.0;

/** The agent's own now: its terminal's times, and what it asks (none: nothing). */
const nowOf = (o: { typed?: number; answered?: number; asking?: Obj | null; code?: string } = {}): AgentNow =>
  ({
    code: o.code ?? (o.asking ? "asking" : "idle"),
    asking: o.asking ?? null,
    sent: [{ cid: "p1", text: "Hello", at: SENT }],
    queued: [],
    unsent: [],
    ended: 0,
    terminal: {
      open: true,
      shown: null,
      box: null,
      stopped_at: null,
      typed: o.typed ?? null,
      answered: o.answered ?? null,
    },
  }) as unknown as AgentNow;

const panel = {
  id: "dialog:1",
  kind: "dialog",
  at: SENT + 8,
  title: "Workspace trust check",
  options: ["Yes"],
  panel: true,
};
const menu = { id: "dialog:2", kind: "dialog", at: SENT + 8, title: "Update", options: ["Later"], menu: true };

describe("a message its session has not had for long", () => {
  it("is so UNSEEN_SECONDS after it was sent, nothing typed or answered since", () => {
    assert.deepEqual(unseenOf(SENT, nowOf(), SENT + 5), { unseen: false, wakeAt: SENT + UNSEEN_SECONDS });
    assert.deepEqual(unseenOf(SENT, nowOf(), SENT + 20), { unseen: true, wakeAt: null });
    const v = unstored(nowOf(), SENT + 20);
    assert.equal((v.opening as Obj).unseen, true);
    assert.equal((v.current as Obj).state, "opening");
  });

  it("is not, while a menu or a panel its terminal shows holds it: the view asks", () => {
    for (const asking of [panel, menu]) {
      assert.deepEqual(unseenOf(SENT, nowOf({ asking }), SENT + 60), { unseen: false, wakeAt: null });
      const v = unstored(nowOf({ asking }), SENT + 60);
      assert.equal((v.opening as Obj).unseen, false, asking.title);
      assert.equal((v.current as Obj).state, "asking", asking.title);
      assert.equal(((v.current as Obj).asking as Obj).id, asking.id);
      assert.equal((v as { wake?: number | null }).wake, null);
    }
  });

  it("counts from the answer from the page that let it go in, not from the send", () => {
    const answered = SENT + 69; // (the user took a minute to answer the panel)
    const v = unstored(nowOf({ answered }), answered + 2);
    assert.equal((v.opening as Obj).unseen, false);
    assert.equal((v.current as Obj).state, "opening");
    assert.equal((v as { wake?: number | null }).wake, answered + UNSEEN_SECONDS);
    assert.equal((unstored(nowOf({ answered }), answered + 20).opening as Obj).unseen, true);
  });

  it("counts from when its terminal was last typed into: the message typed in once its harness started", () => {
    const typed = SENT + 72;
    assert.deepEqual(unseenOf(SENT, nowOf({ answered: SENT + 69, typed }), typed + 3), {
      unseen: false,
      wakeAt: typed + UNSEEN_SECONDS,
    });
    assert.equal(unseenOf(SENT, nowOf({ typed: SENT - 50 }), SENT + 20).unseen, true); // (typed before it: no matter)
  });
});
