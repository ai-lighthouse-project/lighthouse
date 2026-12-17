// What the page answers of a panel's calls (calls.ts): every `ui` call of the definition (@lighthouse/protocol's CALLS) is
// answered one way -- by the page, by the kit itself, or over the panel's own connection -- and every call for both
// sides goes over that connection: the page answers none of them.
import { describe, expect, it } from "vitest";
import { ANSWERS, KIT_ANSWERS, ON_SOCKET, PUSHED, SYSTEM_UI, isCall } from "./calls";
import { CALLS, SYSTEM } from "@lighthouse/protocol";

describe("the page's answers to a panel's calls", () => {
  it("answer each of the definition's `ui` calls one way, none a stream but a popup (its items pushed after)", () => {
    for (const [name, c] of Object.entries(CALLS)) {
      if (c.where !== "panel") continue;
      const how = [name in ANSWERS, KIT_ANSWERS.has(name), ON_SOCKET.has(name)].filter(Boolean);
      expect(how, name).toHaveLength(1);
      if (name in ANSWERS) expect(c.stream, name).toBe(PUSHED.has(name));
    }
    expect([...PUSHED]).toEqual(["ui.popup"]);
    // the system tier's, an agent pane's: each answered one way too
    expect(SYSTEM_UI.length).toBeGreaterThan(0);
    for (const name of SYSTEM_UI) {
      const how = [name in ANSWERS, KIT_ANSWERS.has(name)].filter(Boolean);
      expect(how, name).toHaveLength(1);
      if (name in ANSWERS) expect(SYSTEM[name].stream, name).toBe(false);
    }
  });

  it("send every call for both sides over the panel's connection, and answer only `ui` calls", () => {
    for (const [name, c] of Object.entries(CALLS)) if (c.where === "both") expect(ON_SOCKET.has(name), name).toBe(true);
    for (const name of Object.keys(ANSWERS)) {
      expect(CALLS[name] || SYSTEM[name], name).toBeDefined();
      expect(name.startsWith("ui."), name).toBe(true);
      expect(isCall(name), name).toBe(true);
    }
    expect(isCall("agents.send")).toBe(false); // (over the connection)
    expect(isCall("docs.listing")).toBe(false);
    expect(isCall("ui.on_message")).toBe(false);
    expect(isCall("ui.theme")).toBe(false); // (the kit's own)
  });
});
