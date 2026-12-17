// The start box's popup page drawing the executor picker (step 25.3): its machines, This Mac first, the folder offered
// on each and kept as typed, Move handing back the machine and folder, a refusal said. And a start box's Browse…: its
// folders asked of the panel, the one gone into the box's.
import { act, fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import type { ExecutorBoxWire, StartBoxWire } from "../list/card-wire";
import { startBox } from "./start";

/** A popup's own end of its port: what it posts kept, what the panel says handed to it by `say`. */
function popupOf() {
  const posted: unknown[] = [];
  let take: ((m: unknown) => void) | null = null;
  const self = {
    post: (m: unknown) => void posted.push(m),
    onMessage: (fn: (m: unknown) => void) => void (take = fn),
  } as unknown as LighthousePopupSelf;
  return { self, posted, say: (m: unknown) => take?.(m) };
}

const wire: ExecutorBoxWire = {
  kind: "executor",
  title: "Where Parser runs its commands · now This Mac · ~/csv",
  machines: [
    { name: "local", label: "This Mac", trouble: "", folder: "/Users/me/csv", now: true },
    { name: "vm", label: "vm", trouble: "unreachable since 5m ago", folder: "~/csv", now: false },
  ],
  machine: "local",
  folder: "/Users/me/csv",
  error: "",
};

// The popup already has the window's focus when the form opens.
beforeEach(() => vi.spyOn(document, "hasFocus").mockReturnValue(true));
afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

it("passes an empty directory through when the app supplies a default", () => {
  const p = popupOf();
  startBox(p.self);
  const app: StartBoxWire = {
    title: "New Browser",
    alone: false,
    label: "Folder",
    placeholder: "Browser app workspace",
    dir: "",
    picks: [],
    picksLabel: "Where its agents work",
    browse: "",
    runOn: "Run its agent on",
    hs: [{ value: "codex", name: "Codex", html: "" }],
    enter: "codex",
    ask: "",
    error: "",
  };
  p.say(app);
  const input = document.querySelector<HTMLInputElement>("input")!;
  expect(document.activeElement).toBe(input);
  expect(document.querySelector(".browse-btn")).toBeNull(); // (none to browse: a start on another machine)
  fireEvent.keyDown(input, { key: "Enter" });
  fireEvent.change(input, { target: { value: " ~/work " } });
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted).toEqual([{ go: { harness: "codex", dir: "" } }, { go: { harness: "codex", dir: "~/work" } }]);
});

