// (step 36's 3a) An actor's view taken as patches (@lighthouse/turns' patch.ts, watch.ts) draws what the whole view would:
// under any switches a pane has -- two panes of the same actor, one showing every kind and one messages alone -- each
// view of a working agent's turn as it grows (replies of every kind, a message from another actor, the turn's end).
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { loadVendored } from "@lighthouse/ui/testing";
import { Patches, patched, type Frame } from "@lighthouse/turns/patch";
import { replyOf } from "../core/api/testing";
import { filesClient } from "./files";
import { useShown } from "./shown";
import { AT, chatView, now, testPage, turn } from "./testing";
import type { ChatView, Turn } from "./types";

const NOW = AT + 3600;
beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW * 1000);
  localStorage.clear();
  filesClient.clear();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

/** A working agent's turn as it grows: each view the backend would make of it, one after another. */
function growing(): ChatView[] {
  const said = [
    replyOf({ kind: "text", text: "Looking.", message_type: "progress_update" }),
    replyOf({ kind: "thinking", texts: ["Which file?"] }),
    replyOf({
      kind: "received",
      text: "From the coordinator: go on.",
      sender: { from: "coordinator", id: "c", name: null, text: "go on." },
    }),
    replyOf({ kind: "text", text: "**Done**: the chart is wider.", message_type: "persistent_message" }),
    replyOf({ kind: "text", text: "All of it is pushed." }),
  ];
  const out: ChatView[] = [];
  for (let k = 0; k <= said.length; k++) {
    const turns: Turn[] = [
      turn(0, { replies: [replyOf({ kind: "text", text: "Hi." })] }),
      turn(1, { replies: said.slice(0, k) }),
    ];
    out.push(chatView(turns, { current: now(turns, k < said.length ? "working" : "done") }));
  }
  return out;
}

/** The conversation as a pane draws `view`, its switches `switches`: its text and its turns' classes. */
type Switches = Pick<ReturnType<typeof useShown.getState>, "on" | "hiddenCmds" | "hiddenMsgs">;
function drawn(view: ChatView, switches: Switches): string {
  useShown.setState(switches);
  const { page } = testPage(view.turns, { view });
  const node = page.draw();
  const out = [...node.querySelectorAll(".fl-turn")].map((t) => `${t.className}|${t.textContent}`).join("\n");
  document.body.replaceChildren();
  return out;
}

const EVERY: Switches = {
  on: { messages: true, thoughts: true, commands: false, agents: true, notices: true },
  hiddenCmds: new Set(),
  hiddenMsgs: new Set(),
};
const MESSAGES: Switches = {
  on: { messages: true, thoughts: false, commands: false, agents: false, notices: false },
  hiddenCmds: new Set(),
  hiddenMsgs: new Set(["progress_update" as const]),
};

describe("a view taken as patches", () => {
  it("draws what the whole view would, in two panes of the same agent with different switches", () => {
    const vs = growing();
    const p = new Patches();
    let at: Record<string, unknown> | null = null;
    for (const v of vs) {
      const f = JSON.parse(JSON.stringify(p.next(v as unknown as Record<string, unknown>))) as Frame;
      at = "view" in f ? f.view : patched(at!, f.patch);
      const taken = at as unknown as ChatView;
      for (const switches of [EVERY, MESSAGES]) expect(drawn(taken, switches)).toEqual(drawn(v, switches));
    }
    expect(drawn(at as unknown as ChatView, EVERY)).not.toEqual(drawn(at as unknown as ChatView, MESSAGES)); // (the panes differ)
  });
});
