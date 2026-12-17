// The context events' shapes (lighthouse_interface's events.py; the interface's README, "What agents are told: the context
// types"): ag's insert shape, its timestamp and text filled in as ag's builders fill them.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { checkedEvent, contextStream, environmentUpdate } from "./index.ts";

describe("the context events", () => {
  it("are made in ag's insert shape, their text as ag's builders word it", () => {
    assert.deepEqual(contextStream("Notes", "the user", "pinned a page", 12.5, "e1"), {
      type: "context_stream",
      payload: { stream: "Notes", author: "the user", text: "pinned a page", timestamp: 12.5 },
      id: "e1",
      text: "the user in Notes: pinned a page",
    });
    const e = environmentUpdate("/a.py", "", "", 3);
    assert.deepEqual(e, {
      type: "environment_update",
      payload: { subject: "/a.py", what: "", source: "", timestamp: 3 },
      text: "/a.py",
    });
    assert.equal(environmentUpdate("/a.py", "saved", "", 3).text, "/a.py: saved");
  });

  it("are checked: a timestamp missing is now, `source` defaults first, a text given kept", () => {
    const before = Date.now() / 1000;
    const e = checkedEvent({ type: "environment_update", payload: { subject: "s", what: "w" }, text: "mine" });
    assert.deepEqual(Object.keys(e.payload), ["source", "subject", "what", "timestamp"]);
    assert.ok((e.payload.timestamp as number) >= before);
    assert.equal(e.text, "mine");
  });

  it("are refused saying why", () => {
    assert.throws(() => checkedEvent({ type: "notes.added" }), {
      message: "not one of context_stream, environment_update",
    });
    assert.throws(() => checkedEvent({ type: "context_stream", payload: [] }), {
      message: "context_stream: its payload is an object with stream, author, text",
    });
    assert.throws(() => checkedEvent({ type: "context_stream", payload: { stream: "", author: "a", text: 1 } }), {
      message: "context_stream: its payload's stream, text must be text, as ag's policies read them",
    });
  });
});
