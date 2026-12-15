import { describe, expect, it } from "vitest";
import { createArgs, whereOf, whereWords } from "./start-where";

describe("where a new agent runs (step 34b)", () => {
  it("keeps only what differs from the defaults: this home, its commands where it runs", () => {
    expect(whereOf(undefined)).toEqual({});
    expect(whereOf({ machine: "local" })).toEqual({});
    expect(whereOf({ machine: "local", commands: "local" })).toEqual({});
    expect(whereOf({ machine: "mac", commands: "mac" })).toEqual({ machine: "mac" });
    expect(whereOf({ machine: "mac", commands: "local" })).toEqual({ machine: "mac", commands: "local" });
    expect(whereOf({ machine: "local", commands: "box" })).toEqual({ commands: "box" });
  });

  it("asks agents.create for its run on a full client at its folder's last part, its commands apart", () => {
    expect(createArgs({}, "/w/proj")).toEqual({});
    expect(createArgs({ machine: "mac" }, "/w/proj/")).toEqual({ machine: "mac", folder: "~/proj" });
    expect(createArgs({ commands: "box" }, "/w/proj")).toEqual({ commands_on: "box" });
    expect(createArgs({ machine: "mac", commands: "local" }, "/w/proj")).toEqual({
      machine: "mac",
      folder: "~/proj",
      commands_on: "local",
    });
  });

  it("says it by instance in a box's head", () => {
    expect(whereWords({})).toBe("");
    expect(whereWords({ machine: "mac" })).toBe(" · on mac");
    expect(whereWords({ commands: "box" })).toBe(" · its commands on box");
    expect(whereWords({ machine: "mac", commands: "local" })).toBe(" · on mac · its commands on This Lighthouse");
  });
});
