// Settings' Lighthouses (step 34; lighthouses.ts, LighthousesPage.tsx): the servers, each with its clients below it -- this one
// first, the page's own, with the clients it uses (not one added and not used); then each server found in a machine's
// Lighthouse folders with the clients found whose server it is (a full client's join, a node's node.json); those whose
// server wasn't found; a node from before node.json as a backend-only client whose server isn't known (never
// guessed); a node that is only a server's link there, nothing -- each in one line, "on MACHINE · home path · state";
// what couldn't be looked at, said; Look again asking again.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fakeLighthouse } from "../testing";
import { cards, hereOf, unread } from "./lighthouses";
import { LighthousesPage } from "./LighthousesPage";
import { machinesOf } from "./model";
import { begin, showing, useMachines } from "./store";
import type { Details, Found, Job, Listed } from "./types";

const LISTED: Listed[] = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/Users/u/.lighthouse" },
  {
    name: "vm",
    reach: ["gcloud", "compute", "ssh", "vm", "python3"],
    home: "~/.lighthouse-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/u/.lighthouse-node",
  },
  {
    name: "box",
    reach: ["ssh", "box", "python3"],
    home: "~/.lighthouse-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/b/.lighthouse-node",
    used: false,
  },
];
const DETAILS = [{ name: "vm", listed: true, made: true, kind: "gcloud", hostname: "instance-1" }] as Details[];
const FOUND: Found[] = [
  {
    machine: "local",
    folders: ["~/.lighthouse", "/Users/u/.lighthouse", "/Users/u/.lighthouse-clients"],
    host: "mac",
    user: "u",
    found: [
      {
        kind: "server",
        path: "/Users/u/.lighthouse",
        running: true,
        id: "me",
        address: "http://127.0.0.1:4200",
        this: true,
      },
      {
        kind: "client",
        path: "/Users/u/.lighthouse-clients/srv-a",
        running: true,
        server: "srv-a",
        as: "mac-client",
        page: "http://127.0.0.1:58698",
        server_id: "vmhome",
      },
      { kind: "client", path: "/Users/u/.lighthouse-clients/old", running: false, server: "old", as: null },
    ],
    said: [{ folder: "/Users/u/.lighthouse-clients/x", why: "couldn't be read: Permission denied" }],
    error: null,
  },
  {
    machine: "vm",
    folders: ["~/.lighthouse", "~/.lighthouse-node*"],
    host: "instance-1",
    user: "u",
    found: [
      { kind: "server", path: "/home/u/.lighthouse", running: true, id: "vmhome", address: "http://127.0.0.1:4200" },
      {
        kind: "node",
        path: "/home/u/.lighthouse-node",
        running: true,
        mark: { server: { id: "me" }, as: "vm", client: true },
        mine: true,
      },
      {
        kind: "node",
        path: "/home/u/.lighthouse-node-x",
        running: true,
        mark: { server: { id: "vmhome" }, as: "x", client: true },
      },
      {
        kind: "node",
        path: "/home/u/.lighthouse-node-link",
        running: true,
        mark: { server: { id: "vmhome" }, as: "l", client: false },
      },
      { kind: "node", path: "/home/u/.lighthouse-node-old", running: false, mark: null },
    ],
    said: [],
    error: null,
  },
  { machine: "box", folders: [], host: null, user: null, found: [], said: [], error: "box is unreachable" },
];

