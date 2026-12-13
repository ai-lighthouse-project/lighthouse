// The marks (relationships/marks/) and the avatars (agents/avatars.ts), their own rules, on relationships_home.ts's
// platform: an actor's avatar given once, in a hue no other open actor of its group has, and kept; the one the next
// actor of each group is given, said beforehand; a coordinator agent's, a lead's; a look's newest `last` kept.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { Avatars } from "../src/agents/avatars.ts";
import { platform, type Row } from "./relationships_home.ts";

describe("the marks (relationships/marks/) and the avatars (agents/avatars.ts)", () => {
  it("reads a stored actor's current art without listing the workspace or assigning a picture", () => {
    const { home, store } = platform();
    const dir = path.join(home, "pics");
    const file = path.join(dir, "animal", "cat.svg");
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, '<svg data-hue="red" data-motion="bounce"></svg>');
    fs.writeFileSync(path.join(dir, "hello.toml"), 'cat = ["meow"]\n');
    const first = new Avatars(store, dir);
    const actor: Row = { channel: "a" };
    first.assign({ gatherers: [{ name: "g", agents: [actor] }] });

    const cold = new Avatars(store, dir);
    cold.pictures = () => assert.fail("a stored assignment must not list the picture pool");
    assert.deepEqual(cold.forActor("g", "a"), {
      avatar: actor.avatar,
      avatar_hue: actor.avatar_hue,
      avatar_motion: actor.avatar_motion,
      avatar_hello: actor.avatar_hello,
    });
    assert.equal(cold.forActor("other", "a"), null);
    assert.equal(cold.forActor("g", "missing"), null);
    fs.unlinkSync(file);
    assert.equal(cold.forActor("g", "a"), null);
    fs.writeFileSync(file, '<svg data-hue="blue" data-motion="wave"></svg>');
    fs.utimesSync(file, 1, 1);
    assert.deepEqual(cold.forActor("g", "a"), {
      avatar: "animal/cat",
      avatar_hue: "blue",
      avatar_motion: "wave",
      avatar_hello: "meow",
    });
  });

  it("gives each actor a picture once, a hue no other open actor of its group has, and keeps it", () => {
    const { home, store } = platform();
    const dir = path.join(home, "pics");
    for (const [kind, name, hue] of [
      ["animal", "cat-red", "red"],
      ["animal", "dog-blue", "blue"],
    ]) {
      fs.mkdirSync(path.join(dir, kind), { recursive: true });
      fs.writeFileSync(path.join(dir, kind, `${name}.svg`), `<svg data-hue="${hue}"></svg>`);
    }
    fs.writeFileSync(path.join(dir, "hello.toml"), 'cat = ["meow", "purr", "hiss", "mrrp"]\n');
    const pictures = new Avatars(store, dir);
    const home1 = {
      gatherers: [
        {
          name: "g",
          agents: [
            { channel: "a", last: 1 },
            { channel: "b", last: 2 },
          ],
        },
      ],
    };
    pictures.avatars(home1);
    const [a, b] = home1.gatherers[0].agents as Row[];
    assert.notEqual(a.avatar_hue, b.avatar_hue);
    const again = { gatherers: [{ name: "g", agents: [{ channel: "a" }, { channel: "b" }] }] };
    pictures.avatars(again);
    assert.deepEqual(
      again.gatherers[0].agents.map((x: Row) => x.avatar),
      [a.avatar, b.avatar],
    );
    const cat = [a, b].find((x) => x.avatar === "animal/cat-red") as Row;
    assert.ok(["meow", "purr", "hiss", "mrrp"].includes(cat.avatar_hello as string));
  });

  it("says, for each group, the picture the next actor started in it is given -- and that actor is given it", () => {
    const { home, store } = platform();
    const dir = path.join(home, "pics");
    for (const [kind, name, hue] of [
      ["animal", "cat-red", "red"],
      ["animal", "dog-blue", "blue"],
      ["food", "pepper-green", "green"],
    ]) {
      fs.mkdirSync(path.join(dir, kind), { recursive: true });
      fs.writeFileSync(path.join(dir, kind, `${name}.svg`), `<svg data-hue="${hue}"></svg>`);
    }
    const pictures = new Avatars(store, dir);
    type G = { name: string; agents: Row[]; next_avatar?: string | null };
    const read = (gs: G[]) => pictures.avatars({ gatherers: gs }).gatherers;
    const [g1, h1] = read([
      { name: "g", agents: [{ channel: "a", last: 1 }] },
      { name: "h", agents: [] },
    ]);
    const a = g1.agents[0].avatar as string;
    assert.ok(g1.next_avatar && g1.next_avatar !== a, "a hue its open actor doesn't have");
    assert.ok(h1.next_avatar && h1.next_avatar !== a, "one no actor in the home has");
    const next = g1.next_avatar;
    const [g2] = read([{ name: "g", agents: [{ channel: "a" }, { channel: "b", last: 2 }] }]);
    assert.equal(g2.agents[1].avatar, next, "the next actor given the one said");
    assert.ok(![a, next].includes(g2.next_avatar as string), "and the one after said in its place");
    const none = new Avatars(store, path.join(home, "no-pictures"));
    const bare = none.avatars({ gatherers: [{ name: "g", agents: [] as Row[] } as G] });
    assert.equal(bare.gatherers[0].next_avatar, null, "no pictures: none");
  });

  it("says the picture an actor started on its own is given -- its group of one new -- and that actor is given it", () => {
    const { home, store } = platform();
    const dir = path.join(home, "pics");
    for (const [kind, name, hue] of [
      ["animal", "cat-red", "red"],
      ["animal", "fox-red", "red"],
      ["animal", "dog-blue", "blue"],
    ]) {
      fs.mkdirSync(path.join(dir, kind), { recursive: true });
      fs.writeFileSync(path.join(dir, kind, `${name}.svg`), `<svg data-hue="${hue}"></svg>`);
    }
    const pictures = new Avatars(store, dir);
    type H = { gatherers: { name: string; agents: Row[] }[]; next_avatar_alone?: string | null };
    const first: H = pictures.avatars({ gatherers: [{ name: "g", agents: [{ channel: "a", last: 1 }] }] });
    const alone = first.next_avatar_alone as string;
    assert.ok(alone && alone !== first.gatherers[0].agents[0].avatar, "one no actor in the home has");
    const later: H = pictures.avatars({
      gatherers: [
        { name: "g", agents: [{ channel: "a", last: 1 }] },
        { name: "self:b", agents: [{ channel: "b", last: 2 }] },
      ],
    });
    assert.equal(later.gatherers[1].agents[0].avatar, alone, "the actor on its own given the one said");
    const none = new Avatars(store, path.join(home, "no-pictures"));
    assert.equal(none.avatars({ gatherers: [] } as H).next_avatar_alone, null, "no pictures: none");
  });

  it("gives a coordinator agent a picture of the pool and keeps it; an actor made a lead keeps the one it had", () => {
    const { home, store } = platform();
    const dir = path.join(home, "pics");
    for (const [kind, name, hue] of [
      ["animal", "cat-red", "red"],
      ["animal", "dog-blue", "blue"],
    ]) {
      fs.mkdirSync(path.join(dir, kind), { recursive: true });
      fs.writeFileSync(path.join(dir, kind, `${name}.svg`), `<svg data-hue="${hue}"></svg>`);
    }
    const pictures = new Avatars(store, dir);
    const first = {
      gatherers: [
        {
          name: "g",
          agents: [
            { channel: "crew", role: "coordinator", last: 1 },
            { channel: "p", last: 2 },
          ],
        },
      ],
    };
    pictures.avatars(first);
    const [crew, p] = first.gatherers[0].agents as Row[];
    assert.ok(["animal/cat-red", "animal/dog-blue"].includes(crew.avatar as string));
    assert.notEqual(crew.avatar, p.avatar);
    const later = {
      gatherers: [
        {
          name: "g",
          agents: [
            { channel: "crew", role: "coordinator" },
            { channel: "p", role: "coordinator", lead: true },
          ],
        },
      ],
    };
    pictures.avatars(later);
    assert.deepEqual(
      later.gatherers[0].agents.map((x: Row) => x.avatar),
      [crew.avatar, p.avatar],
    );
  });

  it("keeps a look's newest `last`, refuses a malformed one", () => {
    const { reader } = platform();
    assert.equal(reader.seen(), null);
    reader.seenMarks.look([["g", "c", 5]]);
    reader.seenMarks.look([["g", "c", 3]]);
    assert.deepEqual(reader.seen(), { g: { c: 5 } });
    assert.throws(() => reader.seenMarks.look([["g", "c", true]]), /each actor looked at/);
    assert.throws(() => reader.seenMarks.look("x"), /which actors/);
  });
});
