// overview/ (step 15.4), its own rules -- what the conformance suite reaches only by timing: the patches (diff on the
// cases the page's applyHomePatch is held to, written from the Python server's diff by tests/test_sync_patch.py;
// Python's ==; quiet; topics), each read's changes made once for every stream at its base, the hub's rings, the shared
// read (one read for every stream a change woke, read again once another rang or it grew old, again for a change of
// groups across it, the home's fields in their order), and the patches' order on home.watch and /api/stream (whole
// first, then each read's changes from the one sent before; a change of time alone sends nothing; the agent first, the
// home last).
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { applyHomePatch, type HomeChange } from "@lighthouse/protocol";
import { Overview, READ_TRIES } from "../src/overview/overview.ts";
import { answers } from "../src/overview/calls.ts";
import { AgentChanges, gathererKey, Hub } from "../src/overview/hub.ts";
import { diff, quiet, same, type Change } from "../src/overview/patch.ts";
import { pairs, signature, streamRoute, yesNo } from "../src/overview/stream.ts";
import { changesOf, homeOf, topic } from "../src/overview/topics.ts";
import { Version } from "../src/overview/versions.ts";
import { FIELDS, inHome } from "../src/overview/assemble.ts";
import type { CallContext, Streamed } from "../src/interfaces/dispatch.ts";
import type { HomeParts } from "../src/interfaces/overview.ts";
import type { Req } from "../src/interfaces/http.ts";
import { Changes } from "../src/shared/changes.ts";

type Row = Record<string, unknown>;

const FIXTURES = path.join(import.meta.dirname, "../../../frontend/packages/protocol/src/fixtures/home-patches.json");

