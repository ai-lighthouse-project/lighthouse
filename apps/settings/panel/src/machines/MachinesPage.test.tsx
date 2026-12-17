// Settings' Machines (MachinesPage.tsx, store.ts, model.ts): the machines, This Mac first, each in words; adding one by
// its kind (the form's fields as machines.create takes them, a folder copied in); a job's steps as it goes, and what it
// asks answered; removing one Lighthouse added, asked first -- one added otherwise says how instead; (27.3) this Mac lent
// to a home started there only once asked, and taken back.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fakeLighthouse } from "../testing";
import { MachinesPage } from "./MachinesPage";
import { createArgs, homeMachine, kindOf, machinesOf, missing, nameOf, stateOf } from "./model";
import { showing, useMachines } from "./store";
import type { Details, Job, Listed } from "./types";

const LISTED: Listed[] = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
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
    state: "unreachable",
    since: 1_700_000_000,
    why: "ssh: connect to host box port 22: Connection refused",
    there: null,
  },
];
const DETAILS: Details[] = [
  {
    name: "vm",
    listed: true,
    made: true,
    kind: "gcloud",
    python: "3.11.2",
    hostname: "instance-1",
    home_dir: "/home/u",
    made_home: true,
    added: 1_700_000_000,
    container: null,
    copied: null,
  },
  {
    name: "box",
    listed: true,
    made: false,
    kind: null,
    python: "3.9.6",
    hostname: "box",
    home_dir: null,
    made_home: null,
    added: null,
    container: null,
    copied: null,
  },
  {
    name: "c1",
    listed: false,
    made: true,
    kind: "container",
    python: "3.11.16",
    hostname: "c0ffee",
    home_dir: "/root",
    made_home: true,
    added: 1_700_000_000,
    container: { name: "lighthouse-c1", host: "vm", image: "python:3.11-slim" },
    copied: { from: "/work/p", to: "/root/p", how: "git", files: 4, bytes: 52 },
  },
];
const RUNNING: Job = {
  id: "j1",
  what: "add",
  machine: "c2",
  title: "Adding c2, a container on vm",
  state: "running",
  error: "",
  steps: [
    { text: "Starting a container from python:3.11-slim", state: "done", said: "" },
    { text: "Checking Python there", state: "done", said: "Python 3.11.16 on c0ffee" },
    { text: "Asking where to copy it: /root/p is there already", state: "doing", said: "" },
  ],
  started: 1_700_000_000,
  ended: null,
  result: {},
  asking: { id: "q1", kind: "folder_there", folder: "/root/p", machine: "c2", source: "/work/p" },
};

function page(answers: Record<string, unknown> = {}) {
  const fake = fakeLighthouse({
    "machines.list": LISTED,
    "machines.details": DETAILS,
    "machines.jobs": [],
    ...answers,
  });
  render(<MachinesPage />);
  return fake;
}
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));
const made = (fake: ReturnType<typeof fakeLighthouse>, call: string) => fake.made(call);

beforeEach(() =>
  useMachines.setState({ machines: null, jobs: [], servers: {}, error: "", adding: false, opened: null }),
);
afterEach(() => {
  showing(false);
  cleanup();
});

/** A machine row's Details: each heading and what it says. */
const detailsIn = (row: HTMLElement): string[][] =>
  [...row.querySelectorAll(".mc-dl dt")].map((dt) => [dt.textContent || "", dt.nextElementSibling?.textContent || ""]);

