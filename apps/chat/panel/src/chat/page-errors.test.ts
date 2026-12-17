// A live page's error (page-errors.ts): told to its agent on its own -- a page of the latest turn only, once per page and
// error, a note never the user's -- and sent back by "Ask to fix"; which page, the error quoted as the page's; one set
// of options for each actor's replies, as Markdown's `live` asks.
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import type { PageError } from "@lighthouse/ui/html-blocks";
import { beforeEach, describe, expect, it } from "vitest";
import { actorOf, fakeLighthouse, sessionOf } from "../core/api/testing";
import { setChatHost, type ChatHost } from "./link";
import { fixMessage, livePages, noteId, noteText } from "./page-errors";

const PAGE = '\n  <div id="c" style="position:relative">\n<script>const top = 1;</script>';

describe("Ask to fix", () => {
  it("names the page by its block's first line and quotes the page's error, its line too", () => {
    const m = fixMessage(
      { kind: "error", message: "SyntaxError: Identifier 'top' has already been declared", line: 3 },
      PAGE,
      "reply",
    );
    expect(m).toBe(
      [
        "The HTML page in your reply didn't work in Chat. The page reported this error (line 3 of its block):",
        "",
        "> SyntaxError: Identifier 'top' has already been declared",
        "",
        'Its block starts with `<div id="c" style="position:relative">`.',
        "Please fix it.",
      ].join("\n"),
    );
  });

  it("keeps the error on one quoted line, a long first line cut, backticks in it kept as code", () => {
    const m = fixMessage(
      { kind: "load", message: "couldn't load\nhttps://cdn.example/x.js", line: 9 },
      "<p>`" + "x".repeat(200) + "</p>",
      "subagent",
    );
    expect(m).toContain("in your subagent's reply");
    expect(m).toContain("reported this error:\n\n> couldn't load https://cdn.example/x.js\n");
    expect(m).not.toContain("line 9"); // (a file not loaded: no line of the block's)
    const start = m.split("\n").find((l) => l.startsWith("Its block starts with"))!;
    expect(start.startsWith("Its block starts with `` <p>`")).toBe(true);
    expect(start.endsWith("… ``.")).toBe(true);
  });

  it("gives one set of options for each agent's replies, and its subagents' apart", () => {
    expect(livePages("g\u0000a")).toBe(livePages("g\u0000a"));
    expect(livePages("g\u0000a")).not.toBe(livePages("g\u0000b"));
    expect(livePages("g\u0000a", "subagent")).not.toBe(livePages("g\u0000a"));
  });
});

describe("the agent told of a page's error", () => {
  const A = "g\u0000c";
  const ERR: PageError = { kind: "error", message: "SyntaxError: Identifier 'top' has already been declared", line: 3 };
  let fake: FakeLighthouse;
  let answer: () => unknown;
  const told = () => fake.made("agents.send");
  const settle = () => new Promise((r) => setTimeout(r, 0));

  beforeEach(() => {
    answer = () => ({ channel: "s1", queued: false, terminal: false });
    fake = fakeLighthouse();
    fake.answers["agents.send"] = () => answer();
    const pane = { chatSend: Object.assign(async () => true, { draft: A }) };
    const info = actorOf("c", { session: sessionOf({ session_id: "s1" }) });
    setChatHost({ panes: () => [pane], paneKey: () => A, paneInfo: () => info } as unknown as ChatHost);
  });

  /** An error of `html` handed to `actor`'s options, as html-blocks.ts hands it: what it offers, and its marks. */
  function reported(latest: boolean, html = PAGE, err: PageError = ERR, actor = A) {
    const marks: string[] = [];
    const action = livePages(actor, "reply", latest).onError!(err, { html, mark: (w) => void marks.push(w) });
    return { action, marks };
  }

  it("is not, for a page of an earlier turn -- Ask to fix still offered", async () => {
    const { action, marks } = reported(false);
    await settle();
    expect(told()).toEqual([]);
    expect(marks).toEqual([]);
    expect(action && action.label).toBe("Ask to fix");
  });

  it("is, once, for a page of the latest turn: a note of Chat's own, the error quoted; marked as told", async () => {
    const first = reported(true);
    const again = reported(true); // (as another window, or the page loaded again, reports it)
    await settle();
    expect(told()).toHaveLength(1);
    expect(told()[0]).toEqual({
      channel: "s1",
      text: noteText(ERR, PAGE, "reply"),
      said: {
        kind: "page_error",
        fields: { error: ERR.message, line: 3, block: '<div id="c" style="position:relative">' },
        by_user: false,
      },
      note: true,
      cid: noteId(A, ERR, PAGE),
    });
    expect([first.marks, again.marks]).toEqual([["the agent was told"], ["the agent was told"]]);
    reported(true, PAGE, { ...ERR, message: "another error" });
    await settle();
    expect(told()).toHaveLength(2); // (another error of the page: told too)
  });

  it("is tried again after a send that failed, which says nothing beside the error", async () => {
    answer = () => {
      throw new Error("not now");
    };
    const failed = reported(true, "<p>x</p>");
    await settle();
    expect(failed.marks).toEqual([]);
    answer = () => ({ channel: "s1" });
    const ok = reported(true, "<p>x</p>");
    await settle();
    expect(told()).toHaveLength(2);
    expect(ok.marks).toEqual(["the agent was told"]);
  });

  it("says the page's error quoted, which page, and that the user sees it", () => {
    expect(noteText(ERR, PAGE, "reply")).toBe(
      [
        'The HTML page in your reply (its block starts with `<div id="c" style="position:relative">`) failed when ' +
          "Chat drew it. The page reported this error (line 3 of its block), quoted as the page gave it:",
        "",
        "> SyntaxError: Identifier 'top' has already been declared",
        "",
        "The user sees it under the page.",
      ].join("\n"),
    );
    expect(noteId(A, ERR, PAGE)).toBe(noteId(A, ERR, PAGE));
    expect(new Set([noteId(A, ERR, PAGE), noteId("g\u0000d", ERR, PAGE), noteId(A, ERR, "<p>y</p>")]).size).toBe(3);
    expect(noteId(A, ERR, PAGE)).toMatch(/^page-error:[0-9a-f]{16}$/);
  });
});
