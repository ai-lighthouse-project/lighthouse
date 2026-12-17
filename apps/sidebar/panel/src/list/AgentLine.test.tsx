// A "+" line (AgentLine.tsx), drawn as a new tab draws its line: one click starts on the line's defaults; its choices --
// its group, where it works (the machine and the folder there, one box), its harness -- each its mark alone beside it,
// shown only where there is something to say, a click opening its drop-down, and what they pick carried to the start,
// never asked again.
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AgentLine, type ListOn } from "./AgentLine";
import type { AgentPicks, WherePicks } from "./card-wire";

afterEach(() => document.body.replaceChildren());

const here = { value: "local", label: "This Lighthouse", trouble: "" };
const mac = {
  value: "mac",
  label: "mac · a full client",
  trouble: "",
  note: "Refused at start if mac's window onto this Lighthouse has stopped",
};
const peer = { value: "lighthouse:p2", label: "build-box · vm", trouble: "" };
const down = { value: "lighthouse:p3", label: "laptop · mbp", trouble: "not running" };
const box = { value: "cmd:box", label: "box · commands", trouble: "" };
const where = (more: Partial<WherePicks> = {}): WherePicks => ({
  choices: [here, mac, peer, down, box],
  dir: "~/demo",
  dirs: { mac: "~/demo", "lighthouse:p2": "~", "lighthouse:p3": "~", "cmd:box": "~" },
  homes: { local: "/h", mac: "~", "lighthouse:p2": "~", "lighthouse:p3": "~", "cmd:box": "~" },
  on: {
    local: "local",
    mac: "mac",
    "lighthouse:p2": "lighthouse:p2",
    "lighthouse:p3": "lighthouse:p3",
    "cmd:box": "box",
  },
  picks: ["~/demo", "~/demo/sub"],
  picksLabel: "Where its agents work",
  under: "demo",
  ...more,
});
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
const line = (p: AgentPicks, list?: ListOn) => {
  const go = vi.fn();
  render(<AgentLine picks={p} text="Agent" go={go} list={list} />);
  return go;
};
const chip = (name: string) => screen.queryByRole("button", { name: new RegExp(`^${name}: `) });
const agent = () => screen.getByRole("menuitem", { name: "Agent" });

