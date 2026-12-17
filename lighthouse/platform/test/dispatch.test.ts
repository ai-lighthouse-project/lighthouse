// connections/dispatch/: the one capability check and dispatch (connections/dispatch/gate.ts) and a connection speaking
// the apps' protocol (connections/dispatch/connection.ts), on a transport of the test's: the hellos (the page's calls,
// a panel's by its app's capabilities, another major version refused), a call answered by the part that registered it,
// refused by the check in the Python server's words (the interface's vectors pin the check itself: @lighthouse/protocol's
// tests), a call no part answers refused, a stream's items until it is cancelled, a handler's call to the
// other side.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { PROTOCOL, TYPED } from "@lighthouse/protocol";
import {
  COMPOSITOR,
  Dispatch,
  kindOf,
  panelCalls,
  SERVED,
  systemOf,
  UNBOUND,
} from "../src/connections/dispatch/dispatch.ts";
import { pageConnection, panelConnection } from "../src/connections/dispatch/protocol_connection.ts";
import { ownerOf } from "../src/connections/dispatch/answered_by.ts";
import { AppError, Streamed, type Principal, type Transport } from "../src/interfaces/dispatch.ts";

const DEFINITION = path.resolve(import.meta.dirname, "../../../lighthouse/platform/protocols/definition.json");
const definition = JSON.parse(fs.readFileSync(DEFINITION, "utf8")) as {
  calls: Record<string, { where: string; unbound?: boolean }>;
  system: Record<string, { where: string }>;
};

class Fake implements Transport {
  sent: Record<string, unknown>[] = [];
  closedWith: number | null = null;
  private waiters: (() => void)[] = [];
  send(m: Record<string, unknown>): Promise<void> {
    this.sent.push(m);
    for (const w of this.waiters.splice(0)) w();
    return Promise.resolve();
  }
  close(code: number): void {
    this.closedWith = code;
  }
  /** the first message sent that `test` holds, waited for */
  async next(test: (m: Record<string, unknown>) => boolean): Promise<Record<string, unknown>> {
    for (;;) {
      const got = this.sent.find(test);
      if (got) return got;
      await new Promise<void>((ok) => this.waiters.push(ok));
    }
  }
}

const app = (name: string, capabilities: Record<string, unknown>, firstParty = false): Principal => ({
  name,
  manifest: {
    name,
    label: name[0].toUpperCase() + name.slice(1),
    capabilities,
  },
  firstParty,
  instanced: false,
  serves: null,
});

describe("the gate's tables", () => {
  it("UNBOUND is the definition's unbound calls; every call of the server's has its part", () => {
    assert.deepEqual(
      [...UNBOUND].sort(),
      Object.entries(definition.calls)
        .filter(([, c]) => c.unbound)
        .map(([n]) => n)
        .sort(),
    );
    for (const [name, c] of [...Object.entries(definition.calls), ...Object.entries(definition.system)])
      if (c.where !== "panel") assert.ok(ownerOf(name), `${name}: no part answers it`);
  });
  it("the page may call the system tier's calls and the public ones that need no instance", () => {
    assert.deepEqual(SERVED, [...new Set([...Object.keys(TYPED.system), "agents.harnesses"])].sort());
    assert.ok(COMPOSITOR.serves?.has("home.read") && !COMPOSITOR.serves?.has("events.read"));
  });
  it("a panel's calls: the definition's for both sides, its own, the system tier's of a first party app's capabilities", () => {
    const plain = panelCalls();
    assert.ok(plain.includes("ui.on_message") && plain.includes("requests.stream") && plain.includes("agents.state"));
    assert.ok(!plain.includes("home.read") && !plain.includes("panels.tell")); // (system; the backend's alone)
    assert.deepEqual(systemOf({ name: "x", capabilities: { home: true, chat: false } }, false), []);
    assert.deepEqual(systemOf({ name: "x", capabilities: { home: true, chat: false } }, true), ["home"]);
    assert.ok(panelCalls(["home"]).includes("home.read"));
  });
  it("kinds as the protocol says them", () => {
    assert.equal(kindOf(new AppError("x", 403)), "refused");
    assert.equal(kindOf(new AppError("x", 409, "busy")), "busy");
    assert.equal(kindOf(502), "gone");
    assert.equal(kindOf(418), "error");
  });
});