describe("the rules", () => {
  it("lists This Mac first, then each machine with what is known of it, then one added and listed no more", () => {
    const all = machinesOf(LISTED, DETAILS);
    expect(all.map((m) => [m.name, m.listed, m.made])).toEqual([
      ["local", true, false],
      ["vm", true, true],
      ["box", true, false],
      ["c1", false, true],
    ]);
    expect(all.map((m) => kindOf(m, all))).toEqual([
      "where Lighthouse runs",
      "a gcloud VM",
      "", // (step 34, the user's: how it was added said nowhere)
      "a container on vm",
    ]);
    expect(stateOf(all[3])).toBe("not added");
    expect(stateOf(all[2])).toMatch(/^unreachable since /);
  });

  it("makes the form's values machines.create's arguments, a container on This Mac by default", () => {
    expect(createArgs("ssh", { name: " box ", host: "example.com", user: "", port: "2222", folder: "~/p" })).toEqual([
      "box",
      "ssh",
      { fields: { host: "example.com", port: "2222" }, folder: "~/p" },
    ]);
    expect(createArgs("container", { name: "c", image: "" })).toEqual(["c", "container", { fields: { on: "local" } }]);
    expect(missing("gcloud", { name: "vm", zone: "z" })).toEqual(["VM", "Project"]);
  });

  it("names the home's own machine as the home calls it (step 27: a home started on a machine), else This Mac", () => {
    const all = machinesOf(LISTED, DETAILS);
    expect([nameOf(all[0]), homeMachine(all)]).toEqual(["This Mac", "this Mac"]);
    const there = machinesOf([{ ...LISTED[0], label: "gcpvm" }, ...LISTED.slice(1)], DETAILS);
    expect([nameOf(there[0]), homeMachine(there), nameOf(there[1])]).toEqual(["gcpvm", "gcpvm", "vm"]);
    const container = { ...there[3], container: { host: "local" } } as (typeof there)[number];
    expect(kindOf(container, there)).toBe("a container on gcpvm");
  });
});