describe("a new agent's line", () => {
  it("starts on its defaults in one click: its harness, This Lighthouse, the place's folder (said by none)", () => {
    const go = line(picks({ where: where() }));
    expect(chip("Where")!.textContent).toBe("~/demo");
    expect(chip("Harness")!.textContent).toBe("Claude Code");
    expect(chip("Context Group")).toBeNull(); // (no groups offered: no chip)
    fireEvent.click(agent());
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "local" });
    // each choice its mark alone, what it says its name and its tip; Start at the foot of the one open
    expect(chip("Where")!.getAttribute("title")).toBe("Where: ~/demo");
    expect(chip("Where")!.getAttribute("aria-haspopup")).toBe("true");
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
    fireEvent.click(chip("Where")!);
    expect(chip("Where")!.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "local" });
    fireEvent.click(chip("Where")!);
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
  });

  it("puts the machine and the folder in one box: another Lighthouse runs it in the folder picked there, at once", () => {
    const go = line(picks({ where: where() }));
    fireEvent.click(chip("Where")!);
    const machine = screen.getByRole("combobox", { name: "Machine" }) as HTMLSelectElement;
    expect([...machine.options].map((o) => [o.text, o.disabled])).toEqual([
      ["This Lighthouse", false],
      ["mac · a full client", false],
      ["build-box · vm", false],
      ["laptop · mbp · not running", true],
      ["box · commands", false],
    ]);
    const folder = screen.getByRole("textbox", { name: "Folder" }) as HTMLInputElement;
    expect(folder.value).toBe("~/demo");
    expect(screen.getByText("Where its agents work")).toBeTruthy(); // (this Lighthouse's alone)
    expect(screen.queryByRole("button", { name: "Browse…" })).toBeNull(); // (nothing to list them: none)
    fireEvent.change(machine, { target: { value: "lighthouse:p2" } });
    expect(folder.value).toBe("~"); // (its home there: this one's folders are never its)
    expect(screen.queryByText("Where its agents work")).toBeNull();
    fireEvent.change(folder, { target: { value: "~/work/api" } });
    expect(chip("Where")!.textContent).toBe("build-box · vm · ~/work/api");
    fireEvent.keyDown(folder, { key: "Enter" });
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "lighthouse:p2", dir: "~/work/api" });
  });

  it("says a machine its commands alone run on as its commands, the agent here; a folder typed here as said", () => {
    const go = line(picks({ where: where() }));
    fireEvent.click(chip("Where")!);
    const machine = screen.getByRole("combobox", { name: "Machine" });
    const folder = screen.getByRole("textbox", { name: "Folder" }) as HTMLInputElement;
    fireEvent.change(machine, { target: { value: "cmd:box" } });
    fireEvent.change(folder, { target: { value: "/srv/build" } });
    fireEvent.click(agent());
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "local", commands: "box", dir: "/srv/build" });
    // a full client: what may come of picking it said under the box; this Lighthouse again, its own folder kept
    fireEvent.change(machine, { target: { value: "mac" } });
    expect(document.body.textContent).toContain("Refused at start if mac's window onto this Lighthouse has stopped");
    fireEvent.change(machine, { target: { value: "local" } });
    expect(folder.value).toBe("~/demo");
    fireEvent.click(screen.getByRole("button", { name: /^sub/ })); // (one its agents work in)
    fireEvent.click(agent());
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "local", dir: "~/demo/sub" });
  });

  it("browses the machine picked: another Lighthouse's folders asked for the start's group", async () => {
    const list = vi.fn<ListOn>(async (dir) => ({ dir: dir === "~" ? "/home/u" : dir, folders: ["proj"], more: false }));
    const go = line(
      picks({
        where: where(),
        groups: [
          { value: "demo", label: "Demo" },
          { value: "self:", label: "On its own" },
        ],
        group: "demo",
      }),
      list,
    );
    fireEvent.click(chip("Where")!);
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "lighthouse:p2" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenCalledWith("~", "lighthouse:p2", { group: "demo" });
    await act(async () => void fireEvent.click(await screen.findByText("proj")));
    expect((screen.getByRole("textbox", { name: "Folder" }) as HTMLInputElement).value).toBe("/home/u/proj");
    // on its own: listed for the group it runs under
    fireEvent.click(chip("Context Group")!);
    fireEvent.click(screen.getByRole("radio", { name: /On its own/ }));
    fireEvent.click(chip("Where")!);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenLastCalledWith("/home/u/proj", "lighthouse:p2", { group: "demo", alone: true });
    // a commands machine's: by its machine's name, no group (no launch there)
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "cmd:box" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenLastCalledWith("~", "box", undefined);
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "lighthouse:p2" } });
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenCalledWith({
      harness: "claude",
      machine: "lighthouse:p2",
      dir: "/home/u/proj",
      group: "self:",
    });
  });

  it("keeps a full client's own choice of where its commands run, inside Where: this Lighthouse, or any other", () => {
    const vmCmd = { value: "vm", label: "vm · a backend-only client", trouble: "" };
    const go = line(picks({ where: where(), commands: [here, mac, vmCmd] }));
    fireEvent.click(chip("Where")!);
    expect(screen.queryByRole("combobox", { name: "Its commands on" })).toBeNull(); // (here: its commands here)
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "mac" } });
    const commands = screen.getByRole("combobox", { name: "Its commands on" }) as HTMLSelectElement;
    expect([...commands.options].map((o) => o.text)).toEqual([
      "Same as it runs on",
      "This Lighthouse",
      "mac · a full client",
      "vm · a backend-only client",
    ]);
    expect(commands.value).toBe("");
    fireEvent.change(commands, { target: { value: "local" } });
    expect(chip("Where")!.textContent).toBe("mac · a full client · ~/demo · its commands on This Lighthouse");
    fireEvent.click(agent()); // (its folder there as the platform gives it: not sent)
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "mac", commands: "local" });
    fireEvent.change(screen.getByRole("textbox", { name: "Folder" }), { target: { value: "~/elsewhere" } });
    fireEvent.change(commands, { target: { value: "vm" } });
    fireEvent.click(agent());
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "mac", commands: "vm", dir: "~/elsewhere" });
    fireEvent.change(commands, { target: { value: "mac" } }); // (where it runs: as "same")
    fireEvent.click(agent());
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "mac", dir: "~/elsewhere" });
    // another machine picked: its commands where it runs again, and no such choice for another Lighthouse or a
    // commands machine
    fireEvent.change(commands, { target: { value: "local" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "lighthouse:p2" } });
    expect(screen.queryByRole("combobox", { name: "Its commands on" })).toBeNull();
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "mac" } });
    expect((screen.getByRole("combobox", { name: "Its commands on" }) as HTMLSelectElement).value).toBe("");
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "cmd:box" } });
    expect(screen.queryByRole("combobox", { name: "Its commands on" })).toBeNull();
  });

  it("browses another Lighthouse for a line on its own from the first (the list head's) as on its own", async () => {
    const list = vi.fn<ListOn>(async (dir) => ({ dir: dir === "~" ? "/home/u" : dir, folders: [], more: false }));
    line(picks({ where: where({ alone: true }) }), list);
    fireEvent.click(chip("Where")!);
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "lighthouse:p2" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenCalledWith("~", "lighthouse:p2", { group: "demo", alone: true });
  });

  it("offers no Browse of another Lighthouse for a new group, which shares none yet: said so, its folder typed", async () => {
    const list = vi.fn<ListOn>(async (dir) => ({ dir, folders: [], more: false }));
    const go = line(
      picks({
        where: where(),
        groups: [
          { value: "demo", label: "Demo" },
          { value: "new:", label: "New group…" },
        ],
        group: "demo",
      }),
      list,
    );
    fireEvent.click(chip("Context Group")!);
    fireEvent.click(screen.getByRole("radio", { name: /New group/ }));
    fireEvent.change(screen.getByRole("textbox", { name: "The new group's name" }), { target: { value: "Fresh" } });
    fireEvent.click(chip("Where")!);
    expect(screen.getByRole("button", { name: "Browse…" })).toBeTruthy(); // (this Lighthouse's: as ever)
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "lighthouse:p2" } });
    expect(screen.queryByRole("button", { name: "Browse…" })).toBeNull();
    expect(document.body.textContent).toContain("a new group shares none yet");
    fireEvent.change(screen.getByRole("textbox", { name: "Folder" }), { target: { value: "~/work" } });
    fireEvent.click(agent());
    expect(go).toHaveBeenCalledWith({
      harness: "claude",
      machine: "lighthouse:p2",
      dir: "~/work",
      group: "new:",
      newGroup: "Fresh",
    });
    // an existing group picked again: its Browse back
    fireEvent.click(chip("Context Group")!);
    fireEvent.click(screen.getByRole("radio", { name: /Demo/ }));
    fireEvent.click(chip("Where")!);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenCalledWith("~/work", "lighthouse:p2", { group: "demo" });
  });

  it("asks for a folder where none is known: its box opened, nothing started", () => {
    const go = line(picks({ where: where({ dir: "" }) }));
    expect(chip("Where")!.textContent).toBe("Choose a folder");
    fireEvent.click(agent());
    expect(go).not.toHaveBeenCalled();
    expect(screen.getByRole("textbox", { name: "Folder" })).toBeTruthy();
  });

  it("picks its group and harness from their chips; a new group named before it starts", () => {
    const go = line(
      picks({
        where: where(),
        groups: [
          { value: "demo", label: "Demo" },
          { value: "side", label: "Side" },
          { value: "new:", label: "New group…" },
        ],
        group: "demo",
      }),
    );
    expect(chip("Context Group")!.textContent).toBe("Demo");
    fireEvent.click(chip("Context Group")!);
    const groups = screen.getByRole("radiogroup", { name: "Context Group" });
    expect(within(groups).getByRole("radio", { name: /Demo/ }).textContent).toContain("this folder's");
    fireEvent.click(within(groups).getByRole("radio", { name: /New group/ }));
    fireEvent.click(agent());
    expect(go).not.toHaveBeenCalled(); // (no name yet)
    fireEvent.change(screen.getByRole("textbox", { name: "The new group's name" }), { target: { value: "Fresh" } });
    expect(chip("Context Group")!.textContent).toBe("Fresh");
    fireEvent.click(chip("Harness")!);
    fireEvent.click(screen.getByRole("radio", { name: "Codex" }));
    expect(chip("Harness")!.textContent).toBe("Codex");
    fireEvent.click(agent());
    expect(go).toHaveBeenCalledWith({ harness: "codex", machine: "local", group: "new:", newGroup: "Fresh" });
  });

  it("a line with no folder to pick: the coordinator agent's harness alone; an app's Runs on alone", () => {
    const go = line(picks({ machines: [], commands: [], harnessLabel: "Coordinator agent's harness" }));
    expect(chip("Where")).toBeNull();
    expect(chip("Coordinator agent's harness")!.textContent).toBe("Claude Code");
    expect(screen.queryByRole("button", { name: "Start" })).toBeNull();
    fireEvent.click(agent());
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "local" });
    document.body.replaceChildren();
    const app = line({ harnesses: [], machines: [here, mac], harness: "", machine: "local", mark: "" });
    expect(chip("Harness")).toBeNull();
    fireEvent.click(chip("Runs on")!);
    fireEvent.click(screen.getByRole("radio", { name: /mac · a full client/ }));
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(app).toHaveBeenCalledWith({ harness: "", machine: "mac" });
  });
});
