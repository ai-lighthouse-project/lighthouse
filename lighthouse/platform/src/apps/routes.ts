// apps/' routes (application_layer/server/api/apps.py's, those kept -- DESIGN.md, step 15, section 5 -- and
// api/app_catalog.py's settings route): on the platform's own origin, for its page, tests and the `lighthouse` command --
//
//   GET  /api/apps?gatherer=G                the apps found (each its manifest, its panel's origin, its `on_task` as the
//                                            user chose it), broken ones, and -- for G -- its open instances, the agents
//                                            attached to each, and its tasks (relationships/'), with when they were read (`now`)
//   GET  /api/apps/events?app&gatherer&instance&types=a,b&after&channel&limit   what the app may read
//   POST /api/apps/notify     {app, gatherer, instance, title, text?, key?, show?, where?}   a notification, checked as
//                                            its backend's is -> {id}: the browser tests' way of sending one
//   POST /api/apps/notices/settle  {gatherer, instance, which, by?, app?}   an open notification settled: `by` "user",
//                                            dismissed; "app", cleared as its app clears one (`app` names it)
//   POST /api/apps/call       {app, gatherer, instance, tool, args?}   a tool of the app called by the user, as from its
//                                            panel: its answer, as MCP gives one
//   POST /api/apps/settings   {app, agent?, on_task?, settings?}   the reader's choices of an app, each checked before
//                                            any is kept: `agent`, opened with an agent of its own from now on, or on
//                                            its own; `on_task`, what "+" on an actor or a task does with it;
//                                            `settings`, {name: value} of its [[settings]], its backend and its open
//                                            panels told -> {agent?, on_task?, settings?}
//
// and on each app's own origin, /api/<path>?gatherer&instance (any method; or /api/w/<gatherer>/<instance>/<path>,
// IN_PATH) its backend's `request` (`appApi`): an answer its backend streams relayed as it comes -- server-sent
// events, a chunked body, frames -- or a file it names served from disk, ranges and all; the panel it came from named
// by X-Lighthouse-Panel (its connection's id: kept as its query's `_panel` when it is one of the instance's open panels,
// else none); `_here` the host's own ("1": the page asking is on the host's machine).
//
// A refusal is the page's {"error": message} with its status (an AppError's).
import { ON_TASK, settingOf, settingValue, toDict } from "@lighthouse/protocol";
import type { AppApiRequest, Req, Res, Routes } from "../interfaces/http.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import type { Clock } from "../shared/clock.ts";
import { answer, dumps, failure, HttpError, jsonBody, notFound } from "../shared/http_answers.ts";
import { framed as frameBytes } from "./backends/backend.ts";
import type { Apps } from "./apps.ts";
import type { Panels } from "./panels.ts";
import { SHOWN_ON } from "./remote_files.ts";
import { backgroundOf, changed as backgroundChanged } from "./background.ts";
import { allowed, chooseOnTask, LINKS_OPEN, listedWithOnTask, type LinksOpen } from "./settings.ts";

/** A backend request naming its instance in its path, /api/w/<gatherer>/<instance>/<rest>. */
export const IN_PATH = /^w\/([^/]+)\/([0-9a-f]{16})(?:\/(.*))?$/s;
export const LOOPBACK = new Set(["127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"]);
/** the panel a request comes from: its connection's id (the kit's) */
export const PANEL_HEADER = "x-lighthouse-panel";
export const KEEPALIVE = Buffer.from(": keepalive\n\n", "utf8");
/** the most a stream waits before it looks whether its page went (the old livedocs.py's GONE_CHECK) */
export const GONE_CHECK = 5;

const failed = (err: AppError): Res => failure(err.status >= 400 && err.status < 600 ? err.status : 400, err.message);

/** `keys` of a body, each a non-empty string -> them; AppError "<keys>: required" else. */
function need(body: Record<string, unknown>, ...keys: string[]): string[] {
  const missing = keys.filter((k) => typeof body[k] !== "string" || !body[k]);
  if (missing.length) throw new AppError(`${missing.join(", ")}: required`);
  return keys.map((k) => body[k] as string);
}

/** A query's integer as FastAPI reads one (`int`): else the route is not found (app.py's `_not_valid`). */
function integer(v: string | undefined, dflt: number): number {
  if (v === undefined) return dflt;
  if (!/^\s*[+-]?\d+\s*$/.test(v)) throw new HttpError(404, "not found");
  return Number.parseInt(v, 10);
}