describe("the page", () => {
  it("shows each machine: connected or since when, its Python, Remove on each but this one's (step 34)", async () => {
    const fake = page({ "machines.remove": null });
    await settle();
    const rows = [...document.querySelectorAll<HTMLElement>(".mc-row")];
    expect(rows.map((r) => r.dataset.machine)).toEqual(["local", "vm", "box", "c1"]);
    const [mac, vm, box, c1] = rows;
    expect(within(mac).getByText("This Mac")).toBeTruthy();
    expect(within(mac).queryByRole("button", { name: "Remove" })).toBeNull();
    expect(vm.textContent).toContain("connected since");
    // (step 34) what else is known of it in its Details, closed to begin with, each fact under its own heading
    const more = vm.querySelector("details.mc-more")!;
    expect([more.hasAttribute("open"), more.querySelector("summary")!.textContent]).toEqual([false, "Details"]);
    expect(detailsIn(vm)).toContainEqual(["Host", "instance-1"]);
    expect(detailsIn(vm)).toContainEqual(["Python", "3.11.2"]);
    expect(box.querySelector(".mc-kind")).toBeNull(); // (added with lighthouse machines add: no kind said)
    expect(box.textContent).not.toContain("added with");
    expect(within(vm).getByRole("button", { name: "Remove" })).toBeTruthy();
    expect(box.textContent).toContain("Connection refused");
    // (one not added by kind: no longer reached, nothing on it taken away -- asked first)
    expect(box.textContent).not.toContain("lighthouse machines remove");
    fireEvent.click(within(box).getByRole("button", { name: "Remove" }));
    const ask = within(box).getByRole("group", { name: "Remove box" });
    expect(ask.textContent).toContain("Remove box? Lighthouse stops reaching it; nothing on it is removed.");
    fireEvent.click(within(ask).getByRole("button", { name: "Remove" }));
    await settle();
    expect([made(fake, "machines.remove"), made(fake, "machines.delete")]).toEqual([[{ name: "box" }], []]);
    expect(detailsIn(c1)).toContainEqual(["Folder copied in", "/work/p → /root/p"]);
    expect(c1.textContent).toContain("not added");
  });
  it("removes one Lighthouse added once asked, saying what goes with it", async () => {
    const fake = page({ "machines.delete": { ...RUNNING, what: "remove", machine: "c1", asking: null } });
    await settle();
    const c1 = document.querySelector<HTMLElement>('.mc-row[data-machine="c1"]')!;
    fireEvent.click(within(c1).getByRole("button", { name: "Remove" }));
    const ask = within(c1).getByRole("group", { name: "Remove c1" });
    expect(ask.textContent).toContain("Remove c1? Its container is deleted.");
    expect(made(fake, "machines.delete")).toEqual([]);
    fireEvent.click(within(ask).getByRole("button", { name: "Remove" }));
    await settle();
    expect(made(fake, "machines.delete")).toEqual([{ name: "c1" }]);
  });

  it("adds a machine by its kind: a container on a machine here, a folder copied in", async () => {
    const fake = page({ "machines.create": { ...RUNNING, asking: null } });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Add a machine" }));
    const form = screen.getByRole("form", { name: "Add a machine" });
    expect(within(form).getByText("Needs: Name, Server")).toBeTruthy();
    fireEvent.click(within(form).getByText("A container"));
    const type = (name: string, value: string) =>
      fireEvent.change(form.querySelector(`[name="${name}"]`)!, { target: { value } });
    type("name", "c2");
    type("on", "vm");
    type("folder", "/work/p");
    // the machines a container can run on: This Mac and each connected one that is not a container
    expect([...form.querySelectorAll<HTMLOptionElement>('[name="on"] option')].map((o) => o.value)).toEqual([
      "local",
      "vm",
    ]);
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await settle();
    expect(made(fake, "machines.create")).toEqual([
      { name: "c2", kind: "container", fields: { on: "vm" }, folder: "/work/p" },
    ]);
    expect(screen.queryByRole("form", { name: "Add a machine" })).toBeNull(); // (sent: the form closed)
  });

  it("says why an add was refused, the form kept", async () => {
    page({
      "machines.create": () => {
        throw new Error("the name: vm is taken");
      },
    });
    await settle();
    fireEvent.click(screen.getByRole("button", { name: "Add a machine" }));
    const form = screen.getByRole("form", { name: "Add a machine" });
    fireEvent.change(form.querySelector('[name="name"]')!, { target: { value: "vm" } });
    fireEvent.change(form.querySelector('[name="host"]')!, { target: { value: "example.com" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add" }));
    await settle();
    expect(screen.getByRole("alert").textContent).toContain("the name: vm is taken");
    expect(screen.getByRole("form", { name: "Add a machine" })).toBeTruthy();
  });

  it("shows a job's steps as it goes, and answers what it asks: another folder there", async () => {
    const fake = page({ "machines.jobs": [RUNNING], "machines.answer": { ...RUNNING, asking: null } });
    await settle();
    const job = document.querySelector<HTMLElement>('.mc-job[data-machine="c2"]')!;
    expect(job.textContent).toContain("Adding c2, a container on vm");
    expect(job.textContent).toContain("Python 3.11.16 on c0ffee");
    const ask = within(job).getByRole("group", { name: "Where to copy it" });
    expect(ask.textContent).toContain("/root/p is already on c2. Copy /work/p into it?");
    fireEvent.click(within(ask).getByRole("button", { name: "Another folder" }));
    const there = within(ask).getByRole("textbox", { name: "Folder there" });
    fireEvent.change(there, { target: { value: "relative" } });
    expect(within(ask).getByRole("button", { name: "Copy there" }).hasAttribute("disabled")).toBe(true);
    fireEvent.change(there, { target: { value: "/root/p2" } });
    fireEvent.click(within(ask).getByRole("button", { name: "Copy there" }));
    await settle();
    expect(made(fake, "machines.answer")).toEqual([{ job: "j1", choice: "other", folder: "/root/p2" }]);
  });
  it("(step 32.1) shows a client that dialed in as one: no reach, no home to start there, how it leaves", async () => {
    const mac1: Listed = {
      name: "mac1",
      reach: ["/g/.venv/bin/python", "-m", "lighthouse.core.link.back", "/far/run/back.sock", "python3"],
      home: "/c/windows/srv/node",
      state: "reachable",
      since: 1_700_000_000,
      why: null,
      there: "/c/windows/srv/node",
      dialed: true,
    };
    page({ "machines.list": [...LISTED, mac1], "machines.servers": [] });
    await settle();
    const row = document.querySelector<HTMLElement>('.mc-row[data-machine="mac1"]')!;
    expect(row.querySelector(".mc-kind")!.textContent).toBe("a client that connected here");
    expect(row.textContent).not.toContain("lighthouse.core.link.back");
    expect(detailsIn(row)).toContainEqual(["To disconnect it", "on that machine, run lighthouse client stop"]);
    // (step 34) no server or client started on any machine here: Lighthouses' (the user's, 2026-12-07)
    const buttons = [...document.querySelectorAll(".mc-row button")].map((b) => b.textContent || "");
    expect(buttons.filter((t) => /server|client|lighthouse/i.test(t))).toEqual([]);
  });

  it("(step 27) a platform without the homes' call shows the machines all the same", async () => {
    page({
      "machines.servers": () => {
        throw new Error("no such call");
      },
    });
    await settle();
    expect(document.querySelectorAll(".mc-row").length).toBe(4);
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