it("browses this machine's folders: asked of the panel, the one gone into the box's, started there", async () => {
  const p = popupOf();
  startBox(p.self);
  p.say({
    title: "New agent in Ideas",
    alone: false,
    label: "Working directory",
    placeholder: "~/projects/my-project",
    dir: "~/work/gone",
    picks: [],
    picksLabel: "Where its agents work",
    browse: "/Users/me",
    runOn: "Run on",
    hs: [{ value: "claude", name: "Claude Code", html: "" }],
    enter: "claude",
    ask: "Which directory?",
    error: "",
  } satisfies StartBoxWire);
  const input = document.querySelector<HTMLInputElement>("input")!;
  const folders: Record<string, string[]> = {
    "/Users/me": ["papers", "work"],
    "/Users/me/work": ["csv", "parser"],
    "/Users/me/work/parser": [],
  };
  /** The panel's answer to each ask posted since `from`: the folders, or why not. */
  const answer = async (from: number) => {
    await act(async () => {
      for (const m of p.posted.slice(from) as { list?: { n: number; dir: string } }[]) {
        if (!m.list) continue;
        const got = folders[m.list.dir];
        p.say({
          listed: got
            ? { n: m.list.n, got: { dir: m.list.dir, folders: got, more: false } }
            : { n: m.list.n, error: `${m.list.dir} is not a directory` },
        });
        await Promise.resolve();
      }
    });
  };
  fireEvent.click(document.querySelector(".browse-btn")!);
  // the folder the box says is gone: the one above it shown, the box left as it was
  for (let i = 0; i < 2; i++) await answer(p.posted.length - 1);
  expect(p.posted).toEqual([{ list: { n: 1, dir: "/Users/me/work/gone" } }, { list: { n: 2, dir: "/Users/me/work" } }]);
  expect(document.querySelector(".browse .b-at")?.textContent).toBe("~/work");
  expect([...document.querySelectorAll(".browse .b-dir")].map((b) => b.textContent)).toEqual(["csv", "parser"]);
  expect(input.value).toBe("~/work/gone");
  // into one: listed, and the box's; up: the one above
  fireEvent.click([...document.querySelectorAll<HTMLButtonElement>(".browse .b-dir")][1]);
  await answer(2);
  expect(input.value).toBe("~/work/parser");
  expect(document.querySelector(".browse .b-none")?.textContent).toBe("No folders in it");
  fireEvent.click(document.querySelector(".browse .b-up")!);
  await answer(3);
  expect(input.value).toBe("~/work");
  fireEvent.click(document.querySelector(".browse .b-up")!);
  await answer(4);
  expect(input.value).toBe("~");
  expect([...document.querySelectorAll(".browse .b-dir")].map((b) => b.textContent)).toEqual(["papers", "work"]);
  fireEvent.click([...document.querySelectorAll<HTMLButtonElement>(".browse .b-dir")][0]);
  await answer(5); // (no folder there: why, said in it, the box as it was)
  expect(document.querySelector(".browse .err")?.textContent).toBe("/Users/me/papers is not a directory");
  expect(input.value).toBe("~");
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({ go: { harness: "claude", dir: "~" } });
});

