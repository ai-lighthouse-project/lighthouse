// Settings' Lighthouses, what can be done (step 34; LighthouseActions.tsx): every start is the user's click, then what it would
// run said -- the machine, the folder, the exact command (machines.starting) -- and only Start runs it (machines.start);
// nothing starts as the page loads or looks. A new server; a server found stopped, started; this machine a client of a
// server found, in a folder named; a client of this Lighthouse's added (machines.use) or removed (machines.unuse); a server
// or client on this machine opened in the desktop app or the browser (layout.open_lighthouse); a stopped server offers
// neither a client nor Open until started.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fakeLighthouse } from "../testing";
import { LighthousesPage } from "./LighthousesPage";
import { showing, useMachines } from "./store";
import { FOLDERS, type Found, type Listed } from "./types";

const LISTED: Listed[] = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/Users/u/.lighthouse" },
  {
    name: "box",
    reach: ["ssh", "box", "python3"],
    home: "~/.lighthouse-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/b/.lighthouse-node",
    used: false,
    folders: ["~/g"],
  },
  {
    name: "vm",
    reach: ["ssh", "vm", "python3"],
    home: "~/.lighthouse-node",
    state: "reachable",
    since: 1_700_000_000,
    why: null,
    there: "/home/u/.lighthouse-node",
  },
];
const FOUND: Found[] = [
  {
    machine: "local",
    folders: ["~/.lighthouse"],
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
        kind: "server",
        path: "/Users/u/.lighthouse-2",
        running: true,
        id: "two",
        address: "http://127.0.0.1:4300",
        port: 4300,
      },
      {
        kind: "client",
        path: "/Users/u/.lighthouse-clients/vm",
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
    folders: ["~/.lighthouse"],
    host: "instance-1",
    user: "u",
    found: [
      {
        kind: "server",
        path: "/home/u/.lighthouse",
        running: true,
        id: "vmhome",
        address: "http://127.0.0.1:4200",
        port: 4200,
      },
      { kind: "server", path: "/home/u/.lighthouse-old", running: false, id: "old", port: 4210 },
    ],
    said: [],
    error: null,
  },
];
const PLANNED = { what: "x", machine: "vm", folder: "/f", port: 4210, command: "the exact command" };

function page(answers: Record<string, unknown> = {}) {
  const fake = fakeLighthouse({
    "machines.list": LISTED,
    "machines.details": [],
    "machines.jobs": [],
    "machines.servers": [],
    "machines.folders": (a: { name: string; folders?: string[] }) =>
      a.folders ? (a.folders.length ? a.folders : FOLDERS) : a.name === "local" ? ["~/.lighthouse", "/opt/g"] : FOLDERS,
    "machines.instances": FOUND,
    "home.read": {
      gatherers: [
        { name: "default", agents: [] },
        { name: "papers", title: "Research", agents: [] },
        { name: ".private", alone: true, agents: [] },
      ],
    },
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
    "layout.open_lighthouse": { opened: true },
    ...answers,
  });
  render(<LighthousesPage />);
  return fake;
}
const settle = async () => {
  await act(async () => new Promise((r) => setTimeout(r, 0)));
  await act(async () => new Promise((r) => setTimeout(r, 0)));
};
const card = (name: string) => screen.getByRole("region", { name });
const row = (key: string) => document.querySelector<HTMLElement>(`.mc-row[data-instance="${key}"]`)!;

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

