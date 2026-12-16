// A remote pick in a start box: the agent starts here, its commands' executor at the folder picked there (commands_folder),
// and This Mac's pick is the start as it was.
import { describe, expect, it } from "vitest";
import { createArgs, pickedWhere, remoteMachine, startDir } from "./start-where";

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