describe("the rules", () => {
  it("this one first with the clients it uses; each server found with its own; the rest apart", () => {
    const all = machinesOf(LISTED, DETAILS);
    const here = hereOf(
      {
        gatherers: [{ name: "g", agents: [{ channel: "a1", name: { text: "Parser", by: "user" } } as never] }],
        instances: { n1: { app: "notes", machine: "vm" } },
      },
      [{ name: "notes", label: "Notes", slot: "panel" }],
    );
    const got = cards(all, FOUND, here);
    expect(got.map((c) => [c.head.name, c.mine, c.clients.map((r) => [r.name, r.kind])])).toEqual([
      ["This Mac", true, [["vm", "a backend-only client"]]], // (box: added, not used; no alias known: its machine)
      [
        "srv-a", // (its alias: what its client found calls it)
        false,
        [
          ["mac-client", "a full client"],
          ["x", "a backend-only client"],
        ],
      ],
      ["old", false, [["old", "a full client"]]],
      ["Not known", false, [[".lighthouse-node-old", "a backend-only client whose server isn't known"]]],
    ]);
    const [mine, vm] = got;
    expect(mine.head.where).toBe("on this Mac · home path: /Users/u/.lighthouse · running");
    expect(mine.head.lines).toEqual(["Agents running here: Parser"]);
    expect(mine.clients[0].where).toMatch(/^on instance-1 · home path: \/home\/u\/.lighthouse-node · connected since /);
    expect(mine.clients[0].lines).toEqual(["Apps open here: Notes"]);
    expect(vm.head.where).toBe("on instance-1 · home path: /home/u/.lighthouse · running");
    expect(vm.clients[0].where).toBe("on this Mac · home path: /Users/u/.lighthouse-clients/srv-a · running");
    expect(vm.clients[0].page).toBe("http://127.0.0.1:58698"); // (its window, here)
    expect(vm.head.page).toBeNull(); // (its address is the VM's own: no link from here)
    expect(unread(FOUND, all)).toEqual([
      "This Mac: /Users/u/.lighthouse-clients/x: couldn't be read: Permission denied",
      "box: box is unreachable",
    ]);
  });

  it("a split home (step 42) is the server it is, its data folder said on its card and no card of its own", () => {
    const found: Found[] = [
      FOUND[0],
      {
        ...FOUND[1],
        found: [
          {
            kind: "server",
            path: "/home/u/.lighthouse",
            running: true,
            id: "vmhome",
            address: "http://127.0.0.1:4200",
            data: "/home/u/.lighthouse-server",
          },
        ],
      },
    ];
    const got = cards(machinesOf(LISTED, DETAILS), found, {});
    const vm = got.find((c) => c.head.key === "vm:/home/u/.lighthouse");
    expect(vm?.head.where).toBe(
      "on instance-1 · home path: /home/u/.lighthouse · its data: /home/u/.lighthouse-server · running",
    );
    expect(vm?.clients.map((r) => r.name)).toEqual(["mac-client"]); // (its clients, by its id, as a whole home's)
    expect(got.filter((c) => c.head.path === "/home/u/.lighthouse-server")).toEqual([]);
  });

  it("a client of a server with no id (before step 34) under the server its join names: machine and folder, both", () => {
    const found: Found[] = [
      {
        ...FOUND[0],
        found: [
          FOUND[0].found[0],
          {
            kind: "client",
            path: "/c/vm",
            running: true,
            server: "vm",
            as: "mac",
            server_home: "/home/u/.lighthouse-livetest",
          },
          { kind: "client", path: "/c/vm2", running: true, server: "vm", as: "mac", server_home: "/home/u/.other" },
        ],
      },
      {
        ...FOUND[1],
        found: [{ kind: "server", path: "/home/u/.lighthouse-livetest", running: true, id: null, port: 4381 }],
      },
    ];
    const got = cards(machinesOf(LISTED, DETAILS), found, {});
    expect(got.map((c) => [c.head.name, c.clients.map((r) => r.key)])).toEqual([
      ["This Mac", ["vm"]],
      ["vm", ["local:/c/vm"]],
      ["vm", ["local:/c/vm2"]], // (its join names another folder there: not this one)
    ]);
  });

  it("a client under its server's state: Open only where that server isn't stopped; one not found said as joined", () => {
    const found: Found[] = [
      {
        ...FOUND[0],
        found: [
          FOUND[0].found[0],
          { kind: "client", path: "/c/vm", running: true, server: "vm", as: "mac", server_id: "vmhome", page: "x" },
          {
            kind: "client",
            path: "/c/srv",
            running: true,
            server: "srv32",
            as: "mac32",
            page: "y",
            server_home: "/s/s32",
          },
        ],
      },
      { ...FOUND[1], found: [{ kind: "server", path: "/home/u/.lighthouse", running: false, id: "vmhome" }] },
    ];
    const got = cards(machinesOf(LISTED, DETAILS), found, {});
    const [, vm, srv] = got;
    expect([vm.head.running, vm.clients[0].server]).toEqual([false, "stopped"]);
    // (its home in no folder searched: what its client's join says of it, and how to see it)
    expect([srv.head.name, srv.head.kind, srv.head.where, srv.note]).toEqual([
      "srv32",
      "not found in the folders searched",
      "home path: /s/s32, as its client joined it",
      "Add its folder to the folders searched to see its state and its other clients",
    ]);
    expect(srv.clients[0].server).toBe("unknown");
  });

  it("a client's server found by following its join: under it by id, else by its home and the port it joined on", () => {
    const found: Found[] = [
      {
        ...FOUND[0],
        followed: ["/s/s32", "/s/other"],
        found: [
          FOUND[0].found[0],
          {
            kind: "client",
            path: "/c/srv32",
            running: true,
            server: "srv32",
            as: "mac32",
            server_home: "/s/s32",
            server_port: 4932,
          },
          { kind: "server", path: "/s/s32", running: true, id: null, port: 4932, followed: true },
          { kind: "server", path: "/s/other", running: false, id: null, port: 4000, followed: true }, // (another's)
        ],
      },
    ];
    const got = cards(machinesOf(LISTED, DETAILS), found, {});
    expect(got.map((c) => [c.head.name, c.head.where, c.clients.map((r) => [r.name, r.server])])).toEqual([
      ["This Mac", "on this Mac · home path: /Users/u/.lighthouse · running", [["vm", undefined]]],
      ["srv32", "on this Mac · home path: /s/s32 · running", [["mac32", "running"]]],
    ]); // (/s/other: a server followed to that no client found is of -- not shown)
    // found in a folder searched (not followed), on a machine named otherwise ("local", not "srv32"): its port tells
    const searched = [{ ...found[0], found: found[0].found.map((o) => ({ ...o, followed: undefined })) }];
    const again = cards(machinesOf(LISTED, DETAILS), searched, {});
    expect(again.find((c) => c.head.path === "/s/s32")?.clients.map((r) => r.name)).toEqual(["mac32"]);
    expect(again.map((c) => c.head.kind)).not.toContain("not found in the folders searched");
  });

  it("(34c) a full client with no window said so", () => {
    const listed = [...LISTED, { ...LISTED[1], name: "mac", client: true, dialed: true, window: false }];
    const got = cards(machinesOf(listed, DETAILS), null, {});
    expect(got[0].clients.find((r) => r.name === "mac")?.kind).toBe("a full client, no window");
  });

  it("not looked yet: this one alone, its clients as listed", () => {
    const got = cards(machinesOf(LISTED, DETAILS), null, {});
    expect(got.map((c) => c.head.name)).toEqual(["This Mac"]); // (no client found to say its alias: its machine's name)
  });
});

