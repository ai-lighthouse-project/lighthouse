// (DESIGN.md 44.8) The App agents folder (relationships/tree/app_agents.ts): where the task of an agent an app makes is
// filed as the app makes it, and, once for a group, its app agents filed nowhere.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileIn, mk } from "./list_view.ts";
import { platform } from "./relationships_home.ts";

describe("the App agents folder (DESIGN.md 44.8)", () => {
  const node = (p: ReturnType<typeof platform>, id: string) => p.places.filing.read().nodes.get(id);
  const placeOf = (p: ReturnType<typeof platform>, id: string) => node(p, id)?.parent ?? null;
  const taskOfItem = (p: ReturnType<typeof platform>, item: string) =>
    `task:${p.places.tasksKept.of("g").tasked[item]}`;

  it("files the task of an agent an app makes in it: made at the list's top, first of its folders, kept, opened again", async () => {
    const p = platform();
    const { places } = p;
    const shelf = mk(p, "Shelf");
    const a = await places.instances.open("pad", "g");
    assert.equal(places.tasksKept.appAgents.folder(), null, "none before an app makes an agent");
    assert.equal(await places.links.link("g", a.id, "c1", false, true), true);
    const folder = places.tasksKept.appAgents.folder() as string;
    assert.match(folder, /^folder:\d+$/);
    const row = node(p, folder)!;
    assert.deepEqual([row.name, row.parent, row.closed], ["App agents", null, null]);
    assert.ok((row.pos ?? 0) < (node(p, `folder:${shelf}`)?.pos ?? Infinity), "first among the top's folders");
    assert.equal(placeOf(p, taskOfItem(p, "c1")), folder, "the app and its agent, filed there");
    await places.links.link("g", a.id, "c2", false, true); // (a second of its [[agents]]: joins its task, there)
    assert.equal(placeOf(p, taskOfItem(p, "c2")), folder);
    // closed by the reader, then another app's agent: the same folder, open again
    places.filing.folders.mark(folder, true);
    const b = await places.instances.open("pad", "g", fs.mkdtempSync(path.join(p.home, "b-")));
    await places.links.link("g", b.id, "c3", false, true);
    assert.deepEqual([places.tasksKept.appAgents.folder(), node(p, folder)?.closed], [folder, null]);
    assert.equal(placeOf(p, taskOfItem(p, "c3")), folder);
  });

  it("leaves where it started an agent the user opens an app with, and one the reader moved out", async () => {
    const p = platform();
    const { places } = p;
    const work = mk(p, "Work");
    fileIn(p, ["c1"], work); // (started in Work, with a Pad: its [agent])
    const a = await places.instances.open("pad", "g");
    await places.links.link("g", a.id, "c1"); // (own_agents.ts's startWithAgent: no `file`)
    assert.equal(placeOf(p, taskOfItem(p, "c1")), `folder:${work}`);
    assert.equal(places.tasksKept.appAgents.folder(), null, "no folder made for it");
    const b = await places.instances.open("pad", "g", fs.mkdtempSync(path.join(p.home, "b-")));
    await places.links.link("g", b.id, "c2", false, true);
    const task = taskOfItem(p, "c2");
    await places.treeCalls.move({ to: `folder:${work}`, nodes: [task] }); // the reader files it elsewhere
    await places.links.link("g", b.id, "c3", false, true); // (another of its agents: with its task, where it is)
    assert.equal(placeOf(p, taskOfItem(p, "c3")), `folder:${work}`);
  });

  it("makes a new one once the reader deleted it; takes the reader's own named so at the top", async () => {
    const p = platform();
    const { places } = p;
    const a = await places.instances.open("pad", "g");
    await places.links.link("g", a.id, "c1", false, true);
    const first = places.tasksKept.appAgents.folder() as string;
    places.filing.folders.delete(first);
    assert.equal(places.tasksKept.appAgents.folder(), null);
    const b = await places.instances.open("pad", "g", fs.mkdtempSync(path.join(p.home, "b-")));
    await places.links.link("g", b.id, "c2", false, true);
    assert.notEqual(places.tasksKept.appAgents.folder(), first);
    assert.equal(placeOf(p, taskOfItem(p, "c2")), places.tasksKept.appAgents.folder());

    const q = platform();
    const mine = mk(q, "app agents"); // (the reader's)
    const c = await q.places.instances.open("pad", "g");
    await q.places.links.link("g", c.id, "c1", false, true);
    assert.equal(q.places.tasksKept.appAgents.folder(), `folder:${mine}`);
  });

  it("puts once each group's app agents filed nowhere in it, leaving those the reader filed", async () => {
    const p = platform();
    const { places, store } = p;
    const work = mk(p, "Work");
    const a = await places.instances.open("pad", "g");
    const b = await places.instances.open("pad", "g", fs.mkdtempSync(path.join(p.home, "b-")));
    await places.links.link("g", a.id, "top1"); // (made before the update: at the list's top)
    fileIn(p, ["mine"], work);
    await places.links.link("g", b.id, "mine"); // (filed by the reader in Work)
    assert.equal(places.links.appAgentsOnce("g"), 0, "the group read once already: done, nothing more");
    store.transaction("relationships", ["app_agents_filed"], (db) => db.exec("DELETE FROM app_agents_filed"));
    assert.equal(places.links.appAgentsOnce("g"), 1);
    const folder = places.tasksKept.appAgents.folder() as string;
    assert.equal(placeOf(p, taskOfItem(p, "top1")), folder);
    assert.equal(placeOf(p, taskOfItem(p, "mine")), `folder:${work}`, "filed by the reader: left there");
    places.filing.folders.delete(folder); // (moved up: at the top again)
    assert.equal(places.links.appAgentsOnce("g"), 0, "once only");
    assert.equal(placeOf(p, taskOfItem(p, "top1")), null);
  });
});