describe("the home's patches", () => {
  const cases = JSON.parse(fs.readFileSync(FIXTURES, "utf8")) as {
    homes: Row[];
    cases: { name: string; old: number; new: number; changes: Change[] }[];
  };

  it("are the recorded diffs, case by case, and make the new home of the old", () => {
    assert.ok(cases.cases.length > 20);
    for (const c of cases.cases) {
      const old = cases.homes[c.old];
      const now = cases.homes[c.new];
      const got = diff(old, now);
      assert.deepEqual(got, c.changes, c.name);
      assert.deepEqual(applyHomePatch(old, got as HomeChange[]), now, c.name);
    }
  });

  it("find a change where two JSON values differ: objects by keys whatever their order, the rest by value and type", () => {
    assert.ok(same({ a: 1, b: [1, { c: true }] }, { b: [1, { c: true }], a: 1.0 }));
    assert.ok(!same(0, false));
    assert.ok(!same({ c: true }, { c: 1 }));
    assert.ok(!same(null, 0));
    assert.ok(!same([1, 2], [2, 1]));
    assert.ok(!same({ a: 1 }, { a: 1, b: null }));
    assert.deepEqual(diff({ now: 1, x: true }, { now: 1, x: 1 }), [{ kind: "home", id: [], set: { x: 1 } }]);
  });

  it("put a record whole whose fields come in another order, and set the keys of the records a field holds", () => {
    const home = { now: 1, gatherers: [{ name: "g", agents: [{ channel: "a", s: 1 }] }] };
    const reordered = { now: 1, gatherers: [{ agents: [{ channel: "a", s: 1 }], name: "g" }] };
    assert.deepEqual(diff(home, reordered), []); // (the same JSON value: no change)
    const moved = { now: 1, gatherers: [{ agents: [{ channel: "a", s: 1 }], name: "g", x: 1 }] };
    assert.deepEqual(diff(home, moved), [{ kind: "group", id: ["g"], put: moved.gatherers[0] }]);
    const more = {
      now: 1,
      gatherers: [
        {
          name: "g",
          agents: [
            { channel: "b", s: 2 },
            { channel: "a", s: 1 },
          ],
        },
      ],
    };
    assert.deepEqual(diff(home, more), [
      { kind: "group", id: ["g"], set: { agents: ["b", "a"] } },
      { kind: "agent", id: ["g", "b"], put: { channel: "b", s: 2 } },
    ]);
    const unkeyable = { now: 1, gatherers: [{ name: "g" }, { name: "g" }] };
    assert.deepEqual(diff(home, unkeyable), [{ kind: "home", id: [], put: unkeyable }]);
  });

  it("are quiet when only the time read changed", () => {
    assert.ok(quiet([]));
    assert.ok(quiet(diff({ now: 1, titles: {} }, { now: 2, titles: {} })));
    assert.ok(!quiet(diff({ now: 1, titles: {} }, { now: 2, titles: { g: "x" } })));
  });

  it("by topics: the home of those fields and `now`, the changes to the records under them", () => {
    const old = { now: 1, titles: {}, hiding: {}, saved: { g: { a: "t" } }, gatherers: [] };
    const now = { now: 2, titles: { g: "x" }, hiding: {}, saved: { g: { a: "t", b: "u" } }, gatherers: [] };
    const changes = diff(old, now);
    assert.equal(topic("agent"), "gatherers");
    assert.equal(topic("home"), null);
    assert.deepEqual(homeOf(now, ["titles"]), { now: 2, titles: { g: "x" } });
    assert.deepEqual(changesOf(changes, ["titles"]), [{ kind: "home", id: [], set: { now: 2, titles: { g: "x" } } }]);
    assert.deepEqual(changesOf(changes, ["saved"]), [
      { kind: "home", id: [], set: { now: 2 } },
      { kind: "saved", id: ["g"], set: { b: "u" } },
    ]);
    assert.ok(quiet(changesOf(changes, ["hiding"])));
    const put: Change[] = [{ kind: "home", id: [], put: now }];
    assert.deepEqual(changesOf(put, ["hiding"]), [{ kind: "home", id: [], put: { now: 2, hiding: {} } }]);
  });

  it("made once for every stream at one base: each read's changes from it kept, the newest bases kept", () => {
    const first = new Version(1, { now: 1, titles: {} });
    const then = new Version(2, { now: 2, titles: { g: "x" } });
    const got = then.since(first);
    assert.equal(then.since(first), got); // the same changes, not made again
    assert.notEqual(new Version(2, then.home).since(first), got);
    for (let i = 0; i < Version.KEPT; i++) then.since(new Version(0, {}));
    assert.notEqual(then.since(first), got); // pushed out by KEPT newer bases: made again
    assert.deepEqual(new Version(1, { a: [1, 2], b: { 3: "x" } }).home, { a: [1, 2], b: { 3: "x" } });
  });
});