describe("the executor picker", () => {
  it("offers each machine, This Mac first, a folder on each; Move hands back the machine and folder", () => {
    const p = popupOf();
    startBox(p.self);
    p.say(wire);
    const box = document.querySelector(".start-box.executor-box")!;
    const radios = [...box.querySelectorAll<HTMLButtonElement>("[role=radio]")];
    expect(radios.map((r) => r.textContent)).toEqual(["This Macnow", "vmunreachable since 5m ago"]);
    expect(radios.map((r) => r.getAttribute("aria-checked"))).toEqual(["true", "false"]);
    const input = box.querySelector<HTMLInputElement>("input")!;
    expect(input.value).toBe("/Users/me/csv");
    fireEvent.click(radios[1]);
    expect(input.value).toBe("~/csv"); // its folder's name under that machine's home
    expect(box.querySelector("label")?.firstChild?.textContent).toBe("Folder on vm");
    fireEvent.change(input, { target: { value: "~/work/csv" } });
    fireEvent.click(radios[0]);
    expect(input.value).toBe("/Users/me/csv");
    fireEvent.click(radios[1]);
    expect(input.value).toBe("~/work/csv"); // as typed, kept for that machine
    fireEvent.click(box.querySelector("button.move")!);
    expect(p.posted).toEqual([{ move: { machine: "vm", folder: "~/work/csv" } }]);
    // moving, then refused: said in it, Move again
    p.say({ busy: true, error: "" });
    expect(box.querySelector<HTMLButtonElement>("button.move")!.disabled).toBe(true);
    p.say({ busy: false, error: "Executor: machine vm is unreachable since then" });
    expect(box.querySelector(".err")?.textContent).toBe("Executor: machine vm is unreachable since then");
    // nothing typed: asked which folder, nothing handed back
    fireEvent.change(input, { target: { value: " " } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(box.querySelector(".err")?.textContent).toBe("Which folder on vm?");
    expect(p.posted).toHaveLength(1);
  });
});

it("(1.28) a remote machine picked: Browse lists its folders, and the start sends the machine and the folder there", async () => {
  const p = popupOf();
  startBox(p.self);
  const wire: StartBoxWire = {
    title: "New agent",
    alone: false,
    label: "Working directory",
    placeholder: "~/projects/my-project",
    dir: "/Users/me/work",
    picks: [],
    picksLabel: "Where its agents work",
    browse: "/Users/me",
    homes: { local: "/Users/me", vm: "/srv/home" },
    machine: "local",
    machines: [
      { value: "local", label: "This Mac", trouble: "" },
      { value: "vm", label: "vm", trouble: "" },
    ],
    runOn: "Run on",
    hs: [{ value: "claude", name: "Claude Code", html: "" }],
    enter: "claude",
    ask: "",
    error: "",
  };
  p.say(wire);
  // on This Mac, picked as This Mac: said as This Mac (never the line's), and no folder for a commands machine
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({ go: { harness: "claude", dir: "/Users/me/work", machine: "local" } });
  // a remote machine: the picker changes it, Browse lists on it, and the start names it with its folder
  fireEvent.change(document.querySelector("select")!, { target: { value: "vm" } });
  fireEvent.click(document.querySelector(".browse-btn")!);
  expect(p.posted.at(-1)).toEqual({ list: { n: 1, dir: "/srv/home", machine: "vm" } });
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({
    go: { harness: "claude", dir: "~", machine: "vm", folder: "~" },
  });
});

it("(1.28) switching machines keeps each machine's path apart, and switching back to This Mac says it", () => {
  const p = popupOf();
  startBox(p.self);
  p.say({
    title: "New agent",
    alone: false,
    label: "Working directory",
    placeholder: "~/projects/my-project",
    dir: "/Users/me/work",
    picks: [],
    picksLabel: "Where its agents work",
    browse: "/Users/me",
    homes: { local: "/Users/me", vm: "~" },
    machine: "local",
    machines: [
      { value: "local", label: "This Mac", trouble: "" },
      { value: "vm", label: "vm", trouble: "" },
    ],
    runOn: "Run on",
    hs: [{ value: "claude", name: "Claude Code", html: "" }],
    enter: "claude",
    ask: "",
    error: "",
  } as StartBoxWire);
  const select = () => document.querySelector("select")!;
  const input = () => document.querySelector<HTMLInputElement>("input")!;
  // the local path is not the remote's: switching to vm starts at its home, not This Mac's folder
  fireEvent.change(select(), { target: { value: "vm" } });
  expect(input().value).toBe("~");
  // what was typed for vm stays for vm
  fireEvent.change(input(), { target: { value: "~/work/proj" } });
  // back to This Mac: its own typed path comes back, and the start says This Mac explicitly
  fireEvent.change(select(), { target: { value: "local" } });
  expect(input().value).toBe("/Users/me/work");
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({ go: { harness: "claude", dir: "/Users/me/work", machine: "local" } });
  // and back to vm: its typed path, with the folder there
  fireEvent.change(select(), { target: { value: "vm" } });
  expect(input().value).toBe("~/work/proj");
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({
    go: { harness: "claude", dir: "~/work/proj", machine: "vm", folder: "~/work/proj" },
  });
});

it("(1.28) a full Lighthouse peer's run has no picker: its typed folder is the peer's, sent as it was", () => {
  const p = popupOf();
  startBox(p.self);
  p.say({
    title: "New agent on mac-client",
    alone: false,
    label: "Working directory",
    placeholder: "~/projects/my-project",
    dir: "/Users/me/work",
    picks: [],
    picksLabel: "Where its agents work",
    browse: "",
    runOn: "Run on",
    hs: [{ value: "claude", name: "Claude Code", html: "" }],
    enter: "claude",
    ask: "",
    error: "",
  } as StartBoxWire);
  expect(document.querySelector("select")).toBeNull();
  expect(document.querySelector(".browse-btn")).toBeNull();
  fireEvent.click(document.querySelector("button.go")!);
  expect(p.posted.at(-1)).toEqual({ go: { harness: "claude", dir: "/Users/me/work" } });
});
