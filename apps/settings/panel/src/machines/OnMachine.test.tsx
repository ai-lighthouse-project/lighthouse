// Settings' Galaxias, the folders looked through (step 34; OnMachine.tsx): each machine's Lighthouse folders in one line
// -- this one's as kept, with this Lighthouse's own; another's, the defaults where none are said -- and changed
// (machines.folders).
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fakeGalaxia } from "../testing";
import { GalaxiasPage } from "./GalaxiasPage";
import { showing, useMachines } from "./store";
import { FOLDERS, type Found, type Listed } from "./types";

const LISTED: Listed[] = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/Users/u/.galaxia" },
  {
    name: "box",
    reach: ["ssh", "box", "python3"],
    home: "~/.galaxia-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/b/.galaxia-node",
    used: false,
    folders: ["~/g"],
  },
  {
    name: "vm",
    reach: ["ssh", "vm", "python3"],
    home: "~/.galaxia-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/u/.galaxia-node",
  },
];
const FOUND: Found[] = [
  {
    machine: "local",
    folders: ["~/.galaxia"],
    host: "mac",
    user: "u",
    found: [
      {
        kind: "server",
        path: "/Users/u/.galaxia",
        running: true,
        id: "me",
        address: "http://127.0.0.1:4200",
        this: true,
      },
      {
        kind: "server",
        path: "/Users/u/.galaxia-2",
        running: true,
        id: "two",
        address: "http://127.0.0.1:4300",
        port: 4300,
      },
      {
        kind: "client",
        path: "/Users/u/.galaxia-clients/vm",
        running: true,
        server: "vm",
        as: "mac",
        page: "http://127.0.0.1:58698",
        server_id: "vmhome",
      },
    ],
    said: [],
    error: null,
  },
  {
    machine: "vm",
    folders: ["~/.galaxia"],
    host: "instance-1",
    user: "u",
    found: [
      {
        kind: "server",
        path: "/home/u/.galaxia",
        running: true,
        id: "vmhome",
        address: "http://127.0.0.1:4200",
        port: 4200,
      },
      { kind: "server", path: "/home/u/.galaxia-old", running: false, id: "old", port: 4210 },
    ],
    said: [],
    error: null,
  },
];
const PLANNED = { what: "x", machine: "vm", folder: "/f", port: 4210, command: "the exact command" };

function page(answers: Record<string, unknown> = {}) {
  const fake = fakeGalaxia({
    "machines.list": LISTED,
    "machines.details": [],
    "machines.jobs": [],
    "machines.servers": [],
    "machines.folders": (a: { name: string; folders?: string[] }) =>
      a.folders ? (a.folders.length ? a.folders : FOLDERS) : a.name === "local" ? ["~/.galaxia", "/opt/g"] : FOLDERS,
    "machines.instances": FOUND,
    "machines.starting": PLANNED,
    "machines.start": {
      id: "j1",
      what: "start",
      machine: "vm",
      title: "Starting",
      state: "running",
      error: "",
      steps: [],
      started: 1,
      ended: null,
      result: {},
      asking: null,
    },
    "machines.use": { name: "box", used: true },
    "machines.unuse": { name: "vm", used: false },
    "layout.open_galaxia": { opened: true },
    ...answers,
  });
  render(<GalaxiasPage />);
  return fake;
}
const settle = async () => {
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
};

beforeEach(() =>
  useMachines.setState({
    machines: null,
    jobs: [],
    servers: {},
    found: null,
    looking: false,
    error: "",
    localFolders: null,
  }),
);
afterEach(() => {
  showing(false);
  cleanup();
});

describe("the folders looked through", () => {
  it("shows each machine's, and changes them", async () => {
    const fake = page();
    await settle();
    const part = screen.getByRole("region", { name: "Lighthouse folders searched" });
    const lines = [...part.querySelectorAll<HTMLElement>(".mc-folders")].map((f) => f.textContent);
    expect(lines[0]).toContain("This Mac: ~/.galaxia, /opt/g, and this Lighthouse's own");
    expect(lines[1]).toContain("box: ~/g");
    expect(lines[2]).toContain(`vm: ${FOLDERS.join(", ")}`);
    expect(fake.made("machines.folders")).toEqual([{ name: "local" }]); // (read as kept)
    fireEvent.click(
      within(part.querySelector<HTMLElement>('[data-machine="box"]')!).getByRole("button", { name: "Change" }),
    );
    const form = screen.getByRole("form", { name: "Lighthouse folders on box" });
    fireEvent.change(form.querySelector("input")!, { target: { value: "~/g, /srv/galaxia*" } });
    fireEvent.click(within(form).getByRole("button", { name: "Keep" }));
    await settle();
    expect(fake.made("machines.folders").slice(1, 2)).toEqual([{ name: "box", folders: ["~/g", "/srv/galaxia*"] }]);
  });

  it("says the folders followed -- the homes found clients name for their servers -- once, under them", async () => {
    page();
    await settle();
    const part = screen.getByRole("region", { name: "Lighthouse folders searched" });
    expect(part.querySelector(".mc-followed")).toBeNull(); // (none followed: nothing said)
    const look = { folders: [], host: null, user: null, found: [], said: [], error: null };
    act(() =>
      useMachines.setState({
        found: [
          { ...look, machine: "local", followed: ["/s/s32"] },
          { ...look, machine: "vm", followed: ["/s/s32"] },
        ],
      }),
    );
    expect(part.querySelector(".mc-followed")?.textContent).toBe(
      "Also searched on each machine, as the clients found name their servers' homes: /s/s32",
    );
  });
});