async function guarded(fn: () => Promise<Res> | Res): Promise<Res> {
  try {
    return await fn();
  } catch (err) {
    if (err instanceof AppError) return failed(err);
    if (err instanceof HttpError && err.status === 404 && err.message === "not found") return notFound();
    throw err;
  }
}

export function addRoutes(routes: Routes, host: Apps, panels: Panels, agents: AgentCalls, clock: Clock): void {
  const config = async () => (await agents.call("config", {})) as Record<string, unknown>;
  routes.add(
    "GET",
    "/api/apps",
    (req) =>
      guarded(async () => {
        const gatherer = req.query.gatherer || "";
        if (!gatherer) {
          const got = listedApps(host);
          return answer({
            apps: listedWithOnTask(host.settings, got.apps),
            broken: got.broken,
            instances: [],
            attached: {},
          });
        }
        const now = clock.now(); // (taken before they are read: no later than they are)
        const placed = await host.places.listed(gatherer);
        const got = listedApps(host);
        return answer({
          apps: listedWithOnTask(host.settings, got.apps),
          broken: got.broken,
          instances: placed.instances,
          attached: placed.attached,
          tasks: placed.tasks,
          now,
        });
      }),
    "apps",
  );
  routes.add(
    "GET",
    "/api/apps/events",
    (req: Req) =>
      guarded(async () => {
        const q = req.query;
        const after = integer(q.after, 0);
        const limit = integer(q.limit, 500);
        const app = q.app || "";
        const i = await host.places.find(q.gatherer || "", q.instance || "", app);
        const wanted = (q.types || "").split(",").filter((t) => t);
        return answer({ events: await host.read(app, i, wanted, after, q.channel || null, limit) });
      }),
    "apps",
  );
  routes.add(
    "POST",
    "/api/apps/notify",
    (req) =>
      guarded(async () => {
        const body = jsonBody(req.body);
        const [name, gatherer, instance] = need(body, "app", "gatherer", "instance");
        const i = await host.places.find(gatherer, instance, name);
        return answer({
          id: host.notify(
            name,
            i,
            body.title,
            body.text,
            body.key ?? null,
            body.show === undefined || body.show === null ? ["ag"] : body.show,
            body.where ?? null,
          ),
        });
      }),
    "apps",
  );
  routes.add(
    "POST",
    "/api/apps/notices/settle",
    (req) =>
      guarded(async () => {
        const body = jsonBody(req.body);
        const [gatherer, instance, which] = need(body, "gatherer", "instance", "which");
        const by = body.by === "app" ? "app" : "user";
        const name = by === "app" ? body.app : null;
        if (by === "app" && !(typeof name === "string" && name)) throw new AppError("app: required");
        await host.settleNotice(gatherer, instance, which, by, name as string | null);
        return answer({});
      }),
    "apps",
  );
  routes.add(
    "POST",
    "/api/apps/call",
    (req) =>
      guarded(async () => {
        const body = jsonBody(req.body);
        const [name, gatherer, instance, tool] = need(body, "app", "gatherer", "instance", "tool");
        const args =
          body.args && typeof body.args === "object" && !Array.isArray(body.args)
            ? (body.args as Record<string, unknown>)
            : {};
        const i = await host.places.find(gatherer, instance, name);
        return answer(await host.call(name, i, tool, args, { channel: null, gatherer }, true));
      }),
    "apps",
  );
  routes.add(
    "POST",
    "/api/apps/settings",
    (req) =>
      guarded(async () => {
        const body = jsonBody(req.body);
        const chosen = Object.fromEntries(
          Object.entries(body).filter(([k]) => ["agent", "on_task", "settings", "links"].includes(k)),
        );
        return answer(await choose(host, panels, config, String(body.app || ""), chosen));
      }),
    "apps",
  );
}

/** The user's choices of app `app` (manage_apps.py's `choose`): each checked before any is kept, then kept (module
 * doc) -> those kept: {agent?, on_task?, settings?, links?, background?}. The installer's apps.choose asks the same. */
