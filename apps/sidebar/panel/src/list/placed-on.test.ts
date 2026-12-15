// (step 34c) An app instance's card says where it runs where that is not this Lighthouse: "on <instance>".
import { describe, expect, it } from "vitest";
import { placedOn } from "./CardTask";
import type { AppItem } from "./types";

const item = (inst: unknown) =>
  ({ app: {}, id: "i1", title: "Notes", name: "", folder: null, group: "g", inst }) as AppItem;

describe("an app's instance, where it runs", () => {
  it("says the instance where it is not this Lighthouse, nothing where it is", () => {
    expect(placedOn(item({ machine: "mac-client" }))).toBe("on mac-client");
    expect([placedOn(item({ machine: "local" })), placedOn(item({})), placedOn(item(null))]).toEqual([
      null,
      null,
      null,
    ]);
  });
});