describe("serve: checked once, answered by its part", () => {
  it("refuses what it may not take, and says what no part answers", async () => {
    const gate = new Dispatch();
    const page = COMPOSITOR;
    await assert.rejects(gate.serve(page, "nope.nothing", {}), /nope.nothing: no such call/);
    await assert.rejects(gate.serve(page, "events.read", { types: 5 }), /events.read: apps answers none here/); // (first)
    gate.answer("apps", { "events.read": () => [] });
    gate.answer("agents", { "agents.send": () => ({}) });
    await assert.rejects(
      gate.serve(page, "events.read", { types: ["x"] }),
      (e: AppError) => e.status === 404 && /not a call The page makes/.test(e.message),
    );
    await assert.rejects(gate.serve(page, "agents.send", { channel: 5 }), (e: AppError) => kindOf(e) === "invalid");
    await assert.rejects(gate.serve(page, "home.read", {}), (e: AppError) =>
      /home.read: overview answers none here/.test(e.message),
    );
    const notepad = app("notepad", {});
    await assert.rejects(
      gate.serve(notepad, "home.read", {}, { side: "panel" }),
      (e: AppError) => kindOf(e) === "refused" || kindOf(e) === "not_found",
    );
    gate.answer("overview", { "home.read": (c) => ({ by: c.who.name }) });
    assert.deepEqual(await gate.serve(page, "home.read", {}), {
      by: "compositor",
    });
    assert.throws(() => gate.answer("relationships", { "home.read": () => 1 }), /answered by overview\/ already/);
  });
});

describe("the Sidebar's and the Launcher's Browse: a folder listing, and no change to any machine", () => {
  // what each first party manifest holds now (apps/sidebar/app.toml, apps/launcher/app.toml: organize and docs, no
  // machines): the listing is organize's (read only), and add, remove and port (the machines capability's) are refused
  for (const name of ["sidebar", "launcher"]) {
    it(`${name}: machines.listing answers; machines.add, machines.remove and machines.port are refused by the check`, async () => {
      const gate = new Dispatch();
      const seen: string[] = [];
      gate.answer("machines", {
        "machines.listing": (_c, args) => (seen.push(String(args.name ?? "")), { folders: ["work"] }),
        "machines.add": () => seen.push("add") && null,
        "machines.remove": () => seen.push("remove") && null,
        "machines.port": () => seen.push("port") && null,
      });
      const panel = app(name, { organize: true, docs: true }, true);
      assert.deepEqual(await gate.serve(panel, "machines.listing", { name: "vm", dir: "/srv" }, { side: "panel" }), {
        folders: ["work"],
      });
      for (const [call, args] of [
        ["machines.add", { name: "x", reach: ["ssh", "x"] }],
        ["machines.remove", { name: "vm" }],
        ["machines.port", { machine: "vm", port: 80 }],
      ] as const) {
        await assert.rejects(
          gate.serve(panel, call, args, { side: "panel" }),
          (e: AppError) => kindOf(e) === "refused",
          call,
        );
      }
      assert.deepEqual(seen, ["vm"], "only the listing reached its part: nothing added, removed or reached");
    });
  }
});

