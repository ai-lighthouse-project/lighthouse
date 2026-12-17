import { describe, expect, it } from "vitest";
import { LOCAL, type MachineSeen } from "./executors";
import {
  instanceLabel,
  instanceName,
  instancesOffered,
  kindOf,
  peerFilesOn,
  runsOnOffered,
  THIS_LIGHTHOUSE,
  thisInstanceLabel,
} from "./instances";

const seen = (name: string, more: Partial<MachineSeen> = {}): MachineSeen => ({
  name,
  reach: [],
  home: "",
  state: "reachable",
  since: null,
  why: null,
  there: null,
  ...more,
});
const machines = [
  seen(LOCAL, { label: "This Mac" }),
  seen("mac-client", { client: true }),
  seen("box"),
  seen("vm", { state: "unreachable", since: 1000 }),
  seen("spare", { used: false }),
];

describe("instances (step 34)", () => {
  it("names each by instance, its kind after it: this home This Lighthouse, never a machine's name", () => {
    expect(["local", null, "mac-client", "box", "gone"].map((n) => kindOf({ machines }, n))).toEqual([
      "server",
      "server",
      "full client",
      "backend-only client",
      "backend-only client",
    ]);
    expect([instanceName(LOCAL), instanceName(undefined), instanceName("box")]).toEqual([
      THIS_LIGHTHOUSE,
      THIS_LIGHTHOUSE,
      "box",
    ]);
    expect(["local", "mac-client", "box"].map((n) => instanceLabel({ machines }, n))).toEqual([
      "This Lighthouse",
      "mac-client · a full client",
      "box · a backend-only client",
    ]);
  });

  it("offers every instance this home uses (in its order), for commands; only it and its full clients for where an agent runs", () => {
    const ago = (t: number | null | undefined) => `${t} s`;
    expect(instancesOffered({ machines }, ago)).toEqual([
      { name: LOCAL, label: "This Lighthouse", trouble: "", kind: "server" },
      { name: "mac-client", label: "mac-client · a full client", trouble: "", kind: "full client" },
      { name: "box", label: "box · a backend-only client", trouble: "", kind: "backend-only client" },
      {
        name: "vm",
        label: "vm · a backend-only client",
        trouble: "unreachable since 1000 s",
        kind: "backend-only client",
      },
    ]);
    expect(runsOnOffered({ machines }).map((i) => i.name)).toEqual([LOCAL, "mac-client"]);
    // (34c) a full client with no window: offered for commands, never to run an agent in, said so
    const nowin = machines.map((x) => (x.name === "mac-client" ? { ...x, window: false as const } : x));
    expect(runsOnOffered({ machines: nowin }).map((i) => i.name)).toEqual([LOCAL]);
    expect(instancesOffered({ machines: nowin }).find((i) => i.name === "mac-client")?.label).toBe(
      "mac-client · a full client, no window",
    );
    // (a home listing none: itself alone)
    expect(runsOnOffered({ machines: [] }).map((i) => i.label)).toEqual([THIS_LIGHTHOUSE]);
  });

  it("(the user's) says this instance as any other client where its server lists it: its alias, then its machine", () => {
    const home = {
      machines: [seen(LOCAL, { label: "This Mac" })],
      this_instance: { id: "me", name: "mac-full", machine: "laptop-1" },
      launch_instances: [{ id: "peer", name: "vm-full", machine: "instance-1", up: true }],
    };
    expect(thisInstanceLabel(home)).toBe("mac-full · laptop-1");
    expect(runsOnOffered(home).map((i) => [i.name, i.label])).toEqual([
      [LOCAL, "mac-full · laptop-1"],
      ["lighthouse:peer", "vm-full · instance-1"],
    ]);
    // (its machine not said twice where it is its alias; a whole home's own, listed by no server: This Lighthouse)
    expect(thisInstanceLabel({ this_instance: { id: "me", name: "mac", machine: "mac" } })).toBe("mac");
    expect(thisInstanceLabel({ machines })).toBe(THIS_LIGHTHOUSE);
  });

  it("finds another client's files on the machine of this home's it runs on, else through the client itself", () => {
    const home = {
      machines: [seen(LOCAL, { label: "This Mac" }), seen("vm", { used: false })],
      launch_instances: [
        { id: "a1", name: "vm-full", machine: "vm", up: true },
        { id: "b2", name: "mac-two", machine: "This Mac", up: true },
        { id: "c3", name: "far", machine: "far.example", up: false },
      ],
    };
    expect(peerFilesOn(home, "vm-full")).toBe("vm"); // (one not used as a client of this home: read all the same)
    expect(peerFilesOn(home, "mac-two")).toBe(LOCAL);
    expect(peerFilesOn(home, "far")).toBe("lighthouse:c3");
    expect(peerFilesOn(home, "gone")).toBeNull();
    expect(peerFilesOn(home, null)).toBeNull();
  });
});
