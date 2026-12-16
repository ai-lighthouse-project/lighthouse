// A "+" line (AgentLine.tsx), drawn as a new tab draws its line: one click starts on the line's defaults; its chips --
// its group, where it works (the machine and the folder there, one box), its harness -- each shown only where there is
// something to say, their boxes under them, and what they pick carried to the start, never asked again.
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
const peer = { value: "galaxia:p2", label: "build-box · vm", trouble: "" };
const down = { value: "galaxia:p3", label: "laptop · mbp", trouble: "not running" };
const box = { value: "cmd:box", label: "box · commands", trouble: "" };
const where = (more: Partial<WherePicks> = {}): WherePicks => ({
  choices: [here, mac, peer, down, box],
  dir: "~/demo",
  dirs: { mac: "~/demo", "galaxia:p2": "~", "galaxia:p3": "~", "cmd:box": "~" },
  homes: { local: "/h", mac: "~", "galaxia:p2": "~", "galaxia:p3": "~", "cmd:box": "~" },
  on: { local: "local", mac: "mac", "galaxia:p2": "galaxia:p2", "galaxia:p3": "galaxia:p3", "cmd:box": "box" },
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
    expect(chip("Group")).toBeNull(); // (no groups offered: no chip)
    fireEvent.click(agent());
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "local" });
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenLastCalledWith({ harness: "claude", machine: "local" });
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
    fireEvent.change(machine, { target: { value: "galaxia:p2" } });
    expect(folder.value).toBe("~"); // (its home there: this one's folders are never its)
    expect(screen.queryByText("Where its agents work")).toBeNull();
    fireEvent.change(folder, { target: { value: "~/work/api" } });
    expect(chip("Where")!.textContent).toBe("build-box · vm · ~/work/api");
    fireEvent.keyDown(folder, { key: "Enter" });
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "galaxia:p2", dir: "~/work/api" });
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
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "galaxia:p2" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenCalledWith("~", "galaxia:p2", { group: "demo" });
    await act(async () => void fireEvent.click(await screen.findByText("proj")));
    expect((screen.getByRole("textbox", { name: "Folder" }) as HTMLInputElement).value).toBe("/home/u/proj");
    // on its own: listed for the group it runs under
    fireEvent.click(chip("Group")!);
    fireEvent.click(screen.getByRole("radio", { name: /On its own/ }));
    fireEvent.click(chip("Where")!);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenLastCalledWith("/home/u/proj", "galaxia:p2", { group: "demo", alone: true });
    // a commands machine's: by its machine's name, no group (no launch there)
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "cmd:box" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    expect(list).toHaveBeenLastCalledWith("~", "box", undefined);
    fireEvent.change(screen.getByRole("combobox", { name: "Machine" }), { target: { value: "galaxia:p2" } });
    fireEvent.click(screen.getByRole("button", { name: "Start" }));
    expect(go).toHaveBeenCalledWith({ harness: "claude", machine: "galaxia:p2", dir: "/home/u/proj", group: "self:" });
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
    expect(chip("Group")!.textContent).toBe("Demo");
    fireEvent.click(chip("Group")!);
    const groups = screen.getByRole("radiogroup", { name: "Group" });
    expect(within(groups).getByRole("radio", { name: /Demo/ }).textContent).toContain("this folder's");
    fireEvent.click(within(groups).getByRole("radio", { name: /New group/ }));
    fireEvent.click(agent());
    expect(go).not.toHaveBeenCalled(); // (no name yet)
    fireEvent.change(screen.getByRole("textbox", { name: "The new group's name" }), { target: { value: "Fresh" } });
    expect(chip("Group")!.textContent).toBe("Fresh");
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
