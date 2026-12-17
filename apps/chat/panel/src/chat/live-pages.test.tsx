// A ```html block runs as a page (@lighthouse/ui's html-blocks.ts) only where Chat draws the agent's own reply to the user
// -- the turn's replies and a subagent's -- never in what it thought, a subagent's report or another session's message.
import { act } from "@testing-library/react";
import { beforeAll, beforeEach, expect, it } from "vitest";
import { actorOf, gathererOf, homeOf, replyOf } from "../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import { ACTOR, AT, showEveryKind, testPage, turn } from "./testing";

beforeAll(() => loadVendored());
beforeEach(() => showEveryKind());

it("runs a ```html block only in the agent's own reply and a subagent's: never a thought, a report or a peer's", async () => {
  const block = "```html\n<p>a page</p>\n```";
  const sub = actorOf("a1b2c3d4-0000", { avatar: "animal/owl", name: { text: "Counter", by: "user" } });
  const t = turn(0, {
    replies: [
      replyOf({ kind: "thinking", texts: [block] }),
      replyOf({ kind: "report", text: block, name: "counter" }),
      replyOf({ kind: "peer", text: block, name: "Bob" }),
      replyOf({ kind: "subagent", id: sub.channel, name: "Draw it", text: block }),
      replyOf({ kind: "text", text: "Here it is:\n\n" + block }),
    ],
  });
  const { page } = testPage([t], {
    home: homeOf({ now: AT, gatherers: [gathererOf("g", { agents: [ACTOR, sub] })] }),
  });
  const node = page.draw();
  act(() => node.querySelector<HTMLButtonElement>("#fl-turn-0 .fl-more")!.click()); // (its earlier messages shown)
  await act(async () => {
    await new Promise((r) => requestAnimationFrame(r)); // (blocks drawn before the frame was in the document)
  });
  const pages = (el: Element) => el.querySelectorAll("iframe.md-html-frame").length;
  for (const id of ["#fl-r-0-0", "#fl-r-0-1", "#fl-r-0-2"]) {
    expect(node.querySelector(id)!.querySelector(".md-html .code-box")).not.toBeNull(); // (its code, shown)
    expect(pages(node.querySelector(id)!)).toBe(0);
  }
  expect(pages(node.querySelector(".fl-sub")!)).toBe(1);
  expect(pages(node.querySelector("#fl-m-0-4")!)).toBe(1); // (the turn's main reply)
});
