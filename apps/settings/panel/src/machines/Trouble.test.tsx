// Settings' Machines' trouble (DESIGN.md, Step 25, 1, "Trouble"; Trouble.tsx, diagnose.ts, store.ts): a machine that is
// down says what failed -- its cause in plain words, how its last try ended, what its reach wrote -- and when it is
// tried next; Try again asks machines.retry; Diagnose starts an actor on its own under the latest active group, in
// Lighthouse's home folder, given the brief as Settings' own message (kind "diagnose"), and shows it -- none started where
// the home can't start one on its own.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fakeLighthouse } from "../testing";
import { brief, DIAGNOSE, startOf } from "./diagnose";
import { MachinesPage } from "./MachinesPage";
import { machinesOf, nextSaid, troubled } from "./model";
import { showing, useMachines } from "./store";
import type { Details, Listed } from "./types";

const NOW = 1_700_000_000;
const SAID =
  "ERROR: (gcloud.compute.ssh) There was a problem refreshing your current auth tokens: Reauthentication failed.\nPlease run:\n$ gcloud auth login";
const HINT = "gcloud's login on this Mac has expired. Run `gcloud auth login` in a terminal here, then Try again.";
const LISTED: Listed[] = [
  { name: "local", reach: [], home: "/h", state: "reachable", since: null, why: null, there: "/h" },
  {
    name: "vm",
    reach: ["gcloud", "compute", "ssh", "--zone", "z", "vm", "--project", "p", "--quiet", "--", "python3"],
    home: "~/.lighthouse-node",
    state: "unreachable",
    since: NOW,
    why: "its far end did not start: its pipe closed (its reach ended: 1)",
    there: null,
  },
  {
    name: "box",
    reach: ["ssh", "box", "python3"],
    home: "~/.g",
    state: "reachable",
    since: NOW,
    why: null,
    there: "/g",
  },
];
const DOWN: Details = {
  name: "vm",
  listed: true,
  made: true,
  kind: "gcloud",
  python: "3.11.2",
  hostname: "instance-1",
  home_dir: "/home/u",
  made_home: true,
  added: NOW,
  container: null,
  copied: null,
  said: SAID,
  hint: HINT,
  next: Date.now() / 1000 + 40,
  tries: 479,
};
const HOME = {
  merged: true,
  home_dir: "/Users/u",
  gatherers: [
    { name: "old", last: 10, agents: [] },
    { name: "self:x", alone: true, last: 99, agents: [] },
    { name: "work", last: 50, agents: [] },
  ],
};

function page(answers: Record<string, unknown> = {}) {
  const fake = fakeLighthouse({
    "machines.list": LISTED,
    "machines.details": [DOWN],
    "machines.jobs": [],
    "machines.servers": [],
    ...answers,
  });
  render(<MachinesPage />);
  return fake;
}
const settle = () => act(async () => new Promise((r) => setTimeout(r, 0)));

beforeEach(() =>
  useMachines.setState({
    machines: null,
    jobs: [],
    servers: {},
    error: "",
    adding: false,
    opened: null,
    retrying: [],
    diagnosing: null,
  }),
);
afterEach(() => {
  showing(false);
  cleanup();
});

