// The test harness's control routes (application_layer/server/api/test_control.py, its rules; application_layer/
// testing/README.md, "The control routes"): what a test needs of the platform that no route of the page's, an app's or
// an agent's gives it -- on a platform started with --test-control alone (the harness's, never a platform of anyone's;
// elsewhere each is "not found"), asked of this host as named, as every route is. They are the harness's contract
// with any server it tests: this one answers them as the Python one does.
//
//   POST /_test/call    {app, gatherer, instance, tool, args?, caller?, panel?, folder?, harness?, wait?}
//                       a tool of the app called as the tool gateway calls one for agent `caller` of the group -- one
//                       that may use the instance, as every call is checked -- or, `caller` null, by the user from its
//                       panel (`panel`: that panel's id) -> MCP's result, {content, isError}. `wait`: seconds a tool its
//                       panel answers waits for one of its panels to be open
//   POST /_test/flush   {} -> {}: the apps' records handed to be written so far, written
//   POST /_test/backend {app} -> {pid}: the app's backend started, if it was not; its process's id
//   POST /_test/attach  {gatherer, instance, channel} -> {attached}: agent `channel` put with the instance as an app puts
//                       its own agent (relationships/' task_links.ts `link`: a task of the two, attached) -- what the
//                       page's Attach did before DESIGN.md step 44 refused it, kept for a test's caller known by its
//                       channel alone (apps/' `mayUse`: such a caller uses its own app's instance only); an instance
//                       of an app every agent of the group uses, or a coordinator agent: not attached (false)
//   POST /_test/detach  {gatherer, instance, channel} -> {}: the agent taken back out of the instance's task, detached
//                       (task_links.ts's `unlink`): what /_test/attach did, undone
//   POST /_test/untask  {gatherer, items} -> {}: those items taken out of the tasks they are in (task_links.ts's
//                       `untask`): a browser test's home put back between its tests (lighthouse/testing/e2e/test.ts)
//   POST /_test/adopt   {rows: [{session_id, gatherer, cwd, role}]} -> {}: actors an older version of an app started --
//                       the role naming the app and its instance -- attached to their instances, as the platform does
//                       as it starts with live updates (own_agents.ts's `adoptAll`)
//   POST /_test/schedules        {groups, now} -> {}: the apps' [[schedules]] looked at by the test from now on, afresh
//                       (nothing run yet): `groups` the groups whose instances are read first, `now` the clock's time
//   POST /_test/schedules/tick   {at, now?} -> {ran: ["<app>/<schedule>", ...]}: one look at time `at`, each run due
//                       then done before it answers (`now`: the clock's time from then on)
//   GET  /_test/schedules        -> {state: {"<app>/<schedule>": {ran, pending, retry_at, last: {at, due, ok, ...}}}}
//   GET  /_test/process[?reset=1]  -> {memory: process.memoryUsage()'s bytes, loop: {min, mean, p50, p90, p99, max,
//                       count}}: the event loop's delay in ms (past its 10 ms timer's own) since it was last reset --
//                       the TypeScript platform's own, step 15.10's measure of it under a home's load (the Python
//                       server answers "not found")
import fs from "node:fs";
import { monitorEventLoopDelay } from "node:perf_hooks";
import type { Res, Routes } from "../interfaces/http.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { answer, failure, jsonBody } from "../shared/http_answers.ts";
import type { Home } from "../shared/home_folder.ts";
import type { Apps } from "./apps.ts";
import { adoptAll, roleOf } from "./own_agents.ts";
import { scheduleHostOf, Schedules } from "./schedules.ts";

const failed = (err: AppError): Res => failure(err.status >= 400 && err.status < 600 ? err.status : 400, err.message);

function text(body: Record<string, unknown>, key: string): string {
  const v = body[key];
  if (typeof v !== "string" || !v) throw new AppError(`${key}: required`);
  return v;
}

function optional(body: Record<string, unknown>, key: string): string | null {
  const v = body[key];
  if (v !== null && v !== undefined && typeof v !== "string") throw new AppError(`${key}: a string, or null`);
  return (v as string) || null;
}

/** Python's isinstance(v, (int, float)): a number (a bool too). */
const isNumber = (v: unknown): v is number | boolean => typeof v === "number" || typeof v === "boolean";

