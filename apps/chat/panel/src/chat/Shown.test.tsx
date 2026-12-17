// What the Chat view's conversation shows of each turn, as the reader asks: its files under its message, on a click on it
// (a folded turn opened with them; again, the files alone folded); the agent's messages, thoughts and commands as the
// switches on top say, the commands among the messages in the order they came and of the kinds ticked, other agents'
// messages and notices; every turn folded or shown whole at once.
import { act, fireEvent } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { commandOf, replyOf, turnFileOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { filesClient, filesKey } from "./files";
import { cmdKind, savedSwitches, senderShown, useShown } from "./shown";
import { foldsOf } from "./store";
import { AT, testPage, turn, withTurns } from "./testing";
import { filesOfTurn } from "./TurnFiles";

const NOW = AT + 3600;
const turns = (n: number) => Array.from({ length: n }, (_, i) => turn(i));
/** The turns drawn: each in its item box of the list (react-virtuoso's). */
const drawnTurns = (node: HTMLElement) => [...node.querySelectorAll(".fl-item > .fl-turn")];

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  localStorage.clear();
  useShown.setState({
    on: { messages: true, thoughts: true, commands: false, agents: true, notices: true },
    hiddenCmds: new Set(),
  });
  filesClient.clear();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("what a turn shows", () => {
  it("shows a turn's files at the left by its files button, a folded turn opened with them; again, the panel alone closes", () => {
    const ts = turns(5);
    const { page } = testPage(ts);
    const files = (n: number) => ({
      ...withTurns(ts).data!,
      turn: n,
      files: [turnFileOf("/home/u/app/a.ts", { kinds: ["edit"] }), turnFileOf("/home/u/app/b.ts", { kinds: ["read"] })],
    });
    filesClient.setQueryData(filesKey(filesOfTurn(page.feed, 1)), files(1));
    const node = page.draw();
    const side = () => document.querySelector<HTMLElement>(".fl-grid > .fl-side");
    expect(side()).toBeNull(); // no panel, nor any bar, until a turn's files are asked for
    const button = () => node.querySelector<HTMLElement>("#fl-turn-1 .fl-files-btn")!;
    // the pointer on the message: its files fetched (here: kept), what they hold said on its button
    act(() => {
      node.querySelector("#fl-turn-1 .fl-head")!.dispatchEvent(new PointerEvent("pointerover", { bubbles: true }));
    });
    expect(button().getAttribute("title")).toBe("2 files: 1 read, 1 edited. Show them at the left");
    act(() => button().click());
    expect(node.querySelector("#fl-turn-1")!.className).toBe("fl-turn shown"); // opened with them
    expect(button().getAttribute("aria-pressed")).toBe("true");
    expect(side()!.dataset.turn).toBe("1");
    expect(side()!.querySelector(".fl-h > span")!.textContent).toBe("2 files");
    expect([...side()!.querySelectorAll(".fl-file .name")].map((n) => n.textContent)).toEqual(["a.ts", "b.ts"]);
    expect(document.querySelector(".fl-grid")!.classList.contains("side")).toBe(true);
    // a file clicked: picked, by its turn, opened between them; the files closed: it closed with them
    act(() => side()!.querySelector<HTMLElement>(".fl-file")!.click());
    expect(foldsOf(page.feed.key).getState().sel).toEqual({ n: 1, path: "/home/u/app/a.ts" });
    expect(document.querySelector(".fl-grid > .fl-pane")).not.toBeNull();
    act(() => button().click());
    expect(side()).toBeNull();
    expect(node.querySelector("#fl-turn-1")!.className).toBe("fl-turn shown"); // the turn stays open
    expect(foldsOf(page.feed.key).getState().sel).toBeNull();
    // the latest's: the page's files until its own come; closed by the panel's own button
    act(() => node.querySelector<HTMLElement>("#fl-turn-4 .fl-files-btn")!.click());
    expect(side()!.querySelector(".fv-note")!.textContent).toBe("The agent touched no files in this turn.");
    act(() => side()!.querySelector<HTMLElement>(".fl-h .fold")!.click());
    expect(side()).toBeNull();
  });

  it("shows what the switches on top say: the messages, the thoughts, the commands among them in order", () => {
    const t = turn(0, {
      calls: 2,
      replies: [
        replyOf({ kind: "thinking", texts: ["Let me look."], after: 0 }),
        replyOf({ kind: "text", text: "Looked.", after: 1 }),
        replyOf({ kind: "text", text: "Done.", after: 2 }),
      ],
    });
    const { page } = testPage([t]);
    const shell = { view: { shape: "shell" } },
      read = { view: { shape: "read" } };
    const commands = [commandOf("ls", { call: shell }), commandOf("cat a", { error: true, call: read })];
    const d = { ...withTurns([t]).data!, turn: 0, commands };
    filesClient.setQueryData(filesKey(filesOfTurn(page.feed, 0)), d);
    const node = page.draw();
    const steps = () =>
      [...node.querySelectorAll("#fl-turn-0 .fl-reply")].map((n) => n.querySelector(".first")!.textContent);
    expect(steps()).toEqual(["Let me look.", "Looked.", "Done."]);
    act(() => useShown.getState().set("commands", true));
    // more than a few before its last message: the earlier behind its +
    expect(steps()).toEqual(["Looked.", "cat a", "Done."]);
    const more = node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!;
    expect(more.textContent).toBe("+1 other message and 1 command");
    act(() => more.click());
    expect(steps()).toEqual(["Let me look.", "ls", "Looked.", "cat a", "Done."]);
    expect(node.querySelector("#fl-cmd-0-1 .lbl")!.textContent).toBe("Failed:");
    // a kind of command left out: the others by their places still
    act(() => useShown.getState().setCmd("shell", false));
    expect(steps()).toEqual(["Let me look.", "Looked.", "cat a", "Done."]);
    expect(JSON.parse(localStorage.getItem("ag-platform-chat-cmd-kinds-hidden")!)).toEqual(["shell"]);
    act(() => useShown.getState().setCmd("shell", true));
    act(() => useShown.getState().set("thoughts", false));
    expect(steps()).toEqual(["ls", "Looked.", "cat a", "Done."]);
    act(() => useShown.getState().set("messages", false));
    expect(steps()).toEqual(["ls", "cat a"]);
    expect(JSON.parse(localStorage.getItem("ag-platform-chat-shown-2")!)).toEqual({
      messages: false,
      thoughts: false,
      commands: true,
      agents: true,
      notices: true,
    });
  });

  it("leaves out other agents' messages and the notices among a turn's rows while their switches are off -- those that started the agent working again too, the message an agent's first turn began with always drawn -- the replies to them drawn", () => {
    const from = (f: string, more = {}) => ({ from: f, id: null, name: "Coordinator", text: "Do it.", ...more });
    const ts = [
      turn(0, { sender: from("coordinator"), replies: [replyOf({ kind: "text", text: "On it." })] }),
      turn(1, {
        replies: [
          // a notice that started the agent working again after the turn: a row of it
          replyOf({ kind: "received", sender: from("app", { by_user: false, kind: "command_ended" }), anew: true }),
          replyOf({ kind: "text", text: "Noted." }),
        ],
      }),
      turn(2, {
        replies: [
          replyOf({ kind: "report", name: "helper", text: "ok" }),
          replyOf({ kind: "received", sender: from("actor") }), // given as the turn ran: a row of it
          replyOf({ kind: "sent", sent: { text: "Please check.", kind: "send" } as never }), // one it sent: a row too
          replyOf({ kind: "text", text: "Done." }),
        ],
      }),
    ];
    const { page } = testPage(ts, { earlierTurns: "whole" });
    const node = page.draw();
    const heads = () => drawnTurns(node).map((t) => !!t.querySelector(":scope > .fl-head"));
    expect(heads()).toEqual([true, true, true]);
    expect(node.querySelector("#fl-turn-2 .fl-reply.noted.report")).not.toBeNull();
    expect(node.querySelector("#fl-r-2-1.actor-msg")).not.toBeNull();
    expect(node.querySelector("#fl-r-2-2.actor-msg")).not.toBeNull();
    expect(node.querySelector("#fl-r-1-0.actor-msg.notice")).not.toBeNull();
    act(() => useShown.getState().set("agents", false));
    expect(heads()).toEqual([true, true, true]); // the coordinator's turn: its message the turn's own, as the user's
    expect(node.querySelector("#fl-turn-0")!.classList.contains("headless")).toBe(false);
    expect(node.querySelector("#fl-turn-0 .fl-head > .fl-user.other.agent")).not.toBeNull();
    expect(node.querySelector("#fl-turn-0 .fl-reply.main .md")!.textContent!.trim()).toBe("On it."); // the reply stays
    expect(node.querySelector("#fl-turn-2 .fl-reply.noted.report")).toBeNull();
    expect(node.querySelector("#fl-r-2-1")).toBeNull(); // the row given as it ran, left out
    expect(node.querySelector("#fl-r-2-2")).toBeNull(); // and the one it sent
    expect(node.querySelector("#fl-turn-2 .fl-reply.main .md")!.textContent!.trim()).toBe("Done.");
    expect(node.querySelector("#fl-r-1-0.actor-msg.notice")).not.toBeNull(); // (a notice: its own switch)
    act(() => useShown.getState().set("notices", false));
    expect(heads()).toEqual([true, true, true]); // the user's turn it came in: as ever
    expect(node.querySelector("#fl-r-1-0")).toBeNull(); // the notice, left out as any row of theirs
    expect(node.querySelector("#fl-turn-1 .fl-reply.main .md")!.textContent!.trim()).toBe("Noted.");
    // who a message is from, by its switch; a command's kind, by its view
    expect(senderShown(null)).toBeNull();
    expect(senderShown(from("actor"))).toBe("agents");
    expect(senderShown(from("update"))).toBe("notices");
    expect(senderShown(from("app", { by_user: false }))).toBe("notices"); // as its bubble draws it: an app's notice
    expect(senderShown(from("app", { by_user: true }))).toBeNull(); // ((1.11) the user's own words an app carried: theirs)
    expect(cmdKind(commandOf("x", { call: { view: { shape: "patch" } } }))).toBe("edit");
    expect(cmdKind(commandOf("x", { loaded: true }))).toBe("skill");
    expect(cmdKind(commandOf("x", { call: { name: "mcp__thing" } }))).toBe("other");
  });

  it("shows only the messages and the thoughts at first; those kept before other agents and notices were off, carried", () => {
    expect(savedSwitches()).toEqual({ messages: true, thoughts: true, commands: false, agents: false, notices: false });
    // kept under the old key: its messages, thoughts and commands as they were, other agents and notices off
    localStorage.setItem(
      "ag-platform-chat-shown",
      JSON.stringify({ messages: true, thoughts: false, commands: true, agents: true, notices: true }),
    );
    expect(savedSwitches()).toEqual({ messages: true, thoughts: false, commands: true, agents: false, notices: false });
    // kept under the new one: all as kept
    localStorage.setItem("ag-platform-chat-shown-2", JSON.stringify({ messages: false, agents: true }));
    expect(savedSwitches()).toEqual({ messages: false, thoughts: true, commands: false, agents: true, notices: false });
  });

  it("draws the switches as boxes in the pane's head, Commands' kinds in a list under its caret", () => {
    const { page, host } = testPage(turns(2));
    const node = page.draw();
    // in the pane's head: the conversation draws no bar of its own
    expect(node.closest(".pane")!.querySelector(".fl-tools")).toBeNull();
    const bar = page.bar();
    expect(bar.className).toBe("fl-tools in-head");
    // with a panel open above the panes, the head hidden: on top of the conversation, the head's controls at its end
    host.paneActs = () => ({
      views: [{ id: "files", name: "Chat" }],
      current: "files",
      details: false,
      detailsTitle: "Details",
      minimize: null,
      minimizePane: () => {},
      closeTitle: "Close",
      show: () => {},
      toggleDetails: () => {},
      doMinimize: () => {},
      close: () => {},
    });
    const row = page.draw().closest(".pane")!.querySelector<HTMLElement>(".fl-tools")!;
    expect(row.className).toBe("fl-tools with-acts");
    expect(row.lastElementChild!.className).toBe("fl-acts");
    const box = (k: string) => bar.querySelector<HTMLInputElement>(`[data-shown=${k}] input`)!;
    expect([...bar.querySelectorAll(".fl-show .w")].map((n) => n.textContent)).toEqual([
      "Messages",
      "Thoughts",
      "Commands",
      "Other agents",
      "Notices",
    ]);
    expect([box("messages").checked, box("commands").checked]).toEqual([true, false]);
    act(() => fireEvent.click(box("commands")));
    expect(useShown.getState().on.commands).toBe(true);
    act(() => fireEvent.click(bar.querySelector<HTMLElement>("[data-shown=commands] .fl-caret")!));
    const kinds = [...bar.querySelectorAll<HTMLInputElement>("[data-shown=commands] .fl-kinds-pop input")];
    expect([...bar.querySelectorAll("[data-shown=commands] .fl-kind")].map((n) => n.textContent)).toEqual([
      "Shell",
      "Reads",
      "Edits",
      "Searches",
      "Web",
      "Subagents",
      "Skills",
      "Other tools",
    ]);
    act(() => fireEvent.click(kinds[1]));
    expect(useShown.getState().hiddenCmds.has("read")).toBe(true);
    expect(box("commands").indeterminate).toBe(true); // some kinds left out
    act(() => fireEvent.keyDown(document, { key: "Escape" }));
    expect(bar.querySelector(".fl-kinds-pop")).toBeNull();
  });

  it("keeps Commands' box and its kinds in step: ticked, every kind; partly, some; not, none -- either one changing the other", () => {
    const { page } = testPage(turns(2));
    page.draw();
    const bar = page.bar();
    const box = bar.querySelector<HTMLInputElement>("[data-shown=commands] .fl-show input")!;
    const caret = bar.querySelector<HTMLElement>("[data-shown=commands] .fl-caret")!;
    act(() => fireEvent.click(caret));
    const kinds = () => [...bar.querySelectorAll<HTMLInputElement>("[data-shown=commands] .fl-kinds-pop input")];
    const state = () => [box.checked, box.indeterminate, kinds().filter((k) => k.checked).length];
    // off: none of its kinds ticked
    expect(state()).toEqual([false, false, 0]);
    expect(caret.title).toBe("Which commands: none");
    // a kind ticked while off: the commands on, that kind alone -- the box partly ticked
    act(() => fireEvent.click(kinds()[1]));
    expect(useShown.getState().on.commands).toBe(true);
    expect([...useShown.getState().hiddenCmds].sort()).toEqual(
      ["shell", "edit", "search", "web", "agent", "skill", "other"].sort(),
    );
    expect(state()).toEqual([false, true, 1]);
    expect(caret.title).toBe("Which commands: 1 of 8 kinds");
    // the box clicked, partly ticked: every kind shown -- the list kept open (a press elsewhere closes it)
    act(() => {
      fireEvent.pointerDown(box);
      fireEvent.click(box);
    });
    expect(bar.querySelector(".fl-kinds-pop")).not.toBeNull();
    expect(state()).toEqual([true, false, 8]);
    expect(caret.title).toBe("Which commands: every kind");
    // clicked again: none -- and ticked again, every kind back
    act(() => fireEvent.click(box));
    expect(state()).toEqual([false, false, 0]);
    expect(useShown.getState().hiddenCmds.size).toBe(0);
    act(() => fireEvent.click(box));
    expect(state()).toEqual([true, false, 8]);
    // every kind unticked, one by one: the box partly ticked, then -- the last gone -- not, the commands off
    for (const k of kinds().slice(0, 7)) act(() => fireEvent.click(k));
    expect(state()).toEqual([false, true, 1]);
    act(() => fireEvent.click(kinds()[7]));
    expect(state()).toEqual([false, false, 0]);
    expect(useShown.getState().on.commands).toBe(false);
    expect(JSON.parse(localStorage.getItem("ag-platform-chat-cmd-kinds-hidden")!)).toEqual([]);
    expect(JSON.parse(localStorage.getItem("ag-platform-chat-shown-2")!).commands).toBe(false);
    act(() => fireEvent.pointerDown(bar.querySelector("[data-shown=messages] input")!));
    expect(bar.querySelector(".fl-kinds-pop")).toBeNull();
  });

  it("folds the switches into one button's list, Commands' kinds under it, for where they don't fit on one line", () => {
    useShown.setState({ on: { messages: true, thoughts: true, commands: false, agents: false, notices: false } });
    const { page } = testPage(turns(2));
    page.draw();
    const bar = page.bar();
    const button = bar.querySelector<HTMLButtonElement>(".fl-shown-menu .fl-shown-btn")!;
    // the marks of those on, by the button's words
    expect([...button.querySelectorAll(".m")].map((n) => n.getAttribute("data-mark"))).toEqual([
      "messages",
      "thoughts",
    ]);
    expect(bar.querySelector(".fl-shown-pop")).toBeNull();
    act(() => fireEvent.click(button));
    const list = bar.querySelector<HTMLElement>(".fl-shown-pop")!;
    expect([...list.querySelectorAll(".fl-show-item")].map((n) => n.textContent)).toEqual([
      "Messages",
      "Thoughts",
      "Commands",
      "Other agents",
      "Notices",
    ]);
    const kinds = () => [
      ...list.querySelectorAll<HTMLInputElement>('.fl-show-kinds[aria-label="Kinds of command"] input'),
    ];
    expect(kinds().map((k) => k.checked)).toEqual(Array(8).fill(false)); // the commands not shown: none of their kinds
    expect(kinds().some((k) => k.disabled)).toBe(false);
    const item = (k: string) => list.querySelector<HTMLInputElement>(`.fl-show-item[data-mark=${k}] input`)!;
    act(() => fireEvent.click(item("agents")));
    act(() => fireEvent.click(item("commands")));
    expect(useShown.getState().on).toMatchObject({ agents: true, commands: true });
    expect(kinds().map((k) => k.checked)).toEqual(Array(8).fill(true));
    act(() => fireEvent.click(kinds()[0]));
    expect(useShown.getState().hiddenCmds.has("shell")).toBe(true);
    expect(item("commands").indeterminate).toBe(true);
    expect([...button.querySelectorAll(".m")].map((n) => n.getAttribute("data-mark"))).toEqual([
      "messages",
      "thoughts",
      "commands",
      "agents",
    ]);
    act(() => fireEvent.keyDown(document, { key: "Escape" }));
    expect(bar.querySelector(".fl-shown-pop")).toBeNull();
  });

  it("folds every earlier turn, or shows every turn whole, at once", () => {
    const replies = [0, 1, 2, 3].map((i) => replyOf({ kind: "text", text: `on the way ${i}` }));
    const ts = turns(5).map((t) => ({ ...t, replies: [...replies, replyOf({ kind: "text", text: "Done." })] }));
    const { page } = testPage(ts);
    const node = page.draw();
    const classes = () => drawnTurns(node).map((t) => t.className);
    expect(classes()).toEqual(["fl-turn folded", "fl-turn folded", "fl-turn folded", "fl-turn", "fl-turn on"]);
    act(() => foldsOf(page.feed.key).getState().expandAll());
    expect(classes()).toEqual(["fl-turn shown", "fl-turn shown", "fl-turn shown", "fl-turn shown", "fl-turn on"]);
    expect(node.querySelector("#fl-turn-4 .fl-more")!.textContent).toBe("−2 other messages"); // all its messages
    act(() => foldsOf(page.feed.key).getState().collapseAll());
    expect(classes()).toEqual(["fl-turn folded", "fl-turn folded", "fl-turn folded", "fl-turn folded", "fl-turn on"]);
    expect(node.querySelector("#fl-turn-4 .fl-more")!.textContent).toBe("+2 other messages");
  });
});
