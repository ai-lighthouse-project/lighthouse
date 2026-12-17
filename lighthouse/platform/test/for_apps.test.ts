// (1.14, DESIGN.md step 37.2) The lighthouse app's tools for agents: given by their names as written, each call to its
// one instance with the call's id; and what the platform does for an app answering them (agents/for_apps.ts: the system
// capability `coordinate`) -- only for the agent whose call it answers, while it does: never one it names.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { AgentTools } from "../src/agents/tools.ts";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { ForApps } from "../src/agents/for_apps.ts";
import { Grants } from "../src/agents/grants.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import type { ToolResult } from "../src/interfaces/apps.ts";
import type { Answer, CallContext } from "../src/interfaces/dispatch.ts";
import { app, LIGHTHOUSE_APP, inst, parts, ROWS, text } from "./agent_tools_parts.ts";

describe("the lighthouse app's tools, and what the platform does for it (1.14)", () => {
  it("(1.14) gives the lighthouse app's tools by their names, each call to its one instance, with the call's id", async () => {
    const { p, calls, opened } = parts({ apps: [app("book"), app("notes", { access: "group" }), LIGHTHOUSE_APP] });
    const g = new AgentTools(p);
    const names = (await g.tools("g", ["c1"])).map((t) => t.name);
    assert.ok(names.includes("apps_list") && names.includes("agents_save") && !names.includes("lighthouse_apps_list"));
    assert.equal(text(await g.call(ROWS, "c1", "apps_list", {})), "lighthouse_apps_list on n9");
    assert.deepEqual(opened, ["lighthouse null c1"], "its one instance: the home's own, in no group");
    assert.equal(calls.at(-1)?.[2], "apps_list");
    const tool = (await g.tools("g", ["c1"])).find((t) => t.name === "platform_ls");
    // (its one instance: no `instance` to choose -- apps_call's is its own)
    assert.deepEqual(Object.keys((tool?.inputSchema as { properties: object }).properties), ["path"]);
  });

  it("(1.14) acts for an app only for the agent whose call it answers, while it does: never one it names", async () => {
    const ctx = (name: string) =>
      ({ who: { name }, instance: null, seat: "", panel: null, signal: new AbortController().signal }) as CallContext;
    let held = "";
    const got: Record<string, unknown> = {};
    const refused: string[] = [];
    const tryIt = async (what: string, f: () => unknown) => {
      try {
        await f();
        refused.push(`${what}: allowed`);
      } catch (e) {
        refused.push(`${what}: ${(e as Error).message.split(" -- ")[0]}`);
      }
    };
    const box: { fa: Record<string, Answer> | null } = { fa: null };
    const { p, calls } = parts({
      apps: [app("book"), app("notes", { access: "group", panel: { entry: "index.html" } }), LIGHTHOUSE_APP],
      usable: {
        c1: [
          [inst("b1", "book", { name: "Trip" }), "your task (task:1)"],
          [inst("n1", "notes", { name: "To do" }), "your group"],
        ],
      },
      during: async (caller, a) => {
        if (a !== "lighthouse") return;
        const fa = box.fa as Record<string, Answer>;
        held = String(caller.call);
        got.told = await fa["agents.told"](ctx("lighthouse"), { call: held });
        got.usable = await fa["access.usable"](ctx("lighthouse"), { call: held });
        got.ls = await fa["tree.ls"](ctx("lighthouse"), { call: held, path: "" });
        got.op = await fa["actors.list_op"](ctx("lighthouse"), { call: held, op: "save", args: { ref: "c2" } });
        got.open = await fa["apps.open_as"](ctx("lighthouse"), { call: held, app: "notes", group: "other" });
        await assert.rejects(
          async () => fa["apps.open_as"](ctx("lighthouse"), { call: held, app: "book" }),
          /no app panel to open/,
        );
        got.as = await fa["tools.call_as"](ctx("lighthouse"), { call: held, tool: "book_add", args: { text: "a" } });
        await tryIt("another app", () => fa["agents.told"](ctx("book"), { call: held }));
        await tryIt("no id", () => fa["agents.told"](ctx("lighthouse"), {}));
        await tryIt("a made-up id", () => fa["access.usable"](ctx("lighthouse"), { call: "c2" }));
        await tryIt("its own tool", () => fa["tools.call_as"](ctx("lighthouse"), { call: held, tool: "apps_list" }));
        await tryIt("a program", () => fa["tools.call_as"](ctx("lighthouse"), { call: held, tool: "lighthouse_exec" }));
        await tryIt("not a list op", () => fa["actors.list_op"](ctx("lighthouse"), { call: held, op: "send" }));
      },
    });
    const g = new AgentTools(p);
    box.fa = new ForApps({
      tools: g,
      openApp: async (name, group, folder, by) => {
        assert.deepEqual([name, group, folder, by], ["notes", "g", "/w", "c1"]);
        return inst("new-notes", name, { folder });
      },
      treeText: (actor, at) => p.treeText(actor, at),
      listOp: async (actor, op, body) => ({ actor, op, body }),
      grants: new Grants(new Store(path.join(fs.mkdtempSync(path.join(os.tmpdir(), "fa-")), "lighthouse.db"), open)),
      touched: () => false,
    }).answers();
    await g.call(ROWS, "c1", "platform_ls", {});
    const told = got.told as { apps: { name: string; tools: { as: string }[] }[]; offered: string[] };
    assert.deepEqual(
      told.apps.map((m) => [m.name, m.tools.map((t) => t.as)]),
      [
        ["book", ["book_add"]],
        ["lighthouse", LIGHTHOUSE_APP.tools.map((t) => t.name)],
        ["notes", ["notes_add"]],
      ],
    );
    assert.deepEqual(told.offered, ["book", "lighthouse", "notes"]);
    assert.deepEqual(got.usable, {
      coordinator: false,
      group_apps: ["Notes"],
      instances: [
        {
          id: "b1",
          app: "book",
          name: "Trip",
          folder: "/w",
          shown: "Book (id b1)",
          why: "your task (task:1)",
          others: ["c2"],
          link: null, // (an app with no panel: no pane to point the user to)
        },
        {
          id: "n1",
          app: "notes",
          name: "To do",
          folder: "/w",
          shown: "Notes (id n1)",
          why: "your group",
          others: [],
          link: "ag://notes?instance=n1", // (its pane, for the agent to point the user to)
        },
      ],
    });
    assert.deepEqual(got.open, {
      id: "new-notes",
      app: "notes",
      folder: "/w",
      link: "ag://notes?instance=new-notes",
    });
    assert.equal(got.ls, "c1 at here");
    assert.deepEqual(got.op, { actor: "c1", op: "save", body: { ref: "c2" } });
    assert.equal(text(got.as as ToolResult), "book_add on b1");
    assert.equal((calls.find((c) => c[0] === "book")?.[4] as { channel?: string })?.channel, "c1"); // (as c1's own)
    assert.deepEqual(refused, [
      "another app: " + held + ": no call of a tool of book's is being answered with that id",
      "no id: (no call): no call of a tool of lighthouse's is being answered with that id",
      "a made-up id: c2: no call of a tool of lighthouse's is being answered with that id",
      "its own tool: apps_list: Lighthouse's own tool",
      "a program: lighthouse_exec: a program is its agent's to run, not an app's",
      "not a list op: send: not one of the list's operations (folders, folder, move, save, unsave, alone)",
    ]);
    // the call answered: its id no longer acts for anyone
    await assert.rejects(async () => box.fa?.["agents.told"](ctx("lighthouse"), { call: held }), /no call of a tool/);
  });

  it("(37.3b) leaves an agent call to the app that names it as written: listed and answered as the app's", async () => {
    const { p, calls, asked } = parts({ apps: [LIGHTHOUSE_APP] }); // (its manifest names agents_* as written)
    const g = new AgentTools(p);
    const listed = (await g.tools("g", ["c1"])).filter((t) => t.name === "agents_send");
    assert.equal(listed.length, 1); // (once: the app's, not the platform's too)
    const names = (await g.tools("g", ["c1"])).map((t) => t.name);
    const always = [
      ...["list", "coordinators", "show", "who", "send", "new", "apps"],
      ...["when", "watches", "unwatch"],
    ]
      .concat(["wait", "close"])
      .map((op) => `agents_${op}`); // (where agents always found them, in the same order -- 37.3c: the watches the app's)
    const at = names.indexOf("agents_list");
    assert.deepEqual(names.slice(at, at + always.length), always);
    const alone = (await new AgentTools(parts({ apps: [] }).p).tools("g", ["c1"])).map((t) => t.name);
    assert.ok(!alone.includes("agents_when") && !alone.includes("actors_when")); // (no app on: no watches -- 11.0, the agent layer keeps none)
    await g.call(ROWS, "c1", "agents_send", { ref: "c2", text: "hi" });
    assert.equal(calls.at(-1)?.[2], "agents_send"); // (to the app)
    await g.call(ROWS, "c1", "actors_send", { ref: "c2", text: "hi" }); // (its name before the rename: the same)
    assert.equal(calls.at(-1)?.[2], "agents_send");
    assert.deepEqual(calls.at(-1)?.[3], calls.at(-2)?.[3]); // (asked the same)
    assert.ok(!asked.some(([op]) => op === "actors_send")); // (not the agent service)
  });
});
