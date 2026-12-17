// THE INSTALLER (DESIGN.md, step 15, section 2): the only part that changes which apps are installed -- found
// (finding.ts), staged, installed from a folder, a git URL or Lighthouse's index, updated, uninstalled (installing.ts,
// each Python app's environment by the Python SDK's command: environment.ts), a home's first run (first_run.ts), the
// Apps page's catalog (catalog.ts), the agents' requests to install waiting for the user (requests.ts), an app placed
// on another machine (on_machine.ts). It owns <home>/apps/<name>/ (all but data/), <home>/apps/.incoming/,
// <home>/first_run.json and the index. What it runs -- git, the SDK's command, tar -- runs as jobs of the home's
// supervisor (`jobs`, handed in by main.ts: connections/services/jobs.ts).
//
// What it answers (the Python server's apps/manage_apps.py and api/app_catalog.py):
//
//   the system tier's `manage_apps` calls (Settings', the page's): apps.catalog (the catalog and the requests waiting,
//   each with who asks), apps.updates, apps.stage, apps.install, apps.retry, apps.discard, apps.uninstall, apps.decide
//   -- the installer's refusals `invalid`, as the routes answered them (400)
//
//   the routes `lighthouse apps install|uninstall|update|list --all` posts (lighthouse/cli/apps.py):
//     GET  /api/apps/catalog                    {installed, broken, available, found}
//     POST /api/apps/stage      {source}        a folder or git URL copied aside and checked -> what it is, its `id`
//     POST /api/apps/install    {id, update?}   the staged app installed (`update`: in place of the one there)
//     POST /api/apps/discard    {id}            the staged app removed
//     POST /api/apps/uninstall  {name, data?}   uninstalled; `data`: its data/ deleted too
//   with `actor` -- `lighthouse apps` run in an agent's shell -- install and uninstall only ask the user: {waiting: the
//   request}, done once the user approves it (Settings: apps.decide); the asker waits on
//     GET  /api/apps/requests                   {requests}: those waiting
//     GET  /api/apps/requests/<id>              one
//
// An app installed or uninstalled is found again at once (`refind`): those that follow the apps told (its backend
// stopped, its port listened on), the page told (the list read again).
import { panelRefusal } from "../shared/panels_there.ts";
import { placeOn, sdkFiles, sdkFolders, sdkProtocols } from "./on_machine.ts";
import type { Manifest } from "@lighthouse/protocol";
import { truthy } from "../shared/arguments.ts";
import { AppError, type Answer } from "../interfaces/dispatch.ts";
import type { Req, Res, Routes } from "../interfaces/http.ts";
import type { CatalogParts, Found, FoundChanges, InstallRequest, Installed } from "../interfaces/installer.ts";
import type { AgentCalls, Jobs } from "../interfaces/services.ts";
import type { Built } from "../shared/build_paths.ts";
import type { Changes } from "../shared/changes.ts";
import type { Clock } from "../shared/clock.ts";
import { answer, failure, jsonBody } from "../shared/http_answers.ts";
import { Catalog } from "./catalog.ts";
import { makeEnvironment, ownPython } from "./environment.ts";
import { Finding } from "./finding.ts";
import { FirstRun } from "./first_run.ts";
import { InstallError, Installing } from "./installing.ts";
import { Requests } from "./requests.ts";

const PART = "installer";

/** str(v) as an f-string says it: None for none. */
function said(v: unknown): string {
  return v === null || v === undefined ? "None" : String(v);
}

/** The agent `actor` as the home names it, and its group: its name, else its first words, else its channel's start --
 * "Ada (g)" (manage_apps.py's `_who`). */
export function who(home: Record<string, unknown>, actor: string, group: string): string {
  const groups = Array.isArray(home.gatherers) ? (home.gatherers as Record<string, unknown>[]) : [];
  for (const g of groups) {
    const agents = Array.isArray(g?.agents) ? (g.agents as Record<string, unknown>[]) : [];
    for (const a of agents) {
      const session = (a.session && typeof a.session === "object" ? a.session : {}) as Record<string, unknown>;
      if (actor !== a.channel && actor !== session.started_as) continue;
      let name = a.name;
      if (name && typeof name === "object" && !Array.isArray(name)) name = (name as Record<string, unknown>).text;
      const first = String(truthy(a.last_user_message) ? a.last_user_message : "")
        .trim()
        .split("\n")[0];
      const words = [...first].slice(0, 40).join("");
      const shown = truthy(name) ? said(name) : words || `Agent ${[...actor].slice(0, 8).join("")}`;
      return `${shown} (${said(g.name)})`;
    }
  }
  return `Agent ${[...actor].slice(0, 8).join("")}` + (group ? ` (${group})` : "");
}