/** The control routes added (module doc): the test's schedules apps/' own, kept with `host`. */
export function addControlRoutes(routes: Routes, host: Apps, home: Home): void {
  // (a test's alone: on a test home -- GX_TESTING, lighthouse.testing's -- never on a home of anyone's, flag or not)
  if (process.env.GX_TESTING !== "1") {
    process.stderr.write("platform: --test-control refused: the control routes are a test's (GX_TESTING=1)\n");
    return;
  }
  let schedules: Schedules | null = null;
  const clock = { now: 0 }; // the schedules' clock: the time a test last gave
  const own = (fn: (body: Record<string, unknown>) => Promise<Res> | Res) => async (req: { body: Buffer }) => {
    try {
      return await fn(jsonBody(req.body));
    } catch (err) {
      if (err instanceof AppError) return failed(err);
      throw err;
    }
  };
  routes.add(
    "POST",
    "/_test/call",
    own(async (body) => {
      const [name, gatherer, instance, tool] = ["app", "gatherer", "instance", "tool"].map((k) => text(body, k));
      const args =
        body.args && typeof body.args === "object" && !Array.isArray(body.args)
          ? (body.args as Record<string, unknown>)
          : {};
      const caller = {
        channel: optional(body, "caller"),
        gatherer,
        harness: optional(body, "harness"),
        folder: optional(body, "folder"),
        panel: optional(body, "panel"),
      };
      const inst = await host.places.find(gatherer, instance, name);
      const wait = body.wait;
      const got = await host.call(
        name,
        inst,
        tool,
        args,
        caller,
        caller.channel === null,
        false,
        wait === null || wait === undefined ? undefined : Number(wait),
      );
      return answer(got);
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/flush",
    own(async () => {
      await host.flush();
      return answer({});
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/backend",
    own(async (body) => {
      const got = await host.backend(text(body, "app"));
      return answer({ pid: got.process.pid });
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/attach",
    own(async (body) => {
      const [gatherer, instance, channel] = [text(body, "gatherer"), text(body, "instance"), text(body, "channel")];
      if (/^(task|folder|group|app):/.test(channel)) return failure(400, `channel: an agent's, not ${channel}`);
      await host.places.find(gatherer, instance); // (404: none open there)
      await host.places.link(gatherer, instance, channel, true);
      return answer({ attached: host.places.agentsOf(instance).includes(channel) });
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/detach",
    own(async (body) => {
      const [gatherer, instance, channel] = [text(body, "gatherer"), text(body, "instance"), text(body, "channel")];
      await host.places.find(gatherer, instance);
      await host.places.unlink(gatherer, instance, channel);
      return answer({});
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/untask",
    own(async (body) => {
      const items = body.items;
      if (!Array.isArray(items) || !items.every((x) => typeof x === "string" && x))
        return failure(400, "items: a list of items (channels, app:<id>)");
      await host.places.untask(text(body, "gatherer"), items as string[]);
      return answer({});
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/adopt",
    own(async (body) => {
      const rows = body.rows;
      if (!Array.isArray(rows) || !rows.every((r) => r && typeof r === "object" && !Array.isArray(r)))
        return failure(400, "rows: a list of sessions, {session_id, gatherer, cwd, role}");
      const taken = new Map<string, [string, string]>();
      for (const r of rows as Record<string, unknown>[]) {
        const got = roleOf(r);
        if (got) taken.set(String(r.session_id), got);
      }
      host.ownAgents.takenIn(taken);
      await adoptAll(
        rows as Record<string, unknown>[],
        host.ownAgents,
        (app) => host.hosted(app) !== null,
        host.places,
      );
      return answer({});
    }),
    "apps",
  );
  routes.add(
    "POST",
    "/_test/schedules",
    own((body) => {
      const groups = body.groups;
      const now = body.now;
      if (!Array.isArray(groups) || !groups.every((g) => typeof g === "string"))
        return failure(400, "groups: a list of the groups' names");
      if (!isNumber(now)) return failure(400, "now: the clock's time, in seconds since the epoch");
      schedules?.close();
      fs.rmSync(home.testSchedulesFile, { force: true });
      const names = [...groups] as string[];
      clock.now = Number(now);
      schedules = new Schedules({
        host: scheduleHostOf(host),
        file: home.testSchedulesFile,
        clock: () => clock.now,
        groups: () => names,
        wait: true,
      });
      return answer({});
    }),
    "apps",
  );
  const theirs = (): Schedules => {
    if (!schedules) throw new AppError("no schedules looked at yet: POST /_test/schedules first", 409);
    return schedules;
  };
  routes.add(
    "POST",
    "/_test/schedules/tick",
    own(async (body) => {
      const s = theirs();
      const at = body.at;
      if (!isNumber(at)) return failure(400, "at: a time, in seconds since the epoch");
      if (isNumber(body.now)) clock.now = Number(body.now);
      return answer({ ran: await s.tick(Number(at)) });
    }),
    "apps",
  );
  const TICK = 10; // ms: the timer whose lateness is the loop's delay (perf_hooks' resolution)
  const delay = monitorEventLoopDelay({ resolution: TICK });
  delay.enable();
  routes.add(
    "GET",
    "/_test/process",
    (req: { query: Record<string, string> }) => {
      const ms = (ns: number) => Math.max(0, Math.round(ns / 1e4) / 100 - TICK);
      const loop = {
        min: ms(delay.min),
        mean: ms(delay.mean),
        p50: ms(delay.percentile(50)),
        p90: ms(delay.percentile(90)),
        p99: ms(delay.percentile(99)),
        max: ms(delay.max),
        count: delay.count,
      };
      if (req.query.reset) delay.reset();
      return answer({ memory: { ...process.memoryUsage() }, loop });
    },
    "apps",
  );
  routes.add(
    "GET",
    "/_test/schedules",
    async () => {
      try {
        const s = theirs();
        return answer({ state: Object.fromEntries(Object.entries(s.state).map(([k, v]) => [k, { ...v }])) });
      } catch (err) {
        if (err instanceof AppError) return failed(err);
        throw err;
      }
    },
    "apps",
  );
}
