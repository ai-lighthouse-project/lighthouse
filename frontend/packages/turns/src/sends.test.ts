// A send waiting to be typed, where another instance runs the agent: what its runtime recorded before typing it
// (`chat_sending`) stands for its hold of it (`now.sent`, this instance's runtime's alone) till its `chat_sent` comes.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { sends } from "./sends.ts";
import { Store, type Fact } from "./store.ts";

let row = 0;
const fact = (type: string, payload: Record<string, unknown>): Fact => ({
  row: ++row,
  type,
  at: (payload.at as number) ?? null,
  payload,
  read: null,
});

function store(...facts: Fact[]): Store {
  const s = new Store();
  for (const f of facts) s.addFact(f);
  return s;
}

const texts = (s: Store, now: Parameters<typeof sends>[1] = null) => sends(s, now).map((x) => [x.cid, x.text]);

describe("a send recorded before it was typed", () => {
  it("is a send, a new agent's first message, before its harness has started", () => {
    const s = store(fact("chat_sending", { cid: "chat:1", text: "Which folder are you in?", at: 10 }));
    assert.deepEqual(texts(s), [["chat:1", "Which folder are you in?"]]);
  });

  it("is the one its chat_sent says once that comes, and one the runtime here holds, as that holds it", () => {
    const s = store(
      fact("chat_sending", { cid: "page:1", text: "hi", at: 10 }),
      fact("chat_sent", { cid: "page:1", text: "hi", at: 10 }),
      fact("chat_sending", { cid: "page:2", text: "and", at: 12 }),
    );
    assert.deepEqual(texts(s), [
      ["page:1", "hi"],
      ["page:2", "and"],
    ]);
    const now = { sent: [{ cid: "page:2", text: "and", at: 12 }] } as unknown as Parameters<typeof sends>[1];
    assert.deepEqual(texts(s, now), [
      ["page:1", "hi"],
      ["page:2", "and"],
    ]);
  });

  it("is none that failed, another agent's, a command, or one older than a send typed since", () => {
    const s = store(
      fact("chat_sending", { cid: "page:old", text: "never typed", at: 5 }),
      fact("chat_sending", { cid: "page:1", text: "hi", at: 10 }),
      fact("chat_sent", { cid: "page:1", text: "hi", at: 10 }),
      fact("chat_sending", { cid: "page:2", text: "lost", at: 11 }),
      fact("chat_sending", { cid: "page:2", failed: true }),
      fact("chat_sending", { cid: "chat:3", text: "Go on", at: 12, sender: { from: "coordinator", id: "c" } }),
      fact("chat_sending", { cid: "page:4", text: "/compact", at: 13 }),
    );
    assert.deepEqual(texts(s), [["page:1", "hi"]]);
  });
});