export async function choose(
  host: Apps,
  panels: Panels,
  config: () => Promise<Record<string, unknown>>,
  app: string,
  chosen: Record<string, unknown>,
): Promise<Record<string, unknown>> {
  const m = host.need(app).manifest;
  if (!["agent", "on_task", "settings", "links", "background"].some((k) => k in chosen))
    throw new AppError("which choice? agent, on_task, settings, links or background");
  if ("settings" in chosen) {
    const s = chosen.settings;
    if (!s || typeof s !== "object" || Array.isArray(s) || !Object.keys(s).length)
      throw new AppError("settings: {name: value}");
    for (const [k, v] of Object.entries(s as Record<string, unknown>)) {
      const x = settingOf(m, k);
      if (!x) throw new AppError(`${k}: not a setting of ${m.label}`);
      try {
        settingValue(x, v);
      } catch (err) {
        throw new AppError((err as Error).message);
      }
    }
  }
  if ("agent" in chosen && typeof chosen.agent !== "boolean") throw new AppError("agent: true or false");
  if ("agent" in chosen && !m.agent.offered) throw new AppError(`${app} has no agent of its own to open with`);
  if ("on_task" in chosen && !allowed(m, chosen.on_task)) {
    const can = ON_TASK.filter((v) => allowed(m, v));
    throw new AppError(`on_task: one of ${can.join(", ")} for ${m.label}`);
  }
  if ("links" in chosen && !LINKS_OPEN.includes(chosen.links as LinksOpen))
    throw new AppError(`links: one of ${LINKS_OPEN.join(", ")}`);
  if ("background" in chosen) {
    if (typeof chosen.background !== "boolean") throw new AppError("background: true or false");
    if (backgroundOf(host, m) === null) throw new AppError(`${m.label} has no work of its own to keep running`);
  }
  let got: Record<string, unknown> = "agent" in chosen ? host.settings.choose(app, chosen.agent as boolean) : {};
  if ("on_task" in chosen) got = { ...got, on_task: chooseOnTask(host.settings, m, chosen.on_task as string) };
  if ("links" in chosen) got = { ...got, links: host.settings.chooseLinks(m, chosen.links) };
  if ("background" in chosen) {
    got = { ...got, background: host.settings.chooseBackground(m, chosen.background) };
    backgroundChanged(host); // (the Dock keeps it while it runs)
  }
  if ("settings" in chosen) {
    const now = await host.settings.setValues(m, chosen.settings, config);
    host.settingsChanged(app, now); // its backend told, if it runs
    panels.settingsChanged(app, now); // and its open panels
    got = { ...got, settings: now };
  }
  return got;
}

/** An app's own headers with the host's: one Content-Security-Policy, its own directives and the host's
 * `frame-ancestors` together. */
function withFramed(headers: Record<string, string>, port: number): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(headers)) out[k.toLowerCase()] = v;
  const host = `frame-ancestors 'self' http://127.0.0.1:${port} http://localhost:${port}`;
  const csp = [out["content-security-policy"], host].filter((p) => p).join("; ");
  return {
    ...out,
    "x-content-type-options": "nosniff",
    "cache-control": "no-store",
    "origin-agent-cluster": "?1",
    "content-security-policy": csp,
  };
}

/** The query as dict(parse_qsl(query)) reads it: names and values %-decoded ("+" a space), a blank value left out, the
 * last of a name's values its. */
export function lastValues(raw: string): Record<string, string> {
  const out: Record<string, string> = {};
  if (!raw) return out;
  for (const part of raw.split(/[&;]/)) {
    if (!part) continue;
    const at = part.indexOf("=");
    if (at < 0) continue;
    const value = part.slice(at + 1);
    if (!value) continue;
    const dec = (s: string) => {
      try {
        return decodeURIComponent(s.replace(/\+/g, " "));
      } catch {
        return s.replace(/\+/g, " ");
      }
    };
    out[dec(part.slice(0, at))] = dec(value);
  }
  return out;
}

