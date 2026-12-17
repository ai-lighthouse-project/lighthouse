// A remote pick in a start box: the agent starts here, its commands' executor at the folder picked there (commands_folder),
// and This Mac's pick is the start as it was.
import { describe, expect, it } from "vitest";
import { createArgs, pickedStart, pickedWhere, remoteMachine, startDir } from "./start-where";

describe("a start box's remote pick", () => {
  it("is a remote machine only when it is not This Mac", () => {
    expect(remoteMachine("local")).toBeUndefined();
    expect(remoteMachine(undefined)).toBeUndefined();
    expect(remoteMachine("vm")).toBe("vm");
  });

  it("keeps the agent local and gives the typed folder to its commands on a remote pick", () => {
    expect(startDir("vm", "/srv/proj", "/Users/me")).toBe("/Users/me");
    expect(startDir("local", "/Users/me/proj", "/Users/me")).toBe("/Users/me/proj");
  });

  it("sends the commands machine with the folder picked there, and nothing for This Mac", () => {
    const remote = pickedWhere("vm", "/srv/proj", {});
    expect(createArgs(remote, "/Users/me")).toEqual({ commands_on: "vm", commands_folder: "/srv/proj" });
    expect(createArgs(pickedWhere("local", "/x", {}), "/Users/me")).toEqual({});
  });
});

describe('a "+" line\'s Where (2026-12-16)', () => {
  const local = "/Users/me/demo";
  it("starts another Lighthouse's run in the folder picked there: its cwd, sent as its folder", () => {
    const { cwd, where } = pickedStart({ machine: "lighthouse:p2", dir: "~/work/api" }, local);
    expect(cwd).toBe("~/work/api");
    expect(createArgs(where, cwd)).toEqual({ machine: "lighthouse:p2", folder: "~/work/api" });
  });

  it("keeps the agent here on a commands machine, its commands' executor at the folder picked there", () => {
    const { cwd, where } = pickedStart({ machine: "local", commands: "vm", dir: "/srv/build" }, local);
    expect(cwd).toBe(local);
    expect(createArgs(where, cwd)).toEqual({ commands_on: "vm", commands_folder: "/srv/build" });
  });

  it("runs a full client's in the folder picked there, the agent's own here; none said, as before", () => {
    const { cwd, where } = pickedStart({ machine: "mac", dir: "~/elsewhere" }, local);
    expect(cwd).toBe(local);
    expect(createArgs(where, cwd)).toEqual({ machine: "mac", folder: "~/elsewhere" });
    const before = pickedStart({ machine: "mac" }, local);
    expect(createArgs(before.where, before.cwd)).toEqual({ machine: "mac", folder: "~/demo" });
  });

  it("keeps a full client's commands where its Where says, apart from its folder there (34b's payload)", () => {
    const here = pickedStart({ machine: "mac", commands: "local" }, local);
    expect(here.cwd).toBe(local);
    expect(createArgs(here.where, here.cwd)).toEqual({ machine: "mac", folder: "~/demo", commands_on: "local" });
    const there = pickedStart({ machine: "mac", commands: "vm", dir: "~/elsewhere" }, local);
    expect(there.cwd).toBe(local);
    expect(createArgs(there.where, there.cwd)).toEqual({ machine: "mac", folder: "~/elsewhere", commands_on: "vm" });
  });

  it("takes a folder typed here as the one it starts in; none said, the place's", () => {
    expect(pickedStart({ machine: "local", dir: "~/demo/sub" }, local)).toEqual({ cwd: "~/demo/sub", where: {} });
    expect(pickedStart({ machine: "local" }, local)).toEqual({ cwd: local, where: {} });
  });
});