describe("the hub", () => {
  it("wakes every stream's home, and the streams watching the group and agent a change names", async () => {
    const hub = new Hub();
    const a = hub.watch("g", "c1", [
      ["g", "c2"],
      ["h", "c3"],
    ]);
    const b = hub.watch(null, null);
    assert.deepEqual(a.take(), [true, true, new Set([0, 1])]); // a new stream: everything
    b.take();
    hub.ring("g", "c2", "events");
    assert.deepEqual(a.take(), [true, false, new Set([0])]);
    assert.deepEqual(b.take(), [true, false, new Set()]);
    hub.ring(null, null, "list");
    assert.deepEqual(a.take(), [true, true, new Set([0, 1])]);
    assert.equal(await a.wait(5), false); // nothing since
    hub.ring("g");
    assert.equal(await a.wait(5), true);
    assert.deepEqual(hub.shown(), [
      ["g", "c1"],
      ["g", "c2"],
      ["h", "c3"],
    ]);
    hub.drop(a);
    assert.deepEqual(hub.shown(), []);
  });

  it("counts every change but the call log's; hears the parts' changes on the bus, but the log's (the apps')", () => {
    const hub = new Hub();
    const bus = new Changes();
    const stop = hub.follow(bus);
    bus.ring(null, "list");
    hub.ring("g", null, "llm");
    bus.ring("g", "log");
    assert.equal(hub.version, 1);
    const w = hub.watch(null, null);
    w.take();
    bus.ring("g", "log");
    assert.deepEqual(w.take()[0], false);
    stop();
    bus.ring(null, "list");
    assert.equal(hub.version, 1);
  });

  it("names a group as the agent layer names its directory", () => {
    assert.equal(gathererKey(" my group/1 "), "my_group_1");
    assert.equal(gathererKey(".."), "unknown");
    assert.equal(gathererKey(""), "unknown");
  });

  it("rings the agent layer's changes as its feed brings them: one of everything first", async () => {
    const hub = new Hub();
    const w = hub.watch("g", "c1");
    w.take();
    const fed: Row[] = [{ v: 4 }, { v: 5, group: "g", agent: "c1", what: "events" }, { v: 6, what: "llm" }];
    let asked: number | null = -1;
    const changes = new AgentChanges(
      hub,
      (since) => {
        asked = since;
        return (async function* () {
          yield* fed;
        })();
      },
      () => undefined,
    ).start();
    await new Promise((ok) => setTimeout(ok, 10));
    assert.equal(asked, 0);
    assert.equal(hub.version, 2);
    assert.equal(changes.seen, 6);
    assert.deepEqual(w.take(), [true, true, new Set()]);
  });
});

/** A home's parts, faked: the agent layer's home `agentHome` (each read counted), and what the parts keep. */
function parts(o: { agentHome?: () => Row; told?: () => number; slow?: () => Promise<void>; homeOwn?: boolean } = {}) {
  const asked: string[] = [];
  let own = new Map<string, [string, string]>();
  let homeOwnRead = false;
  const groupsOf = new Map<string, string>([["0123456789abcdef", "g"]]);
  const got: HomeParts & { asked: string[]; own(m: Map<string, [string, string]>): void } = {
    asked,
    own: (m) => {
      own = m;
    },
    agents: {
      call: async (op: string) => {
        asked.push(op);
        if (op === "home_agents") {
          await o.slow?.();
          return (
            o.agentHome?.() ?? {
              home: "/nowhere",
              merged: true,
              now: Date.now() / 1000,
              gatherers: [{ name: "g", agents: [{ channel: "c1", session: { session_id: "c1" } }], policy: "p" }],
              harness_info: { claude: {} },
              hook_servers: [],
              running_seconds: 1,
            }
          );
        }
        if (op === "start_options") return { modes: ["a"], harnesses: ["claude"] };
        if (op === "group_names") return ["g", "h"];
        if (op === "detail") return { reads: [] };
        return null;
      },
      feed: async () => {
        throw new Error("no feed");
      },
    },
    rings: async function* () {},
    places: {
      join: (h: Row) => ({
        ...h,
        nodes: [{ id: "group:g", kind: "group", parent: null, name: "Lab", hidden: null, closed: null }],
        items: {},
      }),
      changes: () => 0,
      changesTold: o.told ?? (() => 0),
      listTree: () => ({ nodes: [], items: {} }),
      titles: () => ({ g: "Lab" }),
    },
    marks: {
      saved: () => ({}),
      seen: () => null,
    },
    avatars: {
      avatars: <H>(h: H) => {
        for (const g of (h as Row).gatherers as { agents: Row[] }[]) for (const a of g.agents) a.avatar = "a1";
        return h;
      },
      avatarsKept: <H>(h: H): [H, Record<string, string>] => [h, {}],
    },
    ownAgents: () => own,
    instances: {
      groups: () => new Map(groupsOf),
      open: async () => {
        if (!homeOwnRead && o.homeOwn !== false) groupsOf.set("fedcba9876543210", "");
        homeOwnRead = true;
        return Object.fromEntries([...groupsOf].map(([id, g]) => [id, { id, gatherer: g, attached: [] }]));
      },
      loadGroups: async (groups) => {
        asked.push(`loaded ${groups.join(",")}`);
      },
    },
    installed: { version: () => 3, requests: () => [] },
    notices: {
      read: async () => undefined,
      logsRead: (h: Row) => ((h.gatherers as Row[]) ?? []).map((g) => String(g.name)),
      of: () => ({ "0123456789abcdef": { app: "notes", notices: [], last: null } }),
    },
    listed: async (group) => ({ apps: [], broken: [], instances: group ? [] : [], attached: {} }),
    now: () => Date.now() / 1000,
    say: () => undefined,
  };
  return got;
}