/** A request to an app's backend's routes on its own origin (module doc). */
export function appApi(host: Apps, panels: Panels): (r: AppApiRequest) => Promise<Res> {
  return async (r) => {
    let query = lastValues(r.query);
    query._here = LOOPBACK.has(r.client) ? "1" : "0"; // the host's own: never the page's
    delete query._panel; // (the host's own too: below)
    delete query[SHOWN_ON]; // (1.23: the host's own, as _panel)
    let rest = r.path;
    const at = IN_PATH.exec(rest); // /api/w/<gatherer>/<instance>/...: what a URL with no query names
    if (at) {
      let g = at[1];
      try {
        g = decodeURIComponent(g);
      } catch {
        // (as it came)
      }
      query = { ...query, gatherer: g, instance: at[2] };
      rest = at[3] ?? "";
    }
    const panel = r.headers[PANEL_HEADER] || "";
    if (panel && query.instance && panels.opened(r.app, query.instance, panel))
      query = { ...query, _panel: panel, [SHOWN_ON]: panels.viewOn(panel) };
    let got;
    try {
      const inst = query.instance ? await host.places.find(query.gatherer ?? "", query.instance, r.app) : null;
      got = await host.request(r.app, inst, r.method, rest, query, r.body);
    } catch (err) {
      if (err instanceof AppError) return failed(err);
      throw err;
    }
    if (got.stream) {
      const s = got.stream;
      if (s.kind === "events")
        return {
          status: 200,
          headers: {
            "content-type": "text/event-stream",
            "cache-control": "no-store",
            connection: "keep-alive",
            "x-accel-buffering": "no",
          },
          body: Buffer.alloc(0),
          stream: { pieces: sse(s.items), close: () => s.close() },
        };
      const pieces =
        s.kind === "frames" ? mapItems(s.items, (f) => frameBytes(f as never)) : (s.items as AsyncIterable<Uint8Array>);
      return {
        status: got.status,
        headers: withFramed(got.headers, r.port),
        body: Buffer.alloc(0),
        stream: { pieces, close: () => s.close() },
      };
    }
    if (got.file)
      return {
        status: 200,
        headers: withFramed(got.headers, r.port),
        body: Buffer.alloc(0),
        file: {
          path: got.file.path,
          mediaType: got.file.mediaType,
          filename: got.file.filename || null,
          disposition: got.file.download ? "attachment" : "inline",
          ...(got.file.there ? { there: got.file.there } : {}), // (32.4b: on its machine's disk, served there)
        },
      };
    return { status: got.status, headers: withFramed(got.headers, r.port), body: got.body };
  };
}

/** An app's server-sent events, each (name, value) as the page reads it, a comment each GONE_CHECK seconds with none.
 * */
async function* sse(items: AsyncIterable<unknown>): AsyncGenerator<Uint8Array> {
  const it = items[Symbol.asyncIterator]();
  let pending: Promise<IteratorResult<unknown>> | null = null;
  try {
    for (;;) {
      pending ??= it.next();
      let timer: NodeJS.Timeout | undefined;
      const got = await Promise.race([
        pending,
        new Promise<"wait">((resolve) => {
          timer = setTimeout(() => resolve("wait"), GONE_CHECK * 1000);
        }),
      ]);
      clearTimeout(timer);
      if (got === "wait") {
        yield KEEPALIVE;
        continue;
      }
      pending = null;
      if (got.done) return;
      const [name, value] = got.value as [string, unknown];
      yield Buffer.from(`event: ${name}\ndata: ${dumps(value)}\n\n`, "utf8");
    }
  } finally {
    await it.return?.();
  }
}

async function* mapItems(items: AsyncIterable<unknown>, fn: (x: unknown) => Uint8Array): AsyncGenerator<Uint8Array> {
  for await (const x of items) yield fn(x);
}

/** Every app found as GET /api/apps lists it (its manifest, its panel's origin, whether the reader opens it with
 * an agent of its own, where a link to something in it opens (step 29.4), whether it comes with Lighthouse, the slot it draws in -- a first party app's alone -- whether
 * its backend failed to start), and the broken ones. */
export function listedApps(host: Apps): { apps: Record<string, unknown>[]; broken: Record<string, unknown>[] } {
  const byName = <T>(xs: [string, T][]) => xs.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const apps = byName([...host.hostedApps]).map(([n, h]) => {
    const first = host.o.installed.firstParty(h.manifest);
    return {
      ...toDict(h.manifest),
      origin: host.o.origin(n),
      folder: h.manifest.folder,
      opens_with_agent: host.settings.opensWithAgent(h.manifest),
      links_open: host.settings.linksOpen(h.manifest),
      ...(backgroundOf(host, h.manifest) === null ? {} : { background: backgroundOf(host, h.manifest) }),
      first_party: first,
      slot: first ? h.manifest.slot : "panel",
      failed: h.failed,
    };
  });
  return { apps, broken: byName([...host.broken]).map(([folder, error]) => ({ folder, error })) };
}
