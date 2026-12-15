// A "+" line and its "…" form (AgentLine.tsx, StartMore.tsx): one click starts on the line's defaults; the form's rows
// -- its group, (step 34b) the Lighthouse instance it runs on and the one its commands run on -- each shown only where
// there is something to choose, and what they pick carried to the start.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentLine } from "./AgentLine";
import type { AgentPicks } from "./card-wire";

afterEach(() => document.body.replaceChildren());

const here = { value: "local", label: "This Lighthouse", trouble: "" };
const mac = {
  value: "mac",
  label: "mac · a full client",
  trouble: "",
  note: "Refused at start if mac's window onto this Lighthouse has stopped",
};
const box = { value: "box", label: "box · a backend-only client", trouble: "unreachable since 10:04" };
const picks = (more: Partial<AgentPicks> = {}): AgentPicks => ({
  harnesses: [
    { value: "claude", label: "Claude Code", html: "" },
    { value: "codex", label: "Codex", html: "" },
  ],
  machines: [here],
  commands: [here],
  harness: "claude",
  machine: "local",
  ...more,
});
const line = (p: AgentPicks) => {
  const go = vi.fn();
  render(<AgentLine picks={p} text="Agent" go={go} />);
  return go;
};
const more = () => screen.queryByRole("button", { name: "More: where it starts" });

describe("a new agent's line (step 34b)", () => {
  it("has no machine drop-down on the line, and no '…' with nothing to choose: one click, This Lighthouse", () => {
    const go = line(picks());
    expect(screen.queryByRole("combobox", { name: "Runs on" })).toBeNull();
    expect(screen.getAllByRole("combobox").map((c) => c.getAttribute("aria-label"))).toEqual(["Harness"]);
    expect(more()).toBeNull();
    fireEvent.click(screen.getByRole("menuitem", { name: "Agent" }));
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "local" });
  });

  it("puts where it runs and where its commands run in its '…' form, by instance, each its default first", () => {
    const go = line(picks({ machines: [here, mac], commands: [here, mac, box] }));
    fireEvent.click(more()!);
    const form = screen.getByRole("group", { name: "Start with" });
    const runs = within(form).getByRole("combobox", { name: "Runs on" }) as HTMLSelectElement;
    const commands = within(form).getByRole("combobox", { name: "Its commands on" }) as HTMLSelectElement;
    expect([...runs.options].map((o) => o.text)).toEqual(["This Lighthouse", "mac · a full client"]);
    expect([...commands.options].map((o) => o.text)).toEqual([
      "Same as it runs on",
      "This Lighthouse",
      "mac · a full client",
      "box · a backend-only client · unreachable since 10:04",
    ]);
    expect([runs.value, commands.value]).toEqual(["local", ""]);
    expect(within(form).queryByRole("combobox", { name: "Group" })).toBeNull(); // (no groups offered: no row)
    // a full client picked: what may come of it said under the row
    expect(form.textContent).not.toContain("Refused at start");
    fireEvent.change(runs, { target: { value: "mac" } });
    expect(form.textContent).toContain("Refused at start if mac's window onto this Lighthouse has stopped");
    fireEvent.change(commands, { target: { value: "local" } });
    fireEvent.click(within(form).getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "mac", commands: "local" });
    // its commands picked where it runs: as "same"
    fireEvent.change(commands, { target: { value: "mac" } });
    fireEvent.click(screen.getByRole("menuitem", { name: "Agent" }));
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "mac" });
  });

  it("hides a row with nothing to choose: its commands' alone when it runs on this Lighthouse only", () => {
    line(picks({ commands: [here, box] }));
    fireEvent.click(more()!);
    expect(screen.queryByRole("combobox", { name: "Runs on" })).toBeNull();
    expect(screen.getByRole("combobox", { name: "Its commands on" })).toBeTruthy();
  });

  it("keeps the group row first, its rows after it", () => {
    line(picks({ machines: [here, mac], groups: [{ value: "g", label: "G" }], group: "g" }));
    fireEvent.click(more()!);
    const labels = [...screen.getByRole("group", { name: "Start with" }).querySelectorAll("select")].map((s) =>
      s.getAttribute("aria-label"),
    );
    expect(labels).toEqual(["Group", "Runs on"]);
  });

  it("an app's line: no harness, its '…' with Runs on alone", () => {
    const go = line({ harnesses: [], machines: [here, mac], harness: "", machine: "local", mark: "" });
    expect(screen.queryAllByRole("combobox")).toEqual([]);
    fireEvent.click(more()!);
    fireEvent.change(screen.getByRole("combobox", { name: "Runs on" }), { target: { value: "mac" } });
    expect(screen.queryByRole("combobox", { name: "Its commands on" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenCalledWith({ harness: "", machine: "mac" });
  });
});