const homeReads = (p: { asked: string[] }) => p.asked.filter((op) => op === "home_agents").length;

describe("the shared read", () => {
  it("supplies launch settings without waiting for workspace data", async () => {
    const p = parts();
    const home = new Overview(p, new Changes());
    const launch = await home.launchOptions();
    assert.deepEqual(p.asked.sort(), ["group_names", "start_options"]);
    assert.deepEqual(launch.harnesses, ["claude"]);
    assert.deepEqual(launch.gatherers, [
      { name: "g", title: "Lab", last: 0, agents: [] },
      { name: "h", title: undefined, last: 0, agents: [] },
    ]);
  });

  it("is the home as the page has it: its fields in their order, the parts' records in it", async () => {
    const p = parts();
    p.own(new Map([["c1", ["notes", "0123456789abcdef"]]]));
    const home = new Overview(p, new Changes());
    const got = await home.read();
    const fields = Object.keys(got);
    const known = FIELDS.filter((f) => fields.includes(f));
    assert.deepEqual(fields.slice(0, known.length), known);
    assert.deepEqual(fields.slice(known.length), [
      "app_groups",
      "instances",
      "cwd",
      "modes",
      "harnesses",
      "home_dir",
      "app_requests",
      "apps_version",
    ]);
    const g = (got.gatherers as Row[])[0];
    assert.deepEqual(Object.keys(g), ["name", "agents", "apps", "policy"]); // its notices after its agents
    const a = (g.agents as Row[])[0];
    assert.equal(a.avatar, "a1");
    assert.equal(a.role, '{"app": "notes", "key": "0123456789abcdef"}');
    assert.equal((a.session as Row).role, a.role);
    assert.deepEqual(got.app_groups, { "0123456789abcdef": "g" }); // (taken before the home's own were read)
    assert.deepEqual(Object.keys(got.instances as Row), ["0123456789abcdef", "fedcba9876543210"]);
    assert.equal(got.apps_version, 3);
    assert.deepEqual(got.nodes, [
      { id: "group:g", kind: "group", parent: null, name: "Lab", hidden: null, closed: null },
    ]); // the list's tree: a group titled
  });

  it("serves every stream a change woke with one read; reads again once another rang, or a page asks unwoken", async () => {
    const p = parts();
    const home = new Overview(p, new Changes());
    const first = await home.versioned(true);
    assert.equal(homeReads(p), 1);
    home.hub.ring("g");
    const woken = await Promise.all([home.versioned(true), home.versioned(true), home.versioned(true)]);
    assert.equal(homeReads(p), 2);
    assert.ok(woken.every((v) => v === woken[0]) && woken[0] !== first);
    assert.equal(woken[0].v, 1);
    assert.equal(await home.versioned(true), woken[0]); // nothing rung since
    await home.read(false);
    assert.equal(homeReads(p), 3); // unwoken: read now
    home.timing.shared = 0;
    await home.versioned(true);
    assert.equal(homeReads(p), 4); // too old: read again
  });

  it("is one read at a time: a stream woken during one waits for it, then reads again for the ring it came with", async () => {
    let go!: () => void;
    let slow: Promise<void> | null = new Promise((ok) => (go = ok));
    const p = parts({ slow: () => slow ?? Promise.resolve() });
    const home = new Overview(p, new Changes());
    const reading = home.versioned(true);
    await new Promise((ok) => setTimeout(ok, 5));
    home.hub.ring(null, null, "list"); // during the read
    const after = home.versioned(true);
    slow = null;
    go();
    const [a, b] = await Promise.all([reading, after]);
    assert.notEqual(a, b);
    assert.equal(a.v, 0);
    assert.equal(b.v, 1);
    assert.equal(homeReads(p), 2);
  });

  it("is read again for a change of groups told during it, READ_TRIES at most", async () => {
    let told = 0;
    const p = parts({ told: () => told++ });
    await new Overview(p, new Changes()).read();
    assert.equal(homeReads(p), READ_TRIES);
  });

  it("gives each agent an app started its role, once", () => {
    const h = { gatherers: [{ name: "g", agents: [{ channel: "c1", session: { role: "mine" } }, { channel: "c2" }] }] };
    inHome(h, new Map([["c1", ["notes", "i1"]]]));
    assert.deepEqual(h.gatherers[0].agents, [{ channel: "c1", session: { role: "mine" } }, { channel: "c2" }]);
  });
});

