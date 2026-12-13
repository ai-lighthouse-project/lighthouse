// An app's actor and a message an app wrote, as the page reads them (asked.ts).
import { describe, expect, it } from "vitest";
import { askedFrom, askedIn, askedOfFrom, askedOfIn, roleOf, wroteIn, type AskingApp } from "./asked";

const notes: AskingApp = {
  name: "notes",
  label: "Notes",
  mark: true,
  asked: {
    when: "(From my Notes",
    pattern: "^\\(From my Notes, page (.*?), block (\\w+)\\. *\\)\\s*(.*)$",
    otherwise: "A line",
  },
};
const words: AskingApp = { name: "doc", label: "Doc", asked: { when: "[doc]", pattern: "\\[doc\\] (.*)" } };
const broken: AskingApp = { name: "bad", label: "Bad", asked: { when: "[bad]", pattern: "(" } };

describe("an app's agent", () => {
  it("is known by its session's role, in either form", () => {
    expect(roleOf('{"app": "docwriter", "key": "i1"}')).toEqual({ app: "docwriter", key: "i1" });
    expect(roleOf('{"docwriter": "i2"}')).toEqual({ app: "docwriter", key: "i2" });
    expect(roleOf('{"a": "1", "b": "2"}')).toBeNull();
    expect(roleOf("{not json")).toBeNull();
    expect(roleOf("coordinator")).toBeNull();
    expect(roleOf(null)).toBeNull();
  });
});

describe("a message an app wrote", () => {
  it("is known by its words, and says what in the app it is about", () => {
    const text = "(From my Notes, page Plans, block abc.) water the plants";
    const got = wroteIn([words, notes], text);
    expect(got?.app.name).toBe("notes");
    expect(got?.m?.slice(1)).toEqual(["Plans", "abc", "water the plants"]);
    expect(askedOfIn([notes], text)).toEqual({ app: "notes", item: "water the plants" });
    expect(askedOfIn([words], "[doc] hello")).toBeNull(); // no third group
    expect(wroteIn([notes], "plain")).toBeNull();
    expect(wroteIn([notes], 3)).toBeNull();
  });

  it("is shown in the list by the user's words, else the app's `otherwise`, else as it is", () => {
    expect(askedIn([words], "[doc] hello")).toBe("hello");
    expect(askedIn([notes], "(From my Notes, but not as its pattern says")).toBe("A line");
    expect(askedIn([words], "just words")).toBe("just words");
    expect(askedIn([words], null)).toBeNull();
    expect(askedIn([broken, words], "[bad] [doc] x")).toBe("x"); // a pattern that does not compile: the next app
  });
});

describe("(step 30) a message the record says an app sent", () => {
  const executor: AskingApp = {
    name: "executor",
    label: "Executor",
    messages: [{ kind: "command_ended", shape: "notice", line: "Finished: {command} · exit {code}" }],
  };
  const apps = [notes, executor];
  const said = '(From the executor: background command) Background command "sleep 30" completed (exit 0)';
  it("says the app's own message as its kind's line, its fields as plain text; no line, its first line", () => {
    const by = { from: "app", id: "executor", kind: "command_ended", fields: { command: "sleep 30", code: 0 } };
    expect(askedFrom(apps, said, by)).toBe("Executor: Finished: sleep 30 · exit 0");
    expect(askedFrom(apps, said + "\nmore", { ...by, kind: "other" })).toBe(`Executor: ${said}`);
    expect(askedFrom(apps, "x", { from: "app", id: "gone" })).toBe("gone: x"); // (an app not listed: its name)
  });
  it("says the user's own words an app carries as theirs, and what in the app they are about", () => {
    const text = "(From my Notes, page Todo, block b1.) water the plants";
    const by = { from: "app", id: "notes", kind: "line", by_user: true, fields: { words: "water it", item: "b1, b2" } };
    expect(askedFrom(apps, text, by)).toBe("water it");
    expect(askedFrom(apps, text, { ...by, fields: {} })).toBe(askedIn(apps, text)); // (no words: as [asked] reads them)
    expect(askedOfFrom(apps, text, by)).toEqual({ app: "notes", item: "b1, b2" });
  });
  it("reads any other message as its words say: none recorded, or another agent's", () => {
    const text = "(From my Notes, page Todo, block b1.) water the plants";
    expect(askedFrom(apps, text, null)).toBe(askedIn(apps, text));
    expect(askedOfFrom(apps, text, null)).toEqual(askedOfIn(apps, text));
    expect(askedFrom(apps, "hi", { from: "actor", id: "a1" })).toBe("hi");
  });
});