describe("what can be done", () => {
  it("starts nothing as the page loads or looks again", async () => {
    const fake = page();
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Search again" }));
    await settle();
    expect(fake.made("machines.starting")).toEqual([]);
    expect(fake.made("machines.start")).toEqual([]);
  });

  it("a new server: its machine, folder and port, then what it runs said, then Start", async () => {
    const fake = page();
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start a new server…" }));
    const form = screen.getByRole("form", { name: "Start a new server" });
    fireEvent.change(form.querySelector('[name="machine"]')!, { target: { value: "vm" } });
    fireEvent.change(form.querySelector('[name="folder"]')!, { target: { value: "~/.lighthouse-x" } });
    fireEvent.click(within(form).getByRole("button", { name: "Review" }));
    await settle();
    expect(fake.made("machines.starting")).toEqual([
      { what: "server", machine: "vm", folder: "~/.lighthouse-x", port: 4200 },
    ]);
    const ask = screen.getByRole("group", { name: "Start it?" });
    expect(ask.textContent).toContain("On vm, in /f, port 4210, this runs the exact command");
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(within(ask).getByRole("button", { name: "Start" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      { what: "server", machine: "vm", folder: "~/.lighthouse-x", port: 4200 },
    ]);
  });

  it("a server found stopped: Start it, on the port it last had -- and no client or Open till then", async () => {
    const fake = page();
    await settle();
    const old = row("vm:/home/u/.lighthouse-old");
    expect(within(old).queryByRole("button", { name: "Add a client here" })).toBeNull();
    expect(within(old).queryByRole("button", { name: "Open…" })).toBeNull();
    fireEvent.click(within(old).getByRole("button", { name: "Start it" }));
    expect((old.querySelector('[name="port"]') as HTMLInputElement).value).toBe("4210");
    fireEvent.click(within(old).getByRole("button", { name: "Review" }));
    await settle();
    expect(fake.made("machines.starting")).toEqual([
      { what: "found", machine: "vm", path: "/home/u/.lighthouse-old", port: 4210 },
    ]);
    fireEvent.click(within(screen.getByRole("group", { name: "Start it?" })).getByRole("button", { name: "Cancel" }));
    expect(fake.made("machines.start")).toEqual([]);
  });

  it("a server found running: this machine its client, in a folder named, said first", async () => {
    const fake = page();
    await settle();
    const vm = row("vm:/home/u/.lighthouse");
    expect(within(vm).queryByRole("button", { name: "Open…" })).toBeNull(); // (not this machine's)
    fireEvent.click(within(vm).getByRole("button", { name: "Add a client here" }));
    expect((vm.querySelector('[name="folder"]') as HTMLInputElement).value).toBe("~/.lighthouse-clients/vm");
    fireEvent.click(within(vm).getByRole("radio", { name: "All groups" }));
    fireEvent.click(within(vm).getByRole("button", { name: "Review" }));
    await settle();
    fireEvent.click(within(screen.getByRole("group", { name: "Start it?" })).getByRole("button", { name: "Start" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      { what: "client", machine: "vm", path: "/home/u/.lighthouse", folder: "~/.lighthouse-clients/vm" },
    ]);
  });

  it("opens a server or client on this machine, in the desktop app or the browser", async () => {
    const fake = page();
    await settle();
    const two = row("local:/Users/u/.lighthouse-2");
    fireEvent.click(within(two).getByRole("button", { name: "Open…" }));
    fireEvent.click(within(two).getByRole("button", { name: "In the desktop app" }));
    await settle();
    const client = row("local:/Users/u/.lighthouse-clients/vm");
    fireEvent.click(within(client).getByRole("button", { name: "Open…" }));
    fireEvent.click(within(client).getByRole("button", { name: "In the browser" }));
    await settle();
    expect(fake.made("layout.open_lighthouse")).toEqual([
      { folder: "/Users/u/.lighthouse-2", where: "desktop", url: "http://127.0.0.1:4300" },
      { folder: "/Users/u/.lighthouse-clients/vm", where: "browser", url: "http://127.0.0.1:58698" },
    ]);
  });

  it("a client of this Lighthouse's: added on a machine reached, asked first; removed, asked first", async () => {
    const fake = page();
    await settle();
    const mine = card("This Lighthouse");
    fireEvent.click(within(mine).getByRole("button", { name: "Add a backend client…" }));
    const ask = within(mine).getByRole("group", { name: "Add a client of this Lighthouse" });
    expect(ask.textContent).toContain("run its agents' commands and apps without a panel on box");
    expect(fake.made("machines.use")).toEqual([]);
    fireEvent.click(within(ask).getByRole("button", { name: "Add the client" }));
    await settle();
    expect(fake.made("machines.use")).toEqual([{ name: "box" }]);
    fireEvent.click(within(row("vm")).getByRole("button", { name: "Remove the client" }));
    fireEvent.click(
      within(within(row("vm")).getByRole("group", { name: "Remove the client on vm" })).getByRole("button", {
        name: "Remove the client",
      }),
    );
    await settle();
    expect(fake.made("machines.unuse")).toEqual([{ name: "vm" }]);
  });

  it("reviews a backend-only upgrade and pins the selected server", async () => {
    const fake = page();
    await settle();
    fireEvent.click(within(row("vm")).getByRole("button", { name: "Upgrade to full client…" }));
    const setup = screen.getByRole("form", { name: "Upgrade to full client…" });
    const form = within(setup);
    expect(form.getByText("Connection target")).toBeTruthy();
    expect(form.getByText("/Users/u/.lighthouse")).toBeTruthy();
    expect(form.getByText("Client name and folder").closest("details")?.open).toBe(false);
    fireEvent.change(form.getByLabelText("Server alias on the client"), { target: { value: "mac" } });
    fireEvent.change(form.getByLabelText("Command to reach the server from the client"), {
      target: { value: "ssh mac python3" },
    });
    const review = form.getByRole("button", { name: "Review" }) as HTMLButtonElement;
    expect(review.disabled).toBe(true);
    fireEvent.click(form.getByRole("radio", { name: "All groups" }));
    fireEvent.click(review);
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(within(screen.getByRole("group", { name: "Start it?" })).getByRole("button", { name: "Upgrade" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      {
        what: "client-connect",
        machine: "vm",
        path: "/Users/u/.lighthouse",
        folder: "~/.lighthouse-clients/mac",
        client: { id: "me", name: "vm-full", server: "mac", reach: "ssh mac python3", replace: true },
      },
    ]);
  });

  it("adds only new groups to the existing full client after confirmation", async () => {
    const path = "/home/u/.lighthouse-clients/vm-full";
    const data = "/server/data";
    const found = FOUND.map((f) => ({
      ...f,
      found: f.found.map((x) =>
        x.this
          ? {
              ...x,
              data,
              registered_clients: [
                {
                  id: "existing",
                  name: "vm-full",
                  machine: "vm",
                  path,
                  data: path + "/data",
                  standby: false,
                  groups: ["papers"],
                },
                {
                  id: "whole",
                  name: "standby",
                  machine: "vm",
                  path: "/home/u/.lighthouse-standby",
                  data: "/home/u/.lighthouse-standby/data",
                  standby: true,
                  groups: null,
                },
              ],
            }
          : x,
      ),
    }));
    const wholePath = "/home/u/.lighthouse-clients/from-standby";
    found[1].found.push(
      { kind: "server", path, running: true, replica_of: data },
      { kind: "server", path: wholePath, running: true, data: "/home/u/.lighthouse-standby/data", replica_of: data },
    );
    const fake = page({
      "machines.instances": found,
      "machines.starting": {
        what: "client-add-groups",
        machine: "vm",
        folder: path,
        port: null,
        command: "Share default with vm-full. The client will refresh its local data.",
      },
    });
    await settle();
    const whole = within(row(`vm:${wholePath}`));
    expect(whole.getByText("Shared groups: All groups")).toBeTruthy();
    expect(whole.queryByRole("button", { name: "Add groups…" })).toBeNull();
    const client = within(row(`vm:${path}`));
    expect(client.getByText("Shared groups: papers")).toBeTruthy();
    fireEvent.click(client.getByRole("button", { name: "Add groups…" }));
    const form = within(client.getByRole("form", { name: "Add groups" }));
    const review = form.getByRole("button", { name: "Review" }) as HTMLButtonElement;
    expect(review.disabled).toBe(true);
    expect(form.queryByRole("checkbox", { name: "Research" })).toBeNull();
    expect(form.queryByRole("checkbox", { name: ".private" })).toBeNull();
    fireEvent.click(form.getByRole("checkbox", { name: "default" }));
    fireEvent.click(review);
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(client.getByRole("button", { name: "Add groups" }));
    await settle();
    const expected = [{ what: "client-add-groups", machine: "vm", path: "existing", client: { groups: ["default"] } }];
    expect(fake.made("machines.starting")).toEqual(expected);
    expect(fake.made("machines.start")).toEqual(expected);
  });

  it("adds a full client with the chosen groups from a split server", async () => {
    const found = FOUND.map((machine) => ({
      ...machine,
      found: machine.found.map((instance) => (instance.this ? { ...instance, data: "/server/data" } : instance)),
    }));
    const fake = page({ "machines.instances": found });
    await settle();
    fireEvent.click(within(card("This Lighthouse")).getByRole("button", { name: "Add a full client…" }));
    const form = within(screen.getByRole("form", { name: "Add a full client…" }));
    fireEvent.change(form.getByLabelText("Client machine"), { target: { value: "box" } });
    fireEvent.click(form.getByRole("radio", { name: "Selected groups" }));
    fireEvent.click(form.getByRole("checkbox", { name: "Research" }));
    expect(form.queryByLabelText("Command to reach the server from the client")).toBeNull();
    fireEvent.click(form.getByRole("button", { name: "Review" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Connect client" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      {
        what: "client-copy",
        machine: "box",
        path: "/Users/u/.lighthouse",
        folder: "~/.lighthouse-clients/box-full",
        client: { id: "me", name: "box-full", groups: ["papers"], replace: false },
      },
    ]);
  });

  it("adds a full client on the data server's machine straight to it, from the server's card", async () => {
    const data = "/vm/standby/data";
    const found = FOUND.map((f) => ({
      ...f,
      found: f.found.map((x) => (x.this ? { ...x, replica_machine: "vm", replica_of: data } : x)),
    }));
    const fake = page({ "machines.instances": found });
    await settle();
    fireEvent.click(within(card("This Lighthouse")).getByRole("button", { name: "Add a full client…" }));
    const form = within(screen.getByRole("form", { name: "Add a full client…" }));
    fireEvent.change(form.getByLabelText("Client machine"), { target: { value: "box" } });
    expect(form.getByText("/Users/u/.lighthouse")).toBeTruthy();
    expect(form.getByLabelText("Server alias on the client")).toBeTruthy();
    fireEvent.change(form.getByLabelText("Client machine"), { target: { value: "vm" } });
    expect(form.getByText("Data server on vm")).toBeTruthy();
    expect(form.getByText(data)).toBeTruthy();
    expect(form.getByText(/Replaces vm’s backend-only connection/)).toBeTruthy();
    expect(form.queryByLabelText("Server alias on the client")).toBeNull();
    expect(form.queryByLabelText("Command to reach the server from the client")).toBeNull();
    expect((form.getByLabelText("Client folder") as HTMLInputElement).value).toBe("~/.lighthouse-clients/vm-full");
    fireEvent.click(form.getByRole("radio", { name: "All groups" }));
    fireEvent.click(form.getByRole("button", { name: "Review" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(
      within(screen.getByRole("group", { name: "Start it?" })).getByRole("button", { name: "Connect client" }),
    );
    await settle();
    expect(fake.made("machines.start")).toEqual([
      { what: "client-direct", machine: "vm", path: data, folder: "~/.lighthouse-clients/vm-full" },
    ]);
  });

  it("upgrades a backend on the data server with only the chosen group", async () => {
    const data = "/vm/standby/data";
    const found = FOUND.map((f) => ({
      ...f,
      found: f.found.map((x) => (x.this ? { ...x, replica_machine: "vm", replica_of: data } : x)),
    }));
    const fake = page({ "machines.instances": found });
    await settle();
    fireEvent.click(within(row("vm")).getByRole("button", { name: "Upgrade to full client…" }));
    const form = within(screen.getByRole("form", { name: "Upgrade to full client…" }));
    expect(form.getByText(data)).toBeTruthy();
    expect(form.queryByLabelText("Server alias on the client")).toBeNull();
    expect(form.queryByLabelText("Command to reach the server from the client")).toBeNull();
    fireEvent.click(form.getByRole("radio", { name: "Selected groups" }));
    const review = form.getByRole("button", { name: "Review" }) as HTMLButtonElement;
    expect(review.disabled).toBe(true);
    expect(form.queryByRole("checkbox", { name: ".private" })).toBeNull();
    fireEvent.click(form.getByRole("checkbox", { name: "Research" }));
    fireEvent.click(review);
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Upgrade" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      {
        what: "client-copy-direct",
        machine: "vm",
        path: data,
        folder: "~/.lighthouse-clients/vm-full",
        client: { groups: ["papers"] },
      },
    ]);
  });

  it("lists a full instance on the active server under that server’s clients", async () => {
    const data = "/vm/standby/data";
    const path = "/home/u/.lighthouse-clients/vm-full";
    const found = FOUND.map((f) => ({
      ...f,
      found: [
        ...f.found.map((x) => (x.this ? { ...x, replica_machine: "vm", replica_of: data } : x)),
        ...(f.machine === "vm" ? [{ kind: "server", path, data, running: true }] : []),
      ],
    }));
    page({ "machines.instances": found });
    await settle();
    const active = within(card("This Lighthouse"));
    const client = within(active.getByRole("group", { name: "Clients" }));
    expect(client.getByText("vm-full")).toBeTruthy();
    expect(client.getByText("Full client")).toBeTruthy();
    expect(screen.getAllByText(new RegExp(path)).length).toBe(1);
  });

  it("disconnects a full client at the exact reviewed path", async () => {
    const found = FOUND.map((machine) => ({
      ...machine,
      found: machine.found.map((entry) =>
        entry.kind === "client" ? { ...entry, client_folder: "/managed/vm" } : entry,
      ),
    }));
    const fake = page({ "machines.instances": found });
    await settle();
    const client = within(row("local:/Users/u/.lighthouse-clients/vm"));
    fireEvent.click(client.getByRole("button", { name: "Disconnect…" }));
    fireEvent.click(client.getByRole("button", { name: "Review" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([]);
    fireEvent.click(client.getByRole("button", { name: "Disconnect" }));
    await settle();
    expect(fake.made("machines.start")).toEqual([
      { what: "client-disconnect", machine: "local", path: "/managed/vm", folder: "vm" },
    ]);
  });

  it("says why a start was refused", async () => {
    page({
      "machines.starting": () => {
        throw new Error("/Users/u/x holds a Lighthouse home already: name an empty folder, or a new one");
      },
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Start a new server…" }));
    fireEvent.click(
      within(screen.getByRole("form", { name: "Start a new server" })).getByRole("button", { name: "Review" }),
    );
    await settle();
    expect(screen.getByRole("alert").textContent).toContain("holds a Lighthouse home already");
    expect(screen.queryByRole("group", { name: "Start it?" })).toBeNull();
  });
});
