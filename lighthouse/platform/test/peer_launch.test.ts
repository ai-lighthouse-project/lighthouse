// shared/peer_launch.ts's word of this Lighthouse instance itself (the home read's `this_instance`): its alias and its
// machine as its server lists it -- what a "+" says it by, as it says every other client -- apart from the clients a
// launch may be sent to (`choices`: every one but it).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { PeerLaunch } from "../src/shared/peer_launch.ts";

const router = (own: string | null) => ({
  own,
  list: [
    { id: "me", name: "mac-full", machine: "laptop-1", up: true, home: "/h" },
    { id: "peer", name: "vm-full", machine: "instance-1", up: false, home: "/g" },
  ],
  waitReady: async () => {},
  ask: async () => null,
  serve: () => {},
});

describe("this instance, as its server lists it", () => {
  it("says its own alias and machine, and offers every other client to launch on", () => {
    const launch = new PeerLaunch(router("me") as never, {} as never);
    assert.deepEqual(launch.own(), { id: "me", name: "mac-full", machine: "laptop-1" });
    assert.deepEqual(launch.choices(), [{ id: "peer", name: "vm-full", machine: "instance-1", up: false }]);
  });

  it("says each client's machine by the name the page's Machines lists it by; a host it does not know, as it is", () => {
    const named = (host: string) => ({ "laptop-1": "This Mac" })[host] ?? null;
    const launch = new PeerLaunch(router("me") as never, {} as never, named);
    assert.deepEqual(launch.own(), { id: "me", name: "mac-full", machine: "This Mac" });
    assert.deepEqual(launch.choices(), [{ id: "peer", name: "vm-full", machine: "instance-1", up: false }]);
    const there = new PeerLaunch(router("peer") as never, {} as never, named);
    assert.deepEqual(there.choices(), [{ id: "me", name: "mac-full", machine: "This Mac", up: true }]);
  });

  it("says none where it is listed by no server: a whole home's own", () => {
    assert.equal(new PeerLaunch(router(null) as never, {} as never).own(), null);
    assert.equal(new PeerLaunch({ ...router("gone"), list: [] } as never, {} as never).own(), null);
    // (its server's only instance: no client among clients -- "This Lighthouse", as a home's read was recorded)
    const alone = { ...router("me"), list: router("me").list.slice(0, 1) };
    assert.equal(new PeerLaunch(alone as never, {} as never).own(), null);
  });
});