function page(answers: Record<string, unknown> = {}) {
  const fake = fakeLighthouse({
    "machines.list": LISTED,
    "machines.details": DETAILS,
    "machines.jobs": [],
    "machines.servers": [],
    "machines.folders": ["~/.lighthouse"],
    "machines.instances": FOUND,
    ...answers,
  });
  render(<LighthousesPage />);
  return fake;
}
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));

beforeEach(() =>
  useMachines.setState({ machines: null, jobs: [], servers: {}, found: null, looking: false, error: "" }),
);
afterEach(() => {
  showing(false);
  cleanup();
});

describe("the page", () => {
  const moved = FOUND.map((f) => ({
    ...f,
    found: f.found.map((x) => (x.this ? { ...x, replica_machine: "vm", replica_of: "/vm/lh-standby/data" } : x)),
  }));

  it("names the current data server even when the VM's discovered Lighthouse is a different installation", async () => {
    page({ "machines.instances": moved });
    await settle();
    const own = within(screen.getByRole("region", { name: "This Lighthouse" }));
    const header = own.getByRole("group", { name: "Server" }).querySelector(".mc-row") as HTMLElement;
    expect(within(header).getByText("on vm · home path: /vm/lh-standby/data")).toBeTruthy();
    expect(within(header).getByRole("button", { name: "Move server…" })).toBeTruthy();
    const clients = within(own.getByRole("group", { name: "Clients" }));
    expect(clients.getByText("Local replica")).toBeTruthy();
    expect(clients.getByText("you are here")).toBeTruthy();
    expect(clients.getByRole("button", { name: "Upgrade to full client…" })).toBeTruthy();
    const other = within(screen.getByRole("region", { name: "Another Lighthouse, its server srv-a" }));
    expect(other.getByText("on instance-1 · home path: /home/u/.lighthouse · running")).toBeTruthy();
  });

  it("refreshes the data server after a switch even if a pre-switch search is still running", async () => {
    let finish!: (result: Found[]) => void;
    let searches = 0;
    page({
      "machines.instances": () => (++searches === 1 ? new Promise<Found[]>((resolve) => (finish = resolve)) : moved),
      "machines.start": {},
    });
    await settle();
    const own = within(screen.getByRole("region", { name: "This Lighthouse" }));
    expect(own.queryByText(/the (data )?server/)).toBeNull();

    await act(async () => begin({ what: "switch-move", machine: "local", path: "standby" }));
    await act(async () => finish(FOUND));
    await waitFor(() => expect(screen.getByText("on vm · home path: /vm/lh-standby/data")).toBeTruthy());
    expect(searches).toBe(2);
  });

  it("prepares a server copy and waits for a separate switch click", async () => {
    let standbys: { name: string; machine: string; folder: string }[] = [];
    let staged = false;
    const fake = page({
      "machines.starting": (args: { path?: string }) => ({
        available: true,
        standbys,
        ready: args.path === "lighthouse-standby" && staged,
        can_stage: args.path === "lighthouse-standby" && !staged,
        why: "",
      }),
      "machines.start": (args: { what: string }) => {
        if (args.what === "prepare-move") {
          standbys = [{ name: "lighthouse-standby", machine: "vm", folder: "/vm/lighthouse-standby" }];
        }
        if (args.what === "stage-replicas") staged = true;
        return {};
      },
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Prepare" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    let move = screen.getByRole("group", { name: "Move server" });
    expect(within(move).getByRole<HTMLButtonElement>("button", { name: "Switch now" }).disabled).toBe(true);
    fireEvent.click(within(move).getByRole("button", { name: "Retry replica connections" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(2);
    fireEvent.click(within(move).getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    move = screen.getByRole("group", { name: "Move server" });
    expect(within(move).getByRole("status").textContent).toContain("pauses writes from every instance");
    fireEvent.click(within(move).getByRole("button", { name: "Switch now" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(3);
  });

  it("shows preparation updates and the remaining copy inside Move server", async () => {
    const standby = { name: "lighthouse-standby", machine: "vm", folder: "/vm/lighthouse-standby" };
    let job: Job | undefined;
    let copied = 0;
    page({
      "machines.jobs": () => (job ? [job] : []),
      "machines.starting": () => ({
        available: true,
        standbys: copied ? [standby] : [],
        ready: copied === 4,
        copy_progress: { ready: copied, total: 4, transferring: copied === 3 ? { "log.db": 52000000 } : {} },
        why: "",
      }),
      "machines.start": () => {
        job = {
          id: "prepare",
          what: "prepare-move",
          machine: "vm",
          title: "Preparing a server move",
          state: "running",
          steps: [{ text: "Copying Lighthouse to the destination", state: "doing", said: "" }],
          error: "",
          started: 1,
          ended: null,
          result: {},
          asking: null,
        };
        return job;
      },
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    const move = within(screen.getByRole("group", { name: "Move server" }));
    fireEvent.click(move.getByRole("button", { name: "Prepare" }));
    expect(await move.findByText("Copying Lighthouse to the destination")).toBeTruthy();
    job = {
      ...job!,
      state: "done",
      steps: [{ text: "Starting standby replication", state: "done", said: "" }],
      ended: 2,
    };
    copied = 3;
    expect(await move.findByText("Starting standby replication", {}, { timeout: 2500 })).toBeTruthy();
    expect(await move.findByText("Copying the server… 3 of 4 databases ready.")).toBeTruthy();
    expect(move.getByText("log.db · 52 MB received")).toBeTruthy();
    expect(move.getByRole<HTMLButtonElement>("button", { name: "Switch now" }).disabled).toBe(true);
    copied = 4;
    await waitFor(
      () => expect(move.getByRole<HTMLButtonElement>("button", { name: "Switch now" }).disabled).toBe(false),
      {
        timeout: 4000,
      },
    );
  });

  it("prepares a registered client before enabling its switch", async () => {
    let prepared = false;
    const fake = page({
      "machines.starting": (args: { path?: string }) => ({
        available: true,
        standbys: [{ name: "remote-client", machine: "vm", folder: "/vm/client", client: true }],
        ready: args.path === "remote-client" && prepared,
        can_prepare: args.path === "remote-client" && !prepared,
        why: "",
      }),
      "machines.start": (args: { what: string }) => {
        if (args.what === "prepare-client") prepared = true;
        return {};
      },
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    const move = screen.getByRole("group", { name: "Move server" });
    expect(fake.made("machines.start")).toHaveLength(0);
    fireEvent.click(within(move).getByRole("button", { name: "Prepare client" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(1);
    fireEvent.click(within(move).getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Switch now" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(2);
  });

  it("switches to the existing copy on this client", async () => {
    const fake = page({
      "machines.starting": (args: { path?: string }) => ({
        available: true,
        standbys: [{ name: "this-client", machine: "This client", folder: "/local/data" }],
        ready: args.path === "this-client",
        why: "",
      }),
      "machines.start": () => ({}),
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Move server…" }));
    await settle();
    const move = screen.getByRole("group", { name: "Move server" });
    expect(within(move).getByRole("option", { name: /This client/ })).toBeTruthy();
    expect(within(move).getByRole("status").textContent).toContain("promotes this client’s existing copy");
    expect(within(move).queryByRole("button", { name: "Prepare" })).toBeNull();
    fireEvent.click(within(move).getByRole("button", { name: "Switch now" }));
    await settle();
    expect(fake.made("machines.start")).toHaveLength(1);
    expect(fake.made("machines.start")[0]).toMatchObject({ what: "switch-move", path: "this-client" });
  });

  it("offers no Open on a client whose server was found stopped: its server is started first (the user's)", async () => {
    const found = FOUND.map((f) =>
      f.machine === "vm"
        ? { ...f, found: f.found.map((x) => (x.kind === "server" ? { ...x, running: false } : x)) }
        : f,
    );
    page({ "machines.instances": found });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Search again" }));
    await settle();
    const client = document.querySelector<HTMLElement>('[data-instance="local:/Users/u/.lighthouse-clients/srv-a"]')!;
    expect(within(client).queryByRole("button", { name: "Open…" })).toBeNull();
    expect(client.textContent).toContain("Its server isn't running");
  });

  it("draws each server with its clients, this one marked; says what couldn't be looked at; looks again", async () => {
    const fake = page();
    await settle();
    await settle();
    const servers = [...screen.getByLabelText("Servers").querySelectorAll<HTMLElement>(":scope > .mc-server")];
    expect(servers.map((s) => s.getAttribute("aria-label"))).toEqual([
      "This Lighthouse",
      "Another Lighthouse, its server srv-a",
      "Another Lighthouse, its server old",
      "Another Lighthouse, its server Not known",
    ]);
    expect(servers.map((s) => s.querySelector("h2")!.textContent![0]).join("")).toBe("TAAA"); // (This, Another ×3)
    expect(servers[0].classList.contains("mc-this")).toBe(true);
    expect(servers[0].textContent).toMatch(/^This Lighthouseshown in this windowServer.*you are here.*Clients/);
    expect(servers[1].querySelector(".mc-tag")).toBeNull();
    // (a client on this machine: Open; the server on the VM: a client of it here, no Open -- not this machine's)
    expect(within(servers[1]).getAllByRole("button", { name: "Open…" }).length).toBe(1);
    expect(within(servers[1]).getByRole("button", { name: "Add a client here" })).toBeTruthy();
    expect(screen.getByRole("note", { name: "Not searched" }).textContent).toContain("box: box is unreachable");
    expect(fake.made("machines.instances").length).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Search again" }));
    await settle();
    expect(fake.made("machines.instances").length).toBe(2);
  });
});