describe("a connection speaking the protocol", () => {
  it("says its hello, answers calls side by side, streams until cancelled, and asks the other side", async () => {
    const gate = new Dispatch();
    let cancelled = false;
    gate.answer("home", {
      "home.read": async () => {
        await new Promise((ok) => setTimeout(ok, 20));
        return { slow: true };
      },
      "home.watch": (c) =>
        new Streamed(
          (async function* () {
            for (let n = 0; !c.signal.aborted; n++) {
              yield { n };
              await new Promise((ok) => setTimeout(ok, 5));
            }
          })(),
          () => {
            cancelled = true;
          },
        ),
    });
    gate.answer("agents", {
      "agents.harnesses": () => [{ name: "claude", label: "Claude Code" }],
    });
    const t = new Fake();
    const c = pageConnection(gate, t);
    c.receive({ hello: { protocol: "1.2", library: "test" } });
    const hello = (await t.next((m) => "hello" in m)).hello as Record<string, unknown>;
    assert.equal(hello.protocol, PROTOCOL);
    assert.deepEqual(hello.calls, SERVED);
    assert.match(String(hello.conn), /^[0-9a-f]{16}$/);
    c.receive({ id: 1, call: "home.read", args: {} });
    c.receive({ id: 3, call: "agents.harnesses" });
    assert.deepEqual(await t.next((m) => m.reply === 3), {
      reply: 3,
      value: [{ name: "claude", label: "Claude Code" }],
    });
    assert.deepEqual(await t.next((m) => m.reply === 1), {
      reply: 1,
      value: { slow: true },
    }); // (answered after 3)
    c.receive({ id: 5, call: "home.watch", args: {} });
    assert.deepEqual(await t.next((m) => m.reply === 5), {
      reply: 5,
      stream: true,
    });
    await t.next((m) => m.stream === 5 && (m.item as { n: number }).n === 2);
    c.receive({ cancel: 5 });
    await new Promise((ok) => setTimeout(ok, 30));
    assert.ok(cancelled);
    c.receive({ id: 7, call: "ui.theme", args: {} });
    assert.deepEqual(await t.next((m) => m.reply === 7), {
      reply: 7,
      error: "not_found",
      message: "ui.theme: the page's (postMessage)",
    });
    c.receive({ id: 9, call: "nope.nothing", args: {} });
    assert.deepEqual(await t.next((m) => m.reply === 9), {
      reply: 9,
      error: "not_found",
      message: "nope.nothing: no call a panel makes",
    });
    c.receive({
      id: 11,
      call: "tree.rename",
      args: { node: "group:g", name: "Lab" },
    });
    const later = await t.next((m) => m.reply === 11);
    assert.equal(later.error, "not_found");
    assert.match(String(later.message), /tree.rename: relationships answers none here/);
    const asked = c.ask("intent", { kind: "open" });
    const sent = await t.next((m) => m.call === "intent");
    assert.equal(sent.id, 2); // (the platform's own ids: even)
    c.receive({ reply: 2, value: true });
    assert.deepEqual(await asked, { reply: 2, value: true });
    c.closed();
  });

  it("refuses another major version, and closes", async () => {
    const t = new Fake();
    const c = pageConnection(new Dispatch(), t);
    c.receive({ hello: { protocol: "2.0" } });
    const hello = (await t.next((m) => "hello" in m)).hello as Record<string, unknown>;
    assert.equal(hello.refused, `the platform speaks protocol ${PROTOCOL}, the page 2.0: reload the page`);
    await new Promise((ok) => setImmediate(ok)); // (closed once its refusal is sent)
    assert.equal(t.closedWith, 1002);
    const none = new Fake();
    pageConnection(new Dispatch(), none).receive({});
    assert.match(
      String(((await none.next((m) => "hello" in m)).hello as Record<string, unknown>).refused),
      /the page none/,
    );
  });

  it("a panel's: its app's calls in its hello, the platform's origin; its ui.on_message a stream of its own", async () => {
    const t = new Fake();
    const who = app("chat", { chat: true }, true);
    const gate = new Dispatch();
    gate.answer("overview", { "home.read": () => ({}) }); // (answered: refused by the check, not for want of a part)
    const c = panelConnection(gate, t, {
      app: "chat",
      who,
      instance: null,
      origin: "http://127.0.0.1:4200",
      system: ["chat"],
    });
    c.receive({ hello: { protocol: "1.5" } });
    const hello = (await t.next((m) => "hello" in m)).hello as Record<string, unknown>;
    assert.equal(hello.origin, "http://127.0.0.1:4200");
    assert.deepEqual(hello.calls, panelCalls(["chat"]));
    c.receive({ id: 1, call: "ui.on_message", args: {} });
    assert.deepEqual(await t.next((m) => m.reply === 1), {
      reply: 1,
      stream: true,
    });
    c.receive({ id: 3, call: "requests.stream", args: { path: "x" } });
    assert.match(String((await t.next((m) => m.reply === 3)).message), /requests.stream: nothing answers it here/);
    c.receive({ id: 5, call: "home.read", args: {} }); // (not its capability: refused by the check)
    const refused = await t.next((m) => m.reply === 5);
    assert.equal(refused.error, "refused");
  });
});
