// Where's box (WhereBox.tsx): the machine and the folder there, each machine keeping its own folder, Browse… walking the
// machine picked -- and a folder gone into on one machine whose listing comes back after another was picked (or the
// box closed) put nowhere: the box stays on the machine picked now, its folder as it was.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Listed, ListFolders } from "./FolderBrowser";
import { WhereBox, type Where } from "./WhereBox";

afterEach(() => document.body.replaceChildren());

const choices = [
  { value: "local", label: "This Lighthouse" },
  { value: "peer", label: "Other Lighthouse" },
  { value: "vm", label: "vm · commands", trouble: "unreachable" },
];

/** Its box drawn as a drawer holds it, `changes` each of its changes. */
function Drawn({ listOn, changes }: { listOn: (m: string) => ListFolders; changes: Where[] }) {
  const [w, setW] = useState<Where>({ machine: "local", dir: "~/demo" });
  return (
    <WhereBox
      choices={choices}
      value={w}
      onChange={(next) => {
        changes.push(next);
        setW(next);
      }}
      dirOn={(m) => (m === "local" ? "~/demo" : "~")}
      homeOn={(m) => (m === "local" ? "/h" : "~")}
      listOn={listOn}
      picksOn={(m) => (m === "local" ? ["~/demo", "~/demo/sub"] : [])}
    />
  );
}
const machine = () => screen.getByRole("combobox", { name: "Machine" }) as HTMLSelectElement;
const folder = () => screen.getByRole("textbox", { name: "Folder" }) as HTMLInputElement;

describe("Where's box", () => {
  it("keeps each machine's own folder, one with trouble said and not to be picked, the folders a click away its own", () => {
    const changes: Where[] = [];
    render(<Drawn listOn={() => async (d) => ({ dir: d, folders: [], more: false })} changes={changes} />);
    expect([...machine().options].map((o) => [o.text, o.disabled])).toEqual([
      ["This Lighthouse", false],
      ["Other Lighthouse", false],
      ["vm · commands · unreachable", true],
    ]);
    expect(screen.getByText("Where its agents work")).toBeTruthy();
    fireEvent.change(folder(), { target: { value: "~/demo/x" } });
    fireEvent.change(machine(), { target: { value: "peer" } });
    expect(folder().value).toBe("~");
    expect(screen.queryByText("Where its agents work")).toBeNull();
    fireEvent.change(machine(), { target: { value: "local" } });
    expect(folder().value).toBe("~/demo/x");
  });

  it("puts a folder whose listing comes back late nowhere once another machine is picked", async () => {
    let late: (got: Listed) => void = () => {};
    const listOn = vi.fn((m: string): ListFolders => async (d) => {
      if (m === "peer" && d === "/home/u/proj") return new Promise<Listed>((ok) => (late = ok));
      return { dir: d === "~" ? "/home/u" : d, folders: m === "peer" ? ["proj"] : ["api"], more: false };
    });
    const changes: Where[] = [];
    render(<Drawn listOn={listOn} changes={changes} />);
    fireEvent.change(machine(), { target: { value: "peer" } });
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    await act(async () => void fireEvent.click(await screen.findByText("proj"))); // (its listing on its way)
    fireEvent.change(machine(), { target: { value: "local" } }); // another machine picked meanwhile
    const before = changes.length;
    await act(async () => late({ dir: "/home/u/proj", folders: [], more: false }));
    expect(changes.length).toBe(before); // (nothing put)
    expect(machine().value).toBe("local");
    expect(folder().value).toBe("~/demo");
  });

  it("puts nothing from a listing that comes back after the box is closed", async () => {
    let late: (got: Listed) => void = () => {};
    const changes: Where[] = [];
    const listOn = (): ListFolders => async (d) =>
      d === "/h/demo/api" ? new Promise<Listed>((ok) => (late = ok)) : { dir: d, folders: ["api"], more: false };
    const { unmount } = render(<Drawn listOn={listOn} changes={changes} />);
    await act(async () => void fireEvent.click(screen.getByRole("button", { name: "Browse…" })));
    await act(async () => void fireEvent.click(await screen.findByText("api")));
    unmount();
    await act(async () => late({ dir: "/h/demo/api", folders: [], more: false }));
    expect(changes).toEqual([]);
  });
});
