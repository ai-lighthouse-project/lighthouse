// What an app's Dock icon says (dock-status.ts): its agents' work first, a notification apart from it, and every agent
// the app started counted, its window open or not.
import { describe, expect, it } from "vitest";
import { appNoticesOf } from "../core/api/testing";
import { dockStatus, iconStatus, instanceWork, ownAgents, strayWork } from "./dock-status";
import { appStatusOf } from "./status";
import { actor, app, ctxOf, gatherer } from "./testing";
import type { Actor } from "./types";

const role = (key: string, name = "notepad") => JSON.stringify({ app: name, key });
const RUNNING = ["running", "Running"];

describe("an app's Dock icon", () => {
  const notepad = app("g", "i1");
  const told = { apps: { i1: appNoticesOf({ last: 50 }) } };
  const ctxWith = (agents: Actor[], tasked: Record<string, number> = {}, more = {}) => {
    const g = gatherer("g", agents, more);
    return {
      g,
      ctx: ctxOf(
        { gatherers: [g], tasks: { tasks: [{ id: 1, name: null }], tasked } },
        { apps: { g: [notepad] }, seenAt: { "g\u0000app:i1": 0 } },
      ),
    };
  };

  it("says its own agent at work, though a notification of it is unread", () => {
    const { g, ctx } = ctxWith([actor("g", "a", { status: "running" })], { a: 1, "app:i1": 1 }, told);
    const notified = !!appStatusOf(ctx, "g", "i1");
    expect(notified).toBe(true);
    const status = iconStatus(instanceWork(ctx, g, notepad, ownAgents(ctx)), notified);
    expect(status).toEqual(RUNNING);
    expect(dockStatus([{ status, notified }], null)).toEqual(RUNNING);
  });

  it("says the notification where none of its agents works, and nothing for one idle or finished", () => {
    const { g, ctx } = ctxWith([actor("g", "a", { status: "idle" })], { a: 1, "app:i1": 1 }, told);
    expect(iconStatus(instanceWork(ctx, g, notepad, ownAgents(ctx)), true)).toEqual(["notified", "Notification"]);
    const quiet = ctxWith([actor("g", "a", { status: "idle", last: 500 })], { a: 1, "app:i1": 1 });
    expect(instanceWork(quiet.ctx, quiet.g, notepad, ownAgents(quiet.ctx))).toBe(null);
  });

  it("says waiting for you and an error over work", () => {
    const { g, ctx } = ctxWith([actor("g", "a", { status: "running" }), actor("g", "b", { status: "asking" })], {
      a: 1,
      b: 1,
      "app:i1": 1,
    });
    expect(instanceWork(ctx, g, notepad, ownAgents(ctx))).toEqual(["asking", "Waiting for you"]);
  });

  it("counts an agent the app started for the instance though it is in no task with it", () => {
    const { g, ctx } = ctxWith([actor("g", "job", { status: "running", role: role("i1") })]);
    expect(instanceWork(ctx, g, notepad, ownAgents(ctx))).toEqual(RUNNING);
  });

  it("counts the app's agents of no instance open -- one since closed, a job's -- on the icon, not a closed one", () => {
    const { ctx } = ctxWith([
      actor("g", "old", { status: "running", role: role("gone") }),
      actor("g", "shut", { status: "closed", role: role("gone2") }),
      actor("g", "other", { status: "running", role: role("x", "mail") }),
    ]);
    const own = ownAgents(ctx);
    expect(strayWork(ctx, own, "notepad", new Set(["i1"]))).toEqual(RUNNING);
    expect(own.get("notepad")?.map(({ a }) => a.channel)).toEqual(["old"]);
    expect(strayWork(ctx, own, "notepad", new Set(["gone"]))).toBe(null);
    expect(dockStatus([], strayWork(ctx, own, "notepad", new Set()))).toEqual(RUNNING);
  });

  it("never lets one instance's notification hide another's work", () => {
    expect(
      dockStatus(
        [
          { status: ["notified", "Notification"], notified: true },
          { status: ["background", "Background"], notified: false },
        ],
        null,
      ),
    ).toEqual(["background", "Background"]);
    expect(dockStatus([{ status: ["notified", "Notification"], notified: true }], null)).toEqual([
      "notified",
      "Notification",
    ]);
    expect(dockStatus([{ status: null, notified: false }], null)).toBe(null);
  });
});
