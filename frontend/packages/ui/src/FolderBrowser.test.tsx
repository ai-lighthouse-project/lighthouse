// The folder browser (a start box's Browse…): paths as typed made full, docs.listing's answer made a folder's folders
// (files and hidden ones left out), the folder the box says opened (else the nearest above it), a folder gone into
// picked, the keys walking the list.
import { act, fireEvent, render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FolderBrowser, fullPath, listVia, parentOf, type ListFolders } from "./FolderBrowser";

describe("paths", () => {
  it("makes what is typed a full path: ~ the home folder, a relative path under it", () => {
    expect(fullPath("", "/Users/me")).toBe("/Users/me");
    expect(fullPath("~", "/Users/me/")).toBe("/Users/me");
    expect(fullPath(" ~/work/csv/ ", "/Users/me")).toBe("/Users/me/work/csv");
    expect(fullPath("work//csv", "/Users/me")).toBe("/Users/me/work/csv");
    expect(fullPath("/", "/Users/me")).toBe("/");
    expect(parentOf("/Users/me")).toBe("/Users");
    expect(parentOf("/Users")).toBe("/");
    expect(parentOf("/")).toBe("/");
  });
});

describe("listVia", () => {
  it("asks docs.listing under / and keeps the folders alone, hidden ones out, in name order", async () => {
    const listing = vi.fn(async () => ({
      entries: [
        { name: "b.txt", dir: false },
        { name: "Zeta", dir: true },
        { name: ".git", dir: true },
        { name: "alpha", dir: true },
        { name: "v10", dir: true },
        { name: "v9", dir: true },
      ],
      more: true,
    }));
    expect(await listVia(listing)("/w")).toEqual({ dir: "/w", folders: ["alpha", "v9", "v10", "Zeta"], more: true });
    expect(listing).toHaveBeenCalledWith("/w", "/");
  });
  it("refuses an answer with no entries", async () => {
    await expect(listVia(async () => ({ error: "x" }))("/w")).rejects.toThrow("/w: no listing");
  });
});

describe("the browser", () => {
  const disk: Record<string, string[]> = {
    "/Users/me": ["papers", "work"],
    "/Users/me/work": ["csv", "parser"],
    "/Users/me/work/csv": [],
    "/Users/me/work/parser": [],
  };
  const list: ListFolders = async (dir) => {
    if (!disk[dir]) throw new Error(`${dir} is not a directory`);
    return { dir, folders: disk[dir], more: false };
  };
  const flush = () => act(async () => void (await new Promise((r) => setTimeout(r, 0))));

  it("opens at the nearest folder there is, picking none; a click goes in and picks it; ↑ goes up", async () => {
    const onPick = vi.fn();
    const { container } = render(<FolderBrowser from="~/work/new-one" home="/Users/me" list={list} onPick={onPick} />);
    await flush();
    expect(container.querySelector(".b-at")!.textContent).toBe("~/work");
    const names = () => [...container.querySelectorAll(".b-dir")].map((b) => b.textContent);
    expect(names()).toEqual(["csv", "parser"]);
    expect(onPick).not.toHaveBeenCalled();
    fireEvent.click(container.querySelectorAll(".b-dir")[0]);
    await flush();
    expect(onPick).toHaveBeenLastCalledWith("~/work/csv");
    expect(container.querySelector(".b-none")!.textContent).toBe("No folders in it");
    fireEvent.click(container.querySelector(".b-up")!);
    await flush();
    fireEvent.click(container.querySelector(".b-up")!);
    await flush();
    expect(onPick).toHaveBeenLastCalledWith("~");
    expect(names()).toEqual(["papers", "work"]);
  });

  it("walks the list by keys: ↓ ↑ between folders, → into one, ← up", async () => {
    const onPick = vi.fn();
    const { container } = render(<FolderBrowser from="~/work" home="/Users/me" list={list} onPick={onPick} />);
    await flush();
    const dirs = () => [...container.querySelectorAll<HTMLButtonElement>(".b-dir")];
    dirs()[0].focus();
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(dirs()[1]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" }); // (round to the first)
    expect(document.activeElement).toBe(dirs()[0]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowRight" });
    await flush();
    expect(onPick).toHaveBeenLastCalledWith("~/work/csv");
    fireEvent.keyDown(container.querySelector(".b-list")!, { key: "ArrowLeft" });
    await flush();
    expect(onPick).toHaveBeenLastCalledWith("~/work");
  });

  it("says why where no folder can be read", async () => {
    const { container } = render(
      <FolderBrowser
        from="/x"
        home="/nowhere"
        list={async (d) => Promise.reject(new Error(`no permission to read ${d}`))}
        onPick={() => {}}
      />,
    );
    await flush();
    expect(container.querySelector(".err")!.textContent).toBe("no permission to read /x");
    expect(container.querySelector<HTMLButtonElement>(".b-up")!.disabled).toBe(true);
  });
});
