// Groups' frame (frame.ts), on @lighthouse/kit/testing's FakeLighthouse as Groups' own -- first party, its manifest's
// capabilities: the home followed through home.watch (whole, then its changes; one that does not fit, the home asked
// whole again), the apps' manifests and the group's open instances, and what it asks of the page by the system tier
// (layout.follow, notify.say) and of its frame (ui.close).
import { FakeLighthouse } from "@lighthouse/kit/testing";
import { afterEach, describe, expect, it } from "vitest";
import { frameHost, TOPICS, type PanelLighthouse } from "./frame";

const CAPABILITIES = { home: true, organize: true, layout: true, notifications: true };
const settle = () => new Promise((r) => setTimeout(r, 0));
let fake: FakeLighthouse;
const made = () => fake.calls.map((c) => c.call);

function groups(answers: Record<string, unknown> = {}) {
  fake = new FakeLighthouse({
    manifest: { name: "groups", label: "Groups", capabilities: CAPABILITIES },
    firstParty: true,
    instance: { app: "groups", label: "Groups", group: "demo", id: "g0000000000000001", title: "", folder: null },
    answers: answers as Record<string, never>,
  });
  return frameHost(fake.lighthouse as unknown as PanelLighthouse);
}
afterEach(() => fake?.streams().forEach((s) => !s.closed && s.end()));

const HOME = {
  merged: true,
  gatherers: [{ name: "demo", agents: [{ channel: "c1", name: null }] }],
  instances: {
    n1: { id: "n1", app: "notepad", gatherer: "demo", folder: null, title: "List", name: "", attached: [] },
  },
  apps_version: 1,
};

describe("Groups' frame", () => {
  it("follows the home: whole, then its changes; one that does not fit asks for it whole again", async () => {
    const host = groups();
    let told = 0;
    host.onHome(() => told++);
    expect(fake.made("home.watch")).toEqual([{ topics: TOPICS }]);
    expect(host.home()).toBeNull();
    fake.push("home.watch", { home: HOME, v: 3 });
    expect(host.home()?.gatherers.map((g) => g.name)).toEqual(["demo"]);
    fake.push("home.watch", {
      v: 4,
      base: 3,
      changes: [{ kind: "home", id: [], set: { merged: false } }],
    });
    expect(host.home()?.merged).toBe(false);
    expect(told).toBe(2);
    fake.streams("home.watch")[0].push({ v: 9, base: 7, changes: [] }); // not from the home it has: asked whole again
    await settle();
    expect(fake.made("home.watch").length).toBe(2);
    expect(fake.streams("home.watch")[0].closed).toBe(true);
  });

  it("knows a group's open apps with their manifests, read again as the apps found change", async () => {
    const host = groups({
      "apps.list": { apps: [{ name: "notepad", label: "Notepad", instances: "one" }], broken: [] },
    });
    fake.push("home.watch", { home: HOME, v: 1 });
    await settle();
    expect(host.manifest("notepad")?.label).toBe("Notepad");
    expect(host.apps("demo")).toEqual([
      {
        app: { name: "notepad", label: "Notepad", instances: "one" },
        id: "n1",
        title: "List",
        name: "",
        folder: null,
        group: "demo",
      },
    ]);
    expect(host.apps("lab")).toEqual([]);
    fake.push("home.watch", { home: { ...HOME, apps_version: 2 }, v: 2 });
    await settle();
    expect(made().filter((c) => c === "apps.list").length).toBe(2);
  });

  it("asks the page to follow a change (the home asked whole again too), says what was done, closes by ui.close", async () => {
    const host = groups();
    await host.follow({ group: "demo", to: "lab", actors: ["c1"], apps: [], open: [5] });
    expect(fake.made("layout.follow")).toEqual([{ group: "demo", to: "lab", actors: ["c1"], apps: [], open: [5] }]);
    expect(fake.made("home.watch").length).toBe(2);
    host.say("Moved to the lab group");
    host.close();
    await settle();
    expect(fake.made("notify.say")).toEqual([{ text: "Moved to the lab group" }]);
    expect(made()).toContain("ui.close");
    expect(host.avatarSrc({ avatar: "animal/fox" })).toBe(`${fake.origin}/avatars/animal/fox.svg`);
    expect(host.avatarSrc({ avatar: "animal/owl", role: "coordinator" })).toBe(
      `${fake.origin}/avatars/animal/owl.svg?frame=hexagon`,
    );
    expect(host.avatarSrc({ avatar: null })).toBeNull();
  });
});
