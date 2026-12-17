// A user's message in its bubble: a `!` command and its output, a command typed as /name; a message not the user's -- one
// between actors, a watch's news, an app's own message, one the actor sent -- drawn as an agent's thought is (its row).
import { act } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { actorOf, gathererOf, homeOf, replyOf, sentMessageOf, userMessageOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { ACTOR, AT, showEveryKind, testPage, turn } from "./testing";
import type { Actor } from "./types";

const HELPER: Actor = actorOf("abc12345-6789", { avatar: "animal/owl", name: { text: "Fixer", by: "user" } });
const COORDINATOR: Actor = actorOf("zz-1", { role: "coordinator", avatar: "animal/koala" });

beforeAll(() => loadVendored());
beforeEach(() => showEveryKind());
afterEach(() => document.body.replaceChildren());

/** The page with one turn whose message is `text`, the actors of its gatherer `agents`. */
function drawn(text: string, over: Parameters<typeof turn>[1] = {}, agents: Actor[] = [ACTOR]) {
  const t = page(text, over, agents);
  return { ...t, node: t.page.draw() };
}
function page(text: string, over: Parameters<typeof turn>[1], agents: Actor[]) {
  return testPage([turn(0, { text, ...over })], {
    home: homeOf({ now: AT, gatherers: [gathererOf("g", { agents })] }),
  });
}
/** The page with one turn of the user's, given `sender`'s message as it ran (@lighthouse/turns' givenAsRow): its row, the
 * turn's first reply (#fl-r-0-0). */
function given(sender: Record<string, unknown>, agents: Actor[]) {
  const replies = [replyOf({ kind: "received", sender: sender as never }), replyOf({ kind: "text", text: "Answer 0" })];
  return page("Ask", { replies }, agents);
}

describe("Bubble", () => {
  it("draws a `!` command in a bash bubble, what it printed under it", () => {
    const { node } = drawn("! echo hi", { kind: "user_command", output: "hi\n" });
    const bash = node.querySelector(".fl-head > .fl-bash")!;
    expect(bash.firstElementChild!.className).toBe("fl-user bash");
    const words = bash.querySelector(".tx.bang")!;
    expect(words.querySelector(".bash-mark")!.textContent).toBe("!");
    expect(words.querySelector(".sh-t")!.textContent).toBe("echo hi");
    expect(bash.querySelector("pre.fl-bash-out")!.textContent).toBe("hi\n");
    expect(drawn("!true", { output: "" }).node.querySelector("pre.fl-bash-out.none")!.textContent).toBe("no output");
    // not run yet: the bubble alone
    expect(drawn("! ls").node.querySelector(".fl-bash")).toBeNull();
  });

  it("draws a command typed as /name in the terminal's type, any other message as written", () => {
    expect(drawn("/greet Bob", { kind: "user_command" }).node.querySelector(".fl-user > .tx")!.className).toBe(
      "tx bang",
    );
    const plain = drawn("<b>hi</b>").node.querySelector(".fl-user > .tx")!;
    expect(plain.className).toBe("tx");
    expect(plain.textContent).toBe("<b>hi</b>");
  });

  it("draws a message from the gatherer agent given as a turn ran as an agent's message: 'Agent message', its first line; opened, from whom to whom", () => {
    const t = given({ from: "coordinator", id: null, name: null, text: "Run the tests.\nThen report." }, [
      ACTOR,
      COORDINATOR,
    ]);
    const node = t.page.draw();
    expect(node.querySelector(".fl-crew")).toBeNull(); // (no band)
    const msg = node.querySelector<HTMLDetailsElement>("#fl-turn-0 > .fl-eased > .fl-minor > #fl-r-0-0")!;
    expect(msg.className).toBe("fl-reply actor-msg");
    expect(msg.open).toBe(false);
    expect(msg.querySelector("summary .lbl")!.textContent).toBe("Agent message:");
    expect(msg.querySelector("summary .first")!.textContent).toBe("Run the tests.");
    expect(msg.querySelector(".msg-route")!.textContent).toBe("From Coordinator agent to this agent");
    expect(msg.querySelector(".md")!.textContent).toContain("Then report.");
  });

  it("names a message from another agent by the agent, and draws a watch's news as one: a notice's row", () => {
    const told = { from: "update", id: "abc12345-6789", name: null, how: "its turn is over", watch: 3, text: "" };
    const replies = [
      replyOf({
        kind: "received",
        sender: { from: "actor", id: "abc12345-6789", name: null, text: "Done with the parser." },
      }),
      replyOf({ kind: "received", sender: told as never }),
      replyOf({ kind: "text", text: "Answer 0" }),
    ];
    const node = page("Ask", { replies }, [ACTOR, HELPER]).page.draw();
    const from = node.querySelector("#fl-r-0-0.actor-msg")!;
    expect(from.querySelector(".msg-route")!.textContent).toBe("From Fixer to this agent");
    // the news: an actor message's row, a notice's -- which actor is done, and how; opened, from the watch
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-1.actor-msg.notice")!;
    expect(row.open).toBe(false);
    expect(row.querySelector("summary .lbl")!.textContent).toBe("Notice:");
    expect(row.querySelector("summary .first")!.textContent).toBe("Fixer is done · its turn is over");
    expect(row.querySelector(".msg-route")!.textContent).toBe("From Lighthouse (watch 3) to this agent");
    expect(row.querySelector(".said")!.textContent).toBe("Fixer is done: its turn is over.");
    expect(node.querySelector(".fl-crew, .crew-more")).toBeNull(); // (no band, no toggle of its own)
  });

  it("draws a prompt the agent scheduled for itself as a notice, never as the user's: a row as it worked, a bubble it began with", () => {
    const prompt = "Check the test log and report.\nThen go on.";
    const fired = { from: "schedule", id: "e4bd6ede", name: null, text: prompt };
    const replies = [
      replyOf({ kind: "received", sender: fired as never }),
      replyOf({ kind: "text", text: "Answer 0" }),
    ];
    const node = page("Ask", { replies }, [ACTOR]).page.draw();
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-0.actor-msg.notice")!;
    expect(row.open).toBe(false);
    expect(row.querySelector("summary .lbl")!.textContent).toBe("Notice:");
    expect(row.querySelector("summary .first")!.textContent).toBe("Scheduled wakeup · Check the test log and report.");
    expect(row.querySelector(".msg-route")!.textContent).toBe("From Scheduled wakeup to this agent");
    expect(row.querySelector(".said")!.textContent).toBe(prompt);
    // the session's first message: the user's bubble, bordered, the notices' square
    const first = page(prompt, { sender: fired }, [ACTOR]).page.draw().querySelector(".fl-head > .fl-user")!;
    expect(first.className).toBe("fl-user other notice");
    expect(first.querySelector(":scope > .dot")!.textContent).toBe("■");
    expect(first.querySelector(".other-from")!.textContent).toBe("Scheduled wakeup");
    expect(first.querySelector(".other-words")!.textContent).toBe(prompt);
  });

  it("knows a message from another agent by who the view says it is from, never by its words", () => {
    const text = "Message from actor abc12345-6789:\n\nDone with the parser."; // (the user's, typed so: no sender)
    const node = drawn(text, {}, [ACTOR, HELPER]).node;
    expect(node.querySelector(".fl-crew")).toBeNull();
    expect(node.querySelector(".fl-user")!.className).toBe("fl-user");
    expect(node.querySelector(".fl-user > .tx")!.textContent).toBe(text);
  });

  it("(1.10) draws an app's own message given as a turn ran as an agent message's row: 'Notice:', its kind's line, its fields as text", () => {
    const note =
      '(From the executor: background command) Background command "make" completed (exit code 0, after 3 s; ' +
      "executor command executor-1): read its output to see what it printed.";
    const sender = {
      from: "app",
      id: "executor",
      name: null,
      kind: "command_ended",
      fields: { how: "Finished", command: "<b>make</b> **all**", result: "exit 0 after 3 s" },
      text: note,
    };
    const node = given(sender, [ACTOR]).page.draw();
    expect(node.querySelector(".fl-crew, .crew-more")).toBeNull(); // (no band, no toggle of its own)
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-0.fl-reply.actor-msg.notice")!;
    expect(row.querySelector("summary .dot")!.textContent).toBe("■"); // the notices' square
    expect(row.querySelector("summary .lbl")!.textContent).toBe("Notice:");
    const first = row.querySelector("summary .first")!;
    expect(first.textContent).toBe("Finished: <b>make</b> **all** · exit 0 after 3 s");
    expect(first.children).toHaveLength(0); // a field is text, never markup
    expect(row.open).toBe(false);
    act(() => row.querySelector<HTMLElement>("summary")!.click());
    expect(row.open).toBe(true);
    expect(row.querySelector(".msg-route")!.textContent).toBe("From Executor to this agent");
    expect(row.querySelector(".said")!.textContent).toBe(note); // the words the agent was given, as they were
    expect(row.querySelector(".md")).toBeNull(); // (an app's words never markdown)
  });

  it("draws an app's own message, or a watch's news, a turn began with as the user's is: in a bubble, the notices' mark, who it is from and its line, its words plain", () => {
    const note = 'Background command "make" completed (exit code 0, after 3 s).';
    const sender = {
      from: "app",
      id: "executor",
      name: null,
      kind: "command_ended",
      fields: { how: "Finished", command: "<b>make</b> **all**", result: "exit 0 after 3 s" },
      text: note,
    };
    const node = page(note, { sender }, [ACTOR]).page.draw();
    const bubble = node.querySelector(".fl-head > .fl-user")!;
    expect(bubble.className).toBe("fl-user other notice");
    expect(bubble.querySelector(":scope > .dot")).not.toBeNull(); // its app's mark, else the notices' square
    const from = bubble.querySelector(".other-from")!;
    expect(from.textContent).toBe("Executor · Finished: <b>make</b> **all** · exit 0 after 3 s");
    expect(from.querySelectorAll("b")).toHaveLength(0); // a field is text, never markup
    expect(bubble.querySelector(".other-words")!.textContent).toBe(note);
    expect(bubble.querySelector("details")).toBeNull(); // (no row: the turn's own message)
    const told = { from: "update", id: "abc12345-6789", name: null, how: "its turn is over", watch: 3, text: "" };
    const news = page("Update (watch 3): done.", { sender: told }, [ACTOR, HELPER]).page.draw();
    const watch = news.querySelector(".fl-head > .fl-user")!;
    expect(watch.className).toBe("fl-user other notice");
    expect(watch.querySelector(":scope > .dot")!.textContent).toBe("■");
    expect(watch.querySelector(".other-from")!.textContent).toBe(
      "Lighthouse (watch 3) · Fixer is done · its turn is over",
    );
    expect(watch.querySelector(".other-words")).toBeNull(); // (nothing more said)
  });

  it("(1.10) draws an app's message of no kind it declares by its words' first line, past who it is from", () => {
    const note = "(From the executor: background command) Background command ended.\nMore.";
    const sender = { from: "app", id: "executor", name: null, kind: "other", fields: {}, text: note };
    const node = given(sender, [ACTOR]).page.draw();
    expect(node.querySelector(".actor-msg.notice summary .first")!.textContent).toBe("Background command ended.");
  });

  it("draws another agent's words given as a turn ran in markdown, its row's summary alone opening it", () => {
    const sender = { from: "coordinator", id: null, name: null, text: "Run **the** tests." };
    const node = given(sender, [ACTOR, COORDINATOR]).page.draw();
    const row = node.querySelector<HTMLDetailsElement>("#fl-r-0-0")!;
    expect(row.querySelector(".md strong")!.textContent).toBe("the");
    expect(row.querySelector("summary .first")!.textContent).toBe("Run the tests."); // (its marks taken off)
  });

  it("draws a message another agent started a turn with as the user's is: in a bubble, its sender's avatar and name, its words as written", () => {
    const text = "Message from the gatherer agent:\n\nRun **the** tests.";
    const sender = { from: "coordinator", id: "zz-1", name: null, text: "Run **the** tests." };
    const t = page(text, { sender }, [ACTOR, COORDINATOR]);
    t.page.feed.data!.turns.push(turn(1, { text: "next" }));
    t.page.feed.data!.turn = 1;
    const node = t.page.draw();
    const bubble = node.querySelector<HTMLElement>("#fl-turn-0 .fl-head > .fl-user")!;
    expect(bubble.className).toBe("fl-user other agent");
    expect(bubble.querySelector(".dot.face img")!.getAttribute("src")).toContain("koala");
    expect(bubble.querySelector(".other-from")!.textContent).toBe("Coordinator agent");
    expect(bubble.querySelector(".other-words")!.textContent).toBe("Run **the** tests."); // (plain, as the user's)
    // an earlier turn's: a box taking clicks, its words still for selecting -- a click ending a selection, none
    expect([bubble.tagName, bubble.getAttribute("role")]).toEqual(["DIV", "button"]);
    const sel = window.getSelection()!;
    sel.selectAllChildren(bubble.querySelector(".other-words")!);
    expect(node.querySelector("#fl-turn-0")!.className).toBe("fl-turn"); // (of the latest two answered: whole)
    act(() => bubble.click());
    expect(node.querySelector("#fl-turn-0")!.className).toBe("fl-turn");
    sel.removeAllRanges();
    act(() => bubble.click());
    expect(node.querySelector("#fl-turn-0")!.className).toBe("fl-turn folded");
  });

  it("draws a message an app wrote with its block as the app draws it", () => {
    const words = drawn("[app] Click the button").node.querySelector(".fl-user > .tx")!;
    expect(words.outerHTML).toBe('<span class="tx">Click the button</span>');
  });

  it("names a coordinator agent after its folder: its own name, else the folder its message says it is over", () => {
    const text =
      'Message from the coordinator agent over "paper/Figures" (answer it with: lighthouse actors send ff-1 "..."):\n\nWait.';
    const named: Actor = actorOf("ff-1", {
      role: "coordinator",
      over: "folder:3",
      avatar: null,
      name: { text: "Figures coordinator", by: "platform" },
    });
    const sender = { from: "coordinator", id: "ff-1", name: null, over: "paper/Figures", text: "Wait." };
    const said = (agents: Actor[]) =>
      given(sender, agents).page.draw().querySelector("#fl-r-0-0 .msg-route b")!.textContent;
    expect(said([ACTOR, named])).toBe("Figures coordinator");
    expect(said([ACTOR])).toBe("Figures coordinator"); // not listed here: by its folder
    // a turn it started: its bubble named so too
    const head = page(text, { sender }, [ACTOR]).page.draw().querySelector(".fl-user.other .other-from")!;
    expect(head.textContent).toBe("Figures coordinator");
    const sent = sentMessageOf("Please settle it.", { kind: "send", to: "ff-1", to_name: "Figures coordinator" });
    const node = drawn("Ask", { replies: [replyOf({ kind: "sent", sent })] }, [ACTOR, named]).node;
    expect(node.querySelector("#fl-turn-0 .actor-msg .msg-route")!.textContent).toBe(
      "From this agent to Figures coordinator",
    );
  });

  it("draws what the agent sent another as an agent message, from it to its receiver, where it sent it", () => {
    const sent = [
      sentMessageOf("Please review.", { kind: "send", to: "abc12345-6789" }),
      sentMessageOf("Coordinate.", { kind: "send", to: "x", to_name: "Coordinator agent" }),
      sentMessageOf("Start here.", { kind: "new", to: "ffff0000-1" }),
    ];
    const replies = [
      replyOf({ kind: "text", text: "Asking.", message_type: "progress_update" }),
      ...sent.map((m) => replyOf({ kind: "sent", sent: m })),
      replyOf({ kind: "text", text: "Asked." }),
    ];
    const node = drawn("Ask", { replies }, [ACTOR, HELPER, COORDINATOR]).node;
    // among the steps before the reply, where it sent them: the latest two shown, the rest behind the +
    expect(node.querySelector("#fl-turn-0 .fl-more")!.textContent).toBe("+2 other messages");
    act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click());
    expect([...node.querySelectorAll("#fl-turn-0 .fl-minor > details")].map((d) => d.id)).toEqual(
      [0, 1, 2, 3].map((i) => `fl-r-0-${i}`),
    );
    const msgs = [...node.querySelectorAll("#fl-turn-0 details.actor-msg")];
    expect(msgs.map((b) => b.querySelector(".msg-route")!.textContent)).toEqual([
      "From this agent to Fixer",
      "From this agent to the coordinator agent",
      "From this agent to agent ffff0000 (a new agent, started with it)",
    ]);
    expect(msgs.map((b) => b.querySelector("summary")!.getAttribute("title"))).toEqual([
      "Sent with `lighthouse actors send`",
      "Sent with `lighthouse actors send`",
      "A new agent, started with this message",
    ]);
    expect(msgs[0].querySelector("summary .first")!.textContent).toBe("Please review.");
  });

  it("draws a message written mid-turn as any message, stacked on none (a view of before that still has one)", () => {
    const text = "Message from the gatherer agent:\n\nAlso this.";
    const sender = { from: "coordinator", id: null, name: null, text: "Also this." };
    const t = page("Ask", { more: [userMessageOf(text, { kind: "mid_turn", sender }), userMessageOf("And this")] }, [
      ACTOR,
    ]);
    const node = t.page.draw();
    expect(node.querySelector(".joined")).toBeNull();
    expect([...node.querySelectorAll("#fl-turn-0 > .fl-user")].map((b) => b.className)).toEqual([
      "fl-user crew msg",
      "fl-user",
    ]);
  });
});