export class Installer implements Installed {
  readonly finding: Finding;
  readonly installing: Installing;
  readonly firstRun: FirstRun;
  readonly catalog: Catalog;
  readonly asked: Requests;
  private agents: AgentCalls;
  private parts: CatalogParts;
  private sdk: string | null;
  private jobs: Jobs;

  constructor(o: {
    home: string;
    built: Built;
    clock: Clock;
    changes: Changes;
    agents: AgentCalls;
    parts: CatalogParts;
    jobs: Jobs;
    env?: NodeJS.ProcessEnv;
    environment?: (folder: string) => Promise<void>;
    /** (1.14) the platform's own tools' names, which no app's tool named as written may have (finding.ts) */
    coreTools?: () => readonly string[];
  }) {
    const env = o.env ?? process.env;
    const list = () => o.changes.ring(null, "list"); // the page's list read again
    this.agents = o.agents;
    this.parts = o.parts;
    this.sdk = o.built.sdk ?? null;
    this.jobs = o.jobs;
    this.finding = new Finding(o.home, o.built.shipped, env, o.coreTools);
    this.finding.follow(list);
    this.installing = new Installing({
      home: o.home,
      shipped: o.built.shipped,
      clock: o.clock,
      index: o.built.appsIndex ?? "",
      environment: o.environment ?? makeEnvironment({ sdk: o.built.sdk ?? null, jobs: o.jobs, env }),
      jobs: o.jobs,
      env,
    });
    this.firstRun = new FirstRun({
      home: o.home,
      installing: this.installing,
      clock: o.clock,
      found: () => new Set(this.finding.found().apps.keys()),
      refind: () => this.finding.refind(),
      told: list,
    });
    this.catalog = new Catalog({
      installing: this.installing,
      finding: this.finding,
      firstRun: this.firstRun,
      parts: o.parts,
    });
    this.asked = new Requests({
      clock: o.clock,
      ring: list,
      settling: {
        install: (id, update) => this.catalog.install(id, update),
        uninstall: (name, data) => this.catalog.uninstall(name, data),
        discard: (id) => this.installing.discard(id),
        tellAgent: (g, c, text, record) => o.parts.tellAgent(g, c, text, record),
        about: async (op, args) => {
          if (op === "uninstall") {
            const installed = (await this.catalog.catalog()).installed as Record<string, unknown>[];
            const about = installed.find((a) => a.name === args.name);
            if (!about) throw new AppError(`${said(args.name)}: not installed`, 404);
            return about;
          }
          return this.catalog.staged(String(truthy(args.id) ? args.id : ""));
        },
      },
    });
  }

  // -- what it offers the other parts (Installed)

  found(): Found {
    return this.finding.found();
  }
  firstParty(m: Manifest): boolean {
    return this.finding.firstParty(m);
  }
  origin(folder: string): string {
    return this.finding.origin(folder);
  }
  refind(): FoundChanges {
    return this.finding.refind();
  }
  follow(fn: (changed: FoundChanges) => void): () => void {
    return this.finding.follow(fn);
  }
  version(): number {
    return this.finding.version();
  }
  listedChanged(): void {
    this.finding.listedChanged();
  }
  dataFolder(name: string, make = true): string {
    return make ? this.installing.dataFolder(name) : this.installing.dataPath(name);
  }
  environment(folder: string): string | null {
    return ownPython(folder);
  }
  requests(): InstallRequest[] {
    return this.asked.pending();
  }

  /** The home's first run, as `lighthouse start`'s platform runs it (--first-run): the index's defaults installed in the
   * background -> their names. */
  startFirstRun(): string[] {
    return this.firstRun.start();
  }

  // -- the system tier's calls (manage_apps)

  answers(): Record<string, Answer> {
    const installing =
      (fn: (args: Record<string, unknown>) => unknown): Answer =>
      async (_c, args) => {
        try {
          return await fn(args);
        } catch (err) {
          if (err instanceof InstallError) throw new AppError(err.message, 400);
          throw err;
        }
      };
    return {
      "apps.catalog": installing(async () => {
        const got = await this.catalog.catalog();
        let waiting: Record<string, unknown>[] = this.asked.pending() as unknown as Record<string, unknown>[];
        if (waiting.length) {
          let home: Record<string, unknown> = {};
          try {
            home = ((await this.agents.call("home_agents")) as Record<string, unknown>) ?? {};
          } catch {
            home = {}; // (named by their channels, then)
          }
          waiting = waiting.map((r) => ({
            ...r,
            who: who(home, String(r.actor ?? ""), String(truthy(r.gatherer) ? r.gatherer : "")),
          }));
        }
        return { ...got, requests: waiting };
      }),
      "apps.updates": installing(() => this.catalog.updates()),
      "apps.stage": installing((a) => this.catalog.stage(String(a.source))),
      "apps.install": installing((a) => this.catalog.install(String(a.id), truthy(a.update))),
      "apps.retry": installing((a) => this.catalog.retry(String(a.name))),
      "apps.discard": installing((a) => {
        this.catalog.discard(String(a.id));
        return null;
      }),
      "apps.uninstall": installing((a) => this.catalog.uninstall(String(a.name), truthy(a.data))),
      "apps.decide": (_c, a) => this.asked.settle(String(a.id), truthy(a.approve)),
      "apps.place": installing((a) => this.place(String(a.app), String(a.machine))),
    };
  }

