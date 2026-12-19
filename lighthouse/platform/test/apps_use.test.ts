// (1.32) apps.use and apps.call as apps/calls.ts answers them, on stand-ins of the platform's records: bound to the
// calling instance as the platform holds it now -- moved, its group now; closed, refused -- never reusing an instance
// another Lighthouse instance runs, never Lighthouse's own apps or executors, and the app called told the app as its
// caller, no agent. (The capability check before them: the protocol's vectors; a real platform: test_lighthouse_apps_use.)
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { answers, type Used } from "../src/apps/calls.ts";
import type { Apps } from "../src/apps/apps.ts";
import type { Panels } from "../src/apps/panels.ts";
import type { Caller, Instance } from "../src/interfaces/apps.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";
import type { AgentCalls } from "../src/interfaces/services.ts";

type Row = Record<string, unknown>;
type Answers = ReturnType<typeof answers>;
/** A call's answer as a promise: a refusal thrown at once, rejected. */
const ask = (a: Answers, call: string, c: CallContext, args: Row): Promise<unknown> =>
  Promise.resolve().then(() => a[call](c, args));
const inst = (id: string, app: string, gatherer: string): Instance =>
  ({ id, app, gatherer, folder: "/w", title: "", data: {}, name: "" }) as Instance;

/** The calls' answers over `held` (the instances the platform holds now, by id), `owned` elsewhere (ids another
 * Lighthouse instance runs), `ours` (apps that come with Lighthouse) -> them, what was opened and what was called. */
function platform(held: Instance[], o: { elsewhere?: string[]; ours?: string[]; executor?: string[] } = {}) {
  const byId = new Map(held.map((i) => [i.id, i]));
  const opened: Row[] = [];
  const called: [string, Instance, string, Row, Caller][] = [];
  const host = {
    places: {
      get: (id: string) => byId.get(id) ?? null,
      find: async (group: string, id: string, app: string) => {
        const i = byId.get(id);
        if (!i || i.gatherer !== group || i.app !== app)
          throw Object.assign(new Error(`${id}: not open`), { status: 404 });
        return i;
      },
    },
    need: (name: string) => ({
      manifest: { name, label: name.toUpperCase(), executor: (o.executor ?? []).includes(name) },
    }),
    lighthouses: { elsewhere: (id: string) => ((o.elsewhere ?? []).includes(id) ? { name: "b" } : null) },
    call: async (name: string, i: Instance, tool: string, args: Row, caller: Caller) => {
      called.push([name, i, tool, args, caller]);
      return { content: [{ type: "text", text: "done" }], isError: false };
    },
  } as unknown as Apps;
  const used: Used = {
    instanceAnswers: {
      open: async (body: Row) => {
        opened.push(body);
        const made = inst(`new-${opened.length}`, String(body.app), String(body.gatherer));
        byId.set(made.id, made);
        return made as unknown as Row;
      },
    },
    instances: { firstPartyOf: (name: string) => (o.ours ?? []).includes(name) },
  };
  const a = answers(host, {} as Panels, {} as AgentCalls, "/home", undefined, used);
  const ctx = (bound: Instance) => ({ who: { name: "twit" }, instance: { ...bound } }) as unknown as CallContext;
  return { a, ctx, opened, called };
}

describe("apps/calls.ts: apps.use and apps.call (1.32)", () => {
  it("opens one in the calling instance's group, and calls it with the app as its caller, no agent", async () => {
    const twit = inst("t1", "twit", "g");
    const { a, ctx, opened, called } = platform([twit]);
    const got = (await ask(a, "apps.use", ctx(twit), { app: "browser" })) as Row;
    assert.deepEqual(opened, [{ app: "browser", gatherer: "g", folder: "/w" }]);
    assert.equal(got.link, "ag://browser?instance=new-1");
    await ask(a, "apps.call", ctx(twit), { app: "browser", target: "new-1", tool: "navigate", args: { url: "x" } });
    const [name, target, tool, args, caller] = called[0];
    assert.deepEqual([name, target.id, tool, args], ["browser", "new-1", "navigate", { url: "x" }]);
    assert.deepEqual(caller, { channel: null, gatherer: "g", app: "twit", app_instance: "t1" });
  });

  it("takes the instance it kept while it is open in its group, else opens another", async () => {
    const twit = inst("t1", "twit", "g");
    const { a, ctx, opened } = platform([twit, inst("b1", "browser", "g"), inst("b2", "browser", "h")]);
    assert.equal(
      ((await ask(a, "apps.use", ctx(twit), { app: "browser", kept: "b1" })) as Row).link,
      "ag://browser?instance=b1",
    );
    assert.equal(opened.length, 0);
    await ask(a, "apps.use", ctx(twit), { app: "browser", kept: "b2" }); // (another group's: never)
    await ask(a, "apps.use", ctx(twit), { app: "browser", kept: "gone" });
    assert.equal(opened.length, 2);
  });

  it("is bound to the calling instance as held now: moved, its group now; closed, refused", async () => {
    const bound = inst("t1", "twit", "g"); // (as the call's binding says it)
    const { a, ctx, opened, called } = platform([inst("t1", "twit", "h"), inst("b1", "browser", "g")]);
    await ask(a, "apps.use", ctx(bound), { app: "browser", kept: "b1" }); // (b1 is its old group's: not taken)
    assert.equal(opened[0].gatherer, "h");
    await assert.rejects(
      ask(a, "apps.call", ctx(bound), { app: "browser", target: "b1", tool: "navigate" }),
      /not open/,
    );
    assert.equal(called.length, 0);
    const closed = platform([inst("b1", "browser", "g")]);
    for (const call of ["apps.use", "apps.call"])
      await assert.rejects(
        ask(closed.a, call, closed.ctx(bound), { app: "browser", target: "b1", tool: "navigate" }),
        /t1: not open here, so it can't use another app/,
      );
    assert.equal(closed.opened.length + closed.called.length, 0);
  });

  it("never reuses an instance another Lighthouse instance runs", async () => {
    const twit = inst("t1", "twit", "g");
    const { a, ctx, opened } = platform([twit, inst("b1", "browser", "g")], { elsewhere: ["b1"] });
    const got = (await ask(a, "apps.use", ctx(twit), { app: "browser", kept: "b1" })) as Row;
    assert.equal(got.link, "ag://browser?instance=new-1");
    assert.equal(opened.length, 1);
  });

  it("refuses Lighthouse's own apps and executors, opening and calling nothing", async () => {
    const twit = inst("t1", "twit", "g");
    const { a, ctx, opened, called } = platform([twit, inst("s1", "settings", "g")], {
      ours: ["settings"],
      executor: ["executor"],
    });
    for (const app of ["settings", "executor"]) {
      await assert.rejects(
        ask(a, "apps.use", ctx(twit), { app }),
        /is Lighthouse's own: agents use it, other apps don't/,
      );
      await assert.rejects(ask(a, "apps.call", ctx(twit), { app, target: "s1", tool: "x" }), /is Lighthouse's own/);
    }
    assert.equal(opened.length + called.length, 0);
  });
});