const signal = () => new AbortController();

function context(ac: AbortController): CallContext {
  return { who: {} as CallContext["who"], instance: null, seat: "s", panel: null, signal: ac.signal };
}

/** The list's tree's nodes of groups titled `titles` ({group: title}), as the home gives them. */
function titled(titles: Record<string, string>): Row[] {
  return Object.entries(titles).map(([g, name]) => ({
    id: `group:${g}`,
    kind: "group",
    parent: null,
    name,
    hidden: null,
    closed: null,
  }));
}

describe("the patches' order", () => {
  it("home.watch: the home whole first, then each read's changes from the one sent before; time alone, nothing", async () => {
    let titles: Record<string, string> = {};
    let now = 1;
    const p = parts({
      agentHome: () => ({ home: "/nowhere", merged: true, now: now++, gatherers: [], hook_servers: [] }),
      homeOwn: false,
    });
    p.places.join = (h: Row) => ({ ...h, nodes: titled(titles), items: {} });
    const home = new Overview(p, new Changes());
    home.timing.coalesce = 0;
    const ac = signal();
    const s = (await answers(home)["home.watch"](context(ac), {})) as Streamed;
    const it = s.items[Symbol.asyncIterator]();
    const first = (await it.next()).value as Row;
    assert.deepEqual(Object.keys(first), ["home", "v"]);
    assert.deepEqual(
      p.asked.filter((x) => x.startsWith("loaded")),
      ["loaded g,h"],
    ); // every group's apps read
    const next = it.next();
    home.hub.ring(null, null, "list"); // time alone: nothing sent
    await new Promise((ok) => setTimeout(ok, 20));
    titles = { g: "Lab" };
    home.hub.ring(null, null, "list");
    const second = (await next).value as Row;
    assert.equal(second.base, first.v);
    assert.equal(second.v, 2);
    assert.deepEqual(_withoutNow(second.changes as Change[]), [
      { kind: "home", id: [], set: { nodes: ["group:g"] } },
      {
        kind: "node",
        id: ["group:g"],
        put: { id: "group:g", kind: "group", parent: null, name: "Lab", hidden: null, closed: null },
      },
    ]);
    ac.abort();
    s.cancel?.();
    assert.equal((await it.next()).done, true);
    assert.equal(home.hub.watches.size, 0);
  });

  it("home.watch by topics: a change of another field sends nothing; the first item those fields alone", async () => {
    let titles: Record<string, string> = {};
    const p = parts({ homeOwn: false });
    p.places.join = (h: Row) => ({ ...h, nodes: titled(titles), items: {} });
    const home = new Overview(p, new Changes());
    home.timing.coalesce = 0;
    const ac = signal();
    const s = (await answers(home)["home.watch"](context(ac), { topics: ["nodes"] })) as Streamed;
    const it = s.items[Symbol.asyncIterator]();
    assert.deepEqual(Object.keys(((await it.next()).value as Row).home as Row), ["now", "nodes"]);
    assert.deepEqual(
      p.asked.filter((x) => x.startsWith("loaded")),
      [],
    ); // no `instances` followed: none read
    const next = it.next();
    home.hub.ring("g", "c1", "events"); // the agents changed: not followed
    await new Promise((ok) => setTimeout(ok, 20));
    titles = { g: "x" };
    home.hub.ring(null, null, "list");
    const got = (await next).value as Row;
    assert.deepEqual(_withoutNow(got.changes as Change[]), [
      { kind: "home", id: [], set: { nodes: ["group:g"] } },
      {
        kind: "node",
        id: ["group:g"],
        put: { id: "group:g", kind: "group", parent: null, name: "x", hidden: null, closed: null },
      },
    ]);
    ac.abort();
    s.cancel?.();
  });

  it("/api/stream: the agent first, each other agent, the home last; then a home-patch; a keep-alive when quiet", async () => {
    let titles: Record<string, string> = {};
    const p = parts({ homeOwn: false });
    p.places.join = (h: Row) => ({ ...h, nodes: titled(titles), items: {} });
    const home = new Overview(p, new Changes());
    home.timing.coalesce = 0;
    home.timing.keepalive = 0.05;
    const req = {
      query: { gatherer: "g", channel: "c1", also: JSON.stringify([["g", "c2"], "x", ["", "c3"]]) },
    } as unknown as Req;
    const res = await streamRoute(home)(req);
    assert.equal(res.headers["content-type"], "text/event-stream");
    const it = res.stream!.pieces[Symbol.asyncIterator]();
    const text = async () => Buffer.from((await it.next()).value as Uint8Array).toString();
    const names = [await text(), await text(), await text()].map((t) => t.split("\n")[0]);
    assert.deepEqual(names, ["event: agent", "event: actor", "event: home"]);
    assert.match(await text(), /^: keepalive/); // (a read of time alone: nothing changed)
    titles = { g: "Lab" };
    home.hub.ring(null, null, "list");
    const patch = await text();
    assert.match(patch, /^event: home-patch\ndata: \{"v":1,"base":0,"changes":\[\{"kind":"home"/);
    res.stream!.close?.();
    assert.equal(home.hub.watches.size, 0);
    assert.equal((await it.next()).done, true);
  });

  it("/api/stream's query: `also` pairs of strings with a group, eight at most; `agent` a yes or no", async () => {
    assert.deepEqual(pairs(JSON.stringify([["g", "c"], ["", "c"], ["g", 1], ["g"], "x"])), [["g", "c"]]);
    assert.deepEqual(pairs("not json"), []);
    assert.equal(pairs(JSON.stringify(Array.from({ length: 12 }, (_, i) => ["g", `c${i}`]))).length, 8);
    assert.equal(yesNo("0", true), false);
    assert.equal(yesNo("Yes", false), true);
    assert.equal(yesNo(undefined, true), true);
    assert.equal(yesNo("maybe", true), undefined);
    const res = await streamRoute(new Overview(parts(), new Changes()))({
      query: { agent: "maybe" },
    } as unknown as Req);
    assert.equal(res.status, 404);
    assert.equal(signature({ now: 1, b: 2, a: [1, { d: 1, c: 2 }] }), signature({ a: [1, { c: 2, d: 1 }], b: 2 }));
  });
});

function _withoutNow(changes: Change[]): Change[] {
  return changes
    .map((c) =>
      c.kind === "home" && c.set
        ? { ...c, set: Object.fromEntries(Object.entries(c.set).filter(([k]) => k !== "now")) }
        : c,
    )
    .filter((c) => !(c.kind === "home" && c.set && !Object.keys(c.set).length && !c.unset));
}