  /** (step 23) App `name` placed on machine `machine` (on_machine.ts's `placeOn`): apps.place's, and an agent's
   * executor moved there (step 25: agents/starts.ts's `moveExecutor`, which asks no `manage_apps` of its caller) ->
   * {app, machine, folder}. AppError: no such app (404), the machine unreachable (gone), an app with a panel on a
   * machine it can't run on (403: shared/panels_there.ts's `panelRefusal`, 32.4a), the copy failed. */
  async place(name: string, machine: string): Promise<Record<string, unknown>> {
    const m = this.finding.found().apps.get(name);
    if (!m || !m.folder) throw new AppError(`${name}: no such app installed`, 404);
    const at = this.parts.machine?.(machine) ?? { why: "this platform reaches no machines" };
    if ("why" in at) throw new AppError(at.why, 503, "gone");
    const refused = await panelRefusal(m, machine, at); // (32.4a: never copied where it can't run)
    if (refused !== null) throw new AppError(refused, 403);
    return placeOn({
      app: name,
      folder: m.folder,
      sdk: sdkFolders(this.sdk),
      files: sdkFiles(this.sdk),
      protocols: sdkProtocols(this.sdk),
      machine,
      ...at,
      jobs: this.jobs,
    });
  }

  // -- its routes (api/app_catalog.py's)

  routes(r: Routes): void {
    const route =
      (fn: (req: Req) => unknown): ((req: Req) => Promise<Res>) =>
      async (req) => {
        try {
          return answer(await fn(req));
        } catch (err) {
          if (err instanceof InstallError) return failure(400, err.message);
          if (err instanceof AppError)
            return failure(err.status >= 400 && err.status < 600 ? err.status : 400, err.message);
          throw err;
        }
      };
    const text = (v: unknown): string => String(truthy(v) ? v : "");
    r.add(
      "GET",
      "/api/apps/catalog",
      route(() => this.catalog.catalog()),
      PART,
    );
    r.add(
      "POST",
      "/api/apps/stage",
      async (req) => {
        const body = jsonBody(req.body);
        return route(() => this.catalog.stage(text(body.source)))(req);
      },
      PART,
    );
    r.add(
      "POST",
      "/api/apps/install",
      async (req) => {
        const body = jsonBody(req.body);
        if (truthy(body.actor)) {
          // an agent's: the user's to approve
          const op = truthy(body.update) ? "update" : "install";
          return route(async () => ({
            waiting: await this.asked.ask(await this.sessions(), String(body.actor), op, { id: text(body.id) }),
          }))(req);
        }
        return route(() => this.catalog.install(text(body.id), truthy(body.update)))(req);
      },
      PART,
    );
    r.add(
      "POST",
      "/api/apps/discard",
      async (req) => {
        const body = jsonBody(req.body);
        return route(() => this.catalog.discard(text(body.id)))(req);
      },
      PART,
    );
    r.add(
      "POST",
      "/api/apps/uninstall",
      async (req) => {
        const body = jsonBody(req.body);
        if (truthy(body.actor)) {
          const args = { name: text(body.name), data: truthy(body.data) };
          return route(async () => ({
            waiting: await this.asked.ask(await this.sessions(), String(body.actor), "uninstall", args),
          }))(req);
        }
        return route(() => this.catalog.uninstall(text(body.name), truthy(body.data)))(req);
      },
      PART,
    );
    r.add(
      "GET",
      "/api/apps/requests",
      route(() => ({ requests: this.asked.pending() })),
      PART,
    );
    r.add(
      "GET",
      "/api/apps/requests/{rid}",
      route((req) => this.asked.get(req.params.rid)),
      PART,
    );
  }

  /** The sessions started from the platform, as AgentAPI's `sessions` gives them (who asks: its group). */
  private async sessions(): Promise<Record<string, unknown>[]> {
    const got = await this.agents.call("sessions");
    return Array.isArray(got) ? (got as Record<string, unknown>[]) : [];
  }
}