describe("the rules", () => {
  it("shows trouble only under a listed machine that is down; when it is tried next, in words", () => {
    const all = machinesOf(LISTED, [DOWN]);
    expect(all.map((m) => [m.name, troubled(m)])).toEqual([
      ["local", false],
      ["vm", true],
      ["box", false],
    ]);
    expect(nextSaid({ next: NOW + 40, tries: 3 }, NOW * 1000)).toBe("Next try in 40 s");
    expect(nextSaid({ next: NOW + 300, tries: 3 }, NOW * 1000)).toBe("Next try in 5 min");
    expect(nextSaid({ next: null, tries: 3 }, NOW * 1000)).toBe("Trying again now…");
    expect(nextSaid({ next: null, tries: null }, NOW * 1000)).toBe(""); // (an older platform: nothing said)
  });

  it("starts the diagnosing agent under the latest active group, in Lighthouse's home folder -- none where it can't", () => {
    expect(startOf(HOME, "/h")).toEqual({ group: "work", cwd: "/h" });
    expect(startOf(HOME)).toEqual({ group: "work", cwd: "/Users/u" }); // (not known: the user's home folder)
    expect(startOf({ ...HOME, merged: false })).toBeNull();
    expect(startOf({ merged: true, gatherers: [] })).toBeNull();
  });

  it("briefs it: what Lighthouse knows, how to work, what it asks first, what only the user can do", () => {
    const all = machinesOf(LISTED, [DOWN]);
    const text = brief(all[1], all);
    expect(text).toContain(`Lighthouse can't reach the machine "vm"`);
    expect(text).toContain("`gcloud compute ssh --zone z vm --project p --quiet -- python3`");
    expect(text).toContain("(479 tries so far)");
    expect(text).toContain("its pipe closed (its reach ended: 1)");
    expect(text).toContain("    ERROR: (gcloud.compute.ssh)"); // (the reach's words, as written, set off)
    expect(text).toContain(`Lighthouse's guess at the cause: ${HINT}`);
    expect(text).toContain("/h/logs/machines/vm.log");
    expect(text).toContain("lighthouse machines retry vm");
    expect(text).toContain("Don't edit Lighthouse's code");
    expect(text).toContain("remove the machine, add it again, or change how it's reached");
    expect(text).toContain("stop or delete anything on the machine itself");
    expect(text).toContain("touch my credentials");
    expect(text).toContain("`! <command>`");
    // (where Lighthouse runs as the home calls it -- none said here: This Mac -- and the tool its reach runs)
    expect(text).toContain("or with this Mac's link to it");
    expect(text).toContain("check this Mac's side: network and DNS, `gcloud` and the logins and keys it uses.");
    expect(text).toContain("- Fix what you can on this Mac,");
  });

  it("names where Lighthouse runs as its home does -- a Linux home its host -- and the reach's own tool", () => {
    const all = machinesOf([{ ...LISTED[0], label: "build-box" }, LISTED[1], LISTED[2]], [{ ...DOWN, hint: null }]);
    const ssh = machinesOf(
      [
        { ...LISTED[0], label: "build-box" },
        { ...LISTED[1], reach: ["ssh", "vm", "python3"] },
      ],
      [],
    );
    const text = brief(all[1], all);
    expect(text).toContain("or with build-box's link to it");
    expect(text).toContain("- Fix what you can on build-box,");
    expect(text).not.toMatch(/\bMac\b/);
    expect(brief(ssh[1], ssh)).toContain(
      "check build-box's side: network and DNS, `ssh` and the logins and keys it uses.",
    );
  });
});

describe("the page", () => {
  it("says what failed under a machine that is down: its cause, how its try ended, what its reach wrote, its next try", async () => {
    page();
    showing(true);
    await settle();
    const vm = await screen.findByRole("group", { name: "What failed on vm" });
    expect(vm.querySelector(".mc-hint")!.textContent).toBe(HINT);
    expect(vm.querySelector(".mc-why")!.textContent).toContain("its pipe closed");
    expect(within(vm).getByLabelText("What its reach wrote").textContent).toBe(SAID);
    expect(vm.querySelector(".mc-next")!.textContent).toMatch(/^Next try in \d+ s$/);
    expect(screen.queryByRole("group", { name: "What failed on box" })).toBeNull();
  });

  it("tries it again now: machines.retry", async () => {
    const fake = page({ "machines.retry": { name: "vm", state: "unreachable" } });
    showing(true);
    const vm = await screen.findByRole("group", { name: "What failed on vm" });
    fireEvent.click(within(vm).getByRole("button", { name: "Try again" }));
    await settle();
    expect(fake.made("machines.retry")).toEqual([{ name: "vm" }]);
  });

  it("diagnoses it: an agent on its own, given the brief as Settings' message of kind diagnose, shown", async () => {
    const fake = page({
      "home.read": HOME,
      "agents.create": { session_id: "c0ffee00", gatherer: "self:c0ffee00" },
      "agents.send": { channel: "c0ffee00", queued: false, terminal: false },
      "layout.show": null,
    });
    showing(true);
    const vm = await screen.findByRole("group", { name: "What failed on vm" });
    fireEvent.click(within(vm).getByRole("button", { name: "Diagnose" }));
    await settle();
    await settle();
    expect(fake.made("agents.create")).toEqual([{ group: "work", cwd: "/h", alone: true }]);
    const [sent] = fake.made("agents.send") as { channel: string; text: string; said: object; group: string }[];
    expect(sent.channel).toBe("c0ffee00");
    expect(sent.said).toEqual({ kind: DIAGNOSE, fields: { machine: "vm", kind: "gcloud" }, by_user: false });
    expect(sent.group).toBe("self:c0ffee00");
    expect(sent.text).toContain(`Lighthouse can't reach the machine "vm"`);
    expect(fake.made("layout.show")).toEqual([{ group: "self:c0ffee00", item: "c0ffee00", focus: true }]);
  });

  it("starts none where the home can't start an agent on its own, and says so", async () => {
    const fake = page({ "home.read": { ...HOME, merged: false } });
    showing(true);
    const vm = await screen.findByRole("group", { name: "What failed on vm" });
    fireEvent.click(within(vm).getByRole("button", { name: "Diagnose" }));
    await settle();
    expect(fake.made("agents.create")).toEqual([]);
    expect(screen.getByRole("alert").textContent).toContain("can't start an agent on its own");
  });
});
