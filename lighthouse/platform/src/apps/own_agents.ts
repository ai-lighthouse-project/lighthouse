// An app's own agents (application_layer/server/own_agents.py and app_agents.py, their rules): the agent an app started
// for one of its instances -- DocWriter's, Paper news's picker, made by an app's own `start_agent` (agents.start) or as
// an app is opened with an agent of its own -- the host's record of it, beside the instance's attachments (who may USE
// an instance: relationships/'); this, whom it was STARTED FOR, at most one an instance. In the platform's own database
// (lighthouse.db), table `own_agents`, one row an agent, apps/' own:
//
//   agent      its id, as the agent layer started it
//   app        the app it is the own agent of
//   instance   that app's instance (its id: an instance's id is the home's, whatever group it is in)
//
// What reads it: the page, which shows an app's agent by its record's `role`, {"app": name, "key": instance} as JSON;
// `lighthouse actors`, which names an app's agent by its app; a move of agents between groups, which takes an app's own
// agent with its instance; and a group's merge, whose instance closed for the other group's one of its app leaves its
// own agent the other one's (`repoint`). Access is not this table's.
//
//   OwnAgentsTable      every(), of(agent), ofInstance(instance), put(agent, app, instance), repoint(instance, app,
//                       to), forget(agent), takenIn(rows): the agent layer's rows from before, put in where none is kept
//   role(app, key), roleOf(said)   an app's agent's role as the page reads it, and read back
//   Messenger           an app's messages to its agents (`send`: AgentAPI's, the app its sender -- typed into the
//                       agent's terminal as Chat sends a message, the terminal opened and the agent started if they are
//                       not), an agent of its own started with a message (`start`), and (1.6) a message that starts an
//                       agent's next turn only where its turn is over (`wake`: an executor's note of a command's end;
//                       `tryWake`, which says too whether the note is to be followed: note_follow.ts); (1.19) an agent
//                       of its own closed (`close`), and an instance's every one as it closes (`closeOwn`)
//   withExecutor        (step 25) an agent started here given its own executor, in its task with the app, where its
//                       harness has a machine part -- before its first message, so it is launched with it
//   adoptAll            each session an app started attached to that app's instance -- made, if it is not yet, on the
//                       session's folder (relationships/' `adopt`), once each; one whose app is no longer found, whose instance
//                       another app took over (its manifest `replaces` the one gone), recorded as that app's first
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Manifest } from "@lighthouse/protocol";
import { ALONE, type OwnAgents, type Instance, type AppPlaces } from "../interfaces/apps.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { Store } from "../shared/store.ts";
import { format } from "./words.ts";

export const OWNER = "apps";

/** Whether an app's instances work in their folder -- one instance per folder, checkout or repository, or one that
 * asks `docs` (Files, the LaTeX Editor) -- so its own agents work there too. Any other's folder is only where it
 * happened to be opened from (Mail, Calendar: the home folder from the Dock, an agent's project from its call), and
 * its own agents work in the app's agent workspace (`<Lighthouse home>/apps/<app>/agent/`) instead. */
export function worksInFolder(m: Manifest): boolean {
  return !!m.capabilities?.docs || ["per-folder", "per-checkout", "per-repository"].includes(m.instances);
}
export const SCHEMA = `CREATE TABLE IF NOT EXISTS own_agents (
    agent    TEXT PRIMARY KEY,
    app      TEXT NOT NULL,
    instance TEXT NOT NULL
)`;
export const NAME_WAIT = 600; // how long a new actor's first call is waited for, to name it (its gatherer has it then)
export const NAME_EVERY = 2; // seconds between looks for it
/** An agent's state (AgentAPI's StatusCode) whose turn is over -- idle, its own background work alone running, its turn
 * cut off -- so that a message starts its next turn at once (`wake`). */
export const TURN_OVER = ["idle", "background", "stopped"];
/** An agent's state at work -- in a turn, its model calls failing and tried again, waiting on the person, starting --
 * whose next model call carries a note kept for it (`tryWake`'s `follow`: apps.ts follows the note, note_follow.ts). */
export const AT_WORK = ["running", "error", "asking", "starting"];

/** What `tryWake` did: the message `sent`; or not, and whether its note is to be `follow`ed to the agent's turn's end
 * -- one at work, or whose turn is over but whose terminal could not take the message now -- `asOf` the row of the
 * agent's newest event its state had stepped then (AgentAPI's AgentNow `as_of`: every row up to it before the note). */
export interface Woken {
  sent: boolean;
  follow: boolean;
  asOf: number;
}
export const NOT_AT_BOX =
  "the agent's terminal is showing a dialog or question, or has unsent text. Nothing was sent. Try again later.";

export class OwnAgentsTable implements OwnAgents {
  private store: Store;
  private kept: Map<string, [string, string]> | null = null; // its rows, read once, kept as written

  constructor(store: Store) {
    this.store = store;
    // (no group's: an agent's id and an instance's are the home's -- a discarded agent's row taken out by
    // relationships/, as application_side.py's `forget`)
    store.declare({ name: "own_agents", owner: OWNER, statements: [SCHEMA] });
  }

  private rows(): Map<string, [string, string]> {
    if (this.kept) return this.kept;
    const got = new Map<string, [string, string]>();
    const db = this.store.read();
    if (db) {
      try {
        const has = db.prepare("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'own_agents'").get();
        if (has)
          for (const r of db.prepare("SELECT agent, app, instance FROM own_agents").all() as {
            agent: string;
            app: string;
            instance: string;
          }[])
            got.set(r.agent, [r.app, r.instance]);
      } finally {
        db.close();
      }
    }
    this.kept = got;
    return got;
  }

  every(): Map<string, [string, string]> {
    return new Map(this.rows());
  }

  of(agent: string): [string, string] | null {
    return this.rows().get(agent) ?? null;
  }

  ofInstance(instance: string): string[] {
    return [...this.rows()]
      .filter(([, [, i]]) => i === instance)
      .map(([a]) => a)
      .sort();
  }

  /** Each agent's row put in, or (null) taken out, in one transaction; then kept so. */
  private write(rows: Map<string, [string, string] | null>): void {
    if (!rows.size) return;
    const current = this.rows();
    this.store.transaction(OWNER, ["own_agents"], (db) => {
      for (const [agent, made] of rows) {
        if (made === null) db.prepare("DELETE FROM own_agents WHERE agent = ?").run(agent);
        else
          db.prepare(
            "INSERT INTO own_agents (agent, app, instance) VALUES (?, ?, ?) " +
              "ON CONFLICT (agent) DO UPDATE SET app = excluded.app, instance = excluded.instance",
          ).run(agent, made[0], made[1]);
      }
    });
    for (const [agent, made] of rows) {
      if (made === null) current.delete(agent);
      else current.set(agent, made);
    }
  }

  put(agent: string, app: string, instance: string): void {
    const was = this.of(agent);
    if (!was || was[0] !== app || was[1] !== instance) this.write(new Map([[agent, [app, instance]]]));
  }

  /** The agents `instance` was started for, `to`'s (an instance of `app`) from now on -> them. */
  repoint(instance: string, app: string, to: string): string[] {
    const agents = this.ofInstance(instance);
    this.write(new Map(agents.map((a) => [a, [app, to] as [string, string]])));
    return agents;
  }

  forget(agent: string): void {
    if (this.of(agent) !== null) this.write(new Map([[agent, null]]));
  }

  /** The agent layer's rows from before put in for each agent this table keeps none of -> how many. */
  takenIn(rows: Map<string, [string, string]>): number {
    const kept = this.rows();
    const fresh = new Map([...rows].filter(([a]) => !kept.has(a)));
    this.write(fresh);
    return fresh.size;
  }
}

/** An app's agent's role as the page reads it: {"app": name, "key": instance}, as JSON -- the form every role an app's
 * agent has is stored in with the agent layer, kept so (a role is read by JSON.parse, `roleOf`). */
export const role = (app: string, key: string): string =>
  `{"app": ${JSON.stringify(app)}, "key": ${JSON.stringify(key)}}`;

/** (app, instance id) a role names -- given as it is, or a session's (its `role`): {"app": name, "key": id}, or an
 * app's own older form, {"<name>": key}; null for any other. */
export function roleOf(said: unknown): [string, string] | null {
  if (said && typeof said === "object") said = (said as Record<string, unknown>).role;
  let got: unknown;
  try {
    got = JSON.parse(typeof said === "string" && said ? said : "null");
  } catch {
    return null;
  }
  if (!got || typeof got !== "object" || Array.isArray(got)) return null;
  const d = got as Record<string, unknown>;
  if (typeof d.app === "string" && typeof d.key === "string") return [d.app, d.key];
  const keys = Object.keys(d);
  if (keys.length === 1 && typeof d[keys[0]] === "string") return [keys[0], d[keys[0]] as string];
  return null;
}

const kindOf = (err: unknown): string => String((err as { kind?: string })?.kind ?? "");
const sleep = (ms: number) =>
  new Promise<void>((resolve) => {
    const t = setTimeout(resolve, ms);
    t.unref?.();
  });

/** An app's messages to its agents, and agents of its own started (module doc). */
export class Messenger {
  private agents: AgentCalls;
  private own: OwnAgents;
  private places: () => AppPlaces;

  constructor(agents: AgentCalls, own: OwnAgents, places: () => AppPlaces) {
    this.agents = agents;
    this.own = own;
    this.places = places;
  }

  /** Whether the agent is one of the sessions started from the platform (AgentAPI's transitional `session`). */
  private async startedHere(channel: string): Promise<boolean> {
    try {
      await this.agents.call("session", { agent: channel });
      return true;
    } catch (err) {
      if (kindOf(err) === "not_found") return false;
      throw err;
    }
  }

  /** The message to the agent, in its harness's own screen; one not started here taken in first (`send`'s `group`).
   * (1.11) `said`: what an app's message is (apps.ts's `saidOf`), kept with it as the app's; null: the user's words.
   * Refused: 404, it could not be taken in; 409 ("busy"), its terminal could not take the message now. */
  async send(
    gatherer: string,
    channel: string,
    text: string,
    sender: string | null = null,
    said: object | null = null,
  ): Promise<void> {
    const group = (await this.startedHere(channel)) ? null : gatherer;
    try {
      await this.agents.call("send", {
        agent: channel,
        text,
        sender,
        group,
        fullscreen: null,
        ...(said ? { said } : {}),
      });
    } catch (err) {
      if (group !== null && !(await this.startedHere(channel)))
        throw new AppError(`${channel}: ${(err as Error).message}`, 404);
      const details = (err as { details?: Record<string, unknown> }).details ?? {};
      throw new AppError("box" in details ? NOT_AT_BOX : (err as Error).message, 409, "busy");
    }
  }

  /** (1.6) The message to an agent started here whose turn is over (TURN_OVER: its state as the home lists it now,
   * AgentAPI's `agent_now`), the app `sender` its sender, as `send` types it -> whether it was sent: not to an agent at
   * work or asking (its next call carries what the caller would have said), closed or failed, not started here (never
   * taken in for this), or whose terminal could not take a message now. (1.10) `said`: what the message is, the app's
   * own ({kind, fields}: which of its [[messages]]) -- kept with it as the app's, never the user's words. */
  async wake(
    gatherer: string,
    channel: string,
    text: string,
    sender: string,
    said: Record<string, unknown> = {},
    cid: string | null = null,
  ): Promise<boolean> {
    return (await this.tryWake(gatherer, channel, text, sender, said, cid)).sent;
  }

  /** `wake`, saying too whether the note it would have been is to be followed (Woken). `cid`: the send's own, which the
   * agent layer's record of its delivery keeps (DELIVERED) -- a note followed and sent at last names the note it was
   * kept as, which the policies then leave out (note_follow.ts). */
  async tryWake(
    gatherer: string,
    channel: string,
    text: string,
    sender: string,
    said: Record<string, unknown> = {},
    cid: string | null = null,
  ): Promise<Woken> {
    let asOf = 0;
    try {
      if (!(await this.startedHere(channel))) return { sent: false, follow: false, asOf };
      const now = (await this.agents.call("agent_now", { agent: channel, group: gatherer })) as Record<string, unknown>;
      const code = String(now?.code ?? "");
      asOf = Number(now?.as_of) || 0;
      if (!TURN_OVER.includes(code)) return { sent: false, follow: AT_WORK.includes(code), asOf };
    } catch {
      return { sent: false, follow: false, asOf };
    }
    try {
      await this.agents.call("send", {
        agent: channel,
        text,
        sender,
        said,
        group: null,
        fullscreen: null,
        ...(cid ? { cid } : {}),
      });
      return { sent: true, follow: false, asOf };
    } catch {
      return { sent: false, follow: true, asOf }; // (its terminal could not take it now: tried again as it is followed)
    }
  }

  /** A new agent of the app's own, attached to `instance` (in one task with it), started with `text` -> its
   * channel; (1.16) `said`, what that first message is (agents.start's kind: said.ts's `appSaid`), kept as the app's
   * as `send`'s is -- none: the user's words, as before. */
  async start(
    instance: Instance,
    text: string,
    name: string,
    harness: string | null,
    model: string | null,
    cwd: string,
    said: object | null = null,
  ): Promise<string> {
    let agent: string;
    let machinePart: boolean;
    try {
      ({ agent, machinePart } = await startAgent(this.agents, instance.gatherer, cwd, harness, model));
    } catch (err) {
      throw new AppError((err as Error).message);
    }
    this.own.put(agent, instance.app, instance.id); // the instance's own agent
    const places = this.places();
    if (await places.link(instance.gatherer, instance.id, agent, false, true))
      await places.attach(instance.gatherer, instance.id, agent, "app"); // the app and its agent: one task, in App agents
    if (machinePart) await withExecutor(places, instance.gatherer, agent, cwd); // (in that task: before its message)
    void named(this.agents, instance.gatherer, agent, name);
    await this.send(instance.gatherer, agent, text, instance.app, said);
    return agent;
  }

  /** (1.17, DESIGN.md step 44) The agents an instance's app declares (its [[agents]]), made as the instance opens: each
   * started with no message -- its process starts once something messages it -- in the instance's group, in its local
   * folder (an app that works in its folder: `worksInFolder`) or the app's agent workspace, named as its entry says,
   * the instance's own, in one task with it and given its own executor where its harness has a machine part -> them.
   * One that cannot start is said on stderr; the rest are made all the same. */
  async declared(instance: Instance, m: Manifest, workspace: string): Promise<string[]> {
    const made: string[] = [];
    const localFolder = instance.machine || !worksInFolder(m) ? null : instance.folder;
    const cwd = localFolder || workspace;
    const folder = path.basename(cwd.replace(/\/+$/, "")) || cwd;
    for (const def of m.agents) {
      try {
        if (!localFolder) fs.mkdirSync(workspace, { recursive: true });
        const name = format(def.name, { app: m.label, folder });
        const { agent, machinePart } = await startAgent(this.agents, instance.gatherer, cwd, null, null);
        this.own.put(agent, instance.app, instance.id); // the instance's own agent
        await this.agents.call("rename", { agent, name, group: instance.gatherer }).catch(() => undefined); // (now)
        const places = this.places();
        if (await places.link(instance.gatherer, instance.id, agent, false, true))
          await places.attach(instance.gatherer, instance.id, agent, "app"); // (one task, in App agents: 44.8)
        if (machinePart) await withExecutor(places, instance.gatherer, agent, cwd);
        made.push(agent);
      } catch (err) {
        process.stderr.write(`platform: ${m.label}'s agent ${def.name} not made (${(err as Error)?.message ?? err})\n`);
      }
    }
    return made;
  }

  /** (DESIGN.md step 44) The agents an instance was started for, gone with it -> them: one never messaged forgotten
   * (AgentAPI's `discard`: it has no conversation to keep), any other closed (`stop`, as the list's x closes one); one
   * that will not close is left as it is. */
  async closeOwn(instance: Instance): Promise<string[]> {
    const agents = this.own.ofInstance(instance.id);
    for (const agent of agents) await this.close(agent).catch(() => undefined);
    return agents;
  }

  /** (1.19) One agent closed as an app closes its own (agents.close, `closeOwn`): never messaged, forgotten (AgentAPI's
   * `discard`: it has no conversation to keep); any other closed (`stop`, as the list's × closes one: its process
   * ended, a turn it is in cut off, its conversation kept). Rejects with `stop`'s refusal. */
  async close(agent: string): Promise<void> {
    await this.agents.call("discard", { agent }).catch(() => this.agents.call("stop", { agent }));
  }

  /** (1.19) agents.close of an app (`label`, its words): `channel` closed if it is one of `instance`'s own -- its
   * [[agents]], or one its agents.start started attached -- any other refused, 403; one that will not close said. */
  async closeOf(instance: Instance, channel: unknown, label: string): Promise<void> {
    if (typeof channel !== "string" || !this.own.ofInstance(instance.id).includes(channel))
      throw new AppError(
        `${String(channel)}: not one of this ${label}'s own agents -- an app closes only its own`,
        403,
      );
    try {
      await this.close(channel);
    } catch (err) {
      throw new AppError(`${channel}: ${(err as Error)?.message ?? String(err)}`);
    }
  }
}

/** A new agent started (AgentAPI's `start`, StartSpec's defaults but those given, its permission mode "auto"; its
 * harness the home's default where none is named, step 25) -> its id, and whether its harness has a machine part
 * (Started's `machine`: `machinePart`). */
export async function startAgent(
  agents: AgentCalls,
  group: string,
  cwd: string,
  harness: string | null,
  model: string | null,
  name: string | null = null,
  alone = false,
): Promise<{ agent: string; machinePart: boolean }> {
  const spec = {
    group,
    cwd,
    harness: harness || "",
    model: model ?? null,
    name,
    permission_mode: "auto",
    driver: "terminal",
    message: null,
    role: null,
    alone, // (an actor on its own, run under `group`: startWithAgent's `alone`)
    contributions: null,
  };
  const got = (await agents.call("start", { spec })) as { agent: string; machine?: boolean };
  return { agent: got.agent, machinePart: !!got.machine };
}

/** (step 25) The new agent `agent` of `gatherer`, whose harness has a machine part, given its own executor -- the Local
 * executor's window on `machine` (none: this one) at `cwd`, in its task (relationships/' `ownExecutor`). One that does
 * not open is said on stderr: the agent runs its own tools then. */
export async function withExecutor(
  places: AppPlaces,
  gatherer: string,
  agent: string,
  cwd: string,
  machine: string | null = null,
): Promise<void> {
  if (!places.ownExecutor) return;
  try {
    await places.ownExecutor({ gatherer, session_id: agent, cwd }, { machine });
  } catch (err) {
    process.stderr.write(`platform: ${agent}'s executor did not open (${(err as Error)?.message ?? String(err)})\n`);
  }
}

/** The new actor named `said` once its gatherer has it (its first call: AgentAPI's transitional `has_calls`) -- else
 * the list shows it by its first message. */
export async function named(agents: AgentCalls, gatherer: string, agent: string, said: string): Promise<void> {
  const end = Date.now() + NAME_WAIT * 1000;
  try {
    while (Date.now() < end && !(await agents.call("has_calls", { agent, group: gatherer })))
      await sleep(NAME_EVERY * 1000);
    await agents.call("rename", { agent, name: said, group: gatherer });
  } catch {
    // (named by its first message, then)
  }
}

/** Each app's agent attached to its instance (module doc): of the sessions `rows` (AgentAPI's `sessions`, or a test's
 * rows), with the apps found now. */
export async function adoptAll(
  rows: Record<string, unknown>[],
  own: OwnAgents,
  found: (app: string) => boolean,
  places: AppPlaces,
): Promise<void> {
  for (const s of rows) {
    try {
      const sid = String(s.session_id);
      const gatherer = String(s.gatherer);
      let got = own.of(sid);
      if (got !== null && !found(got[0])) {
        // its app gone: taken over by another, if one took it
        let now: string | null = null;
        try {
          now = await places.moved(gatherer, got[1]);
        } catch {
          now = null;
        }
        if (now !== null && now !== got[0]) {
          own.put(sid, now, got[1]);
          got = [now, got[1]];
        }
      }
      if (got === null || !found(got[0])) continue;
      const [name, key] = got;
      await places.adopt(name, gatherer, key, (s.cwd as string) || null, sid);
      if (!(await places.link(gatherer, key, sid))) await places.detach(gatherer, key, sid, "access"); // not its to use
    } catch {
      // one actor's trouble is not the others'
    }
  }
}

/** The session (AgentAPI's `session`) with its role as the page reads it, where an app started it -- the agent layer's
 * own role (a coordinator's) left as it is -> it, changed in place (own_agents.py's `said`). */
export function said(own: OwnAgents, session: Record<string, unknown>): Record<string, unknown> {
  const got = own.of(String(session.session_id || ""));
  if (got !== null && !session.role) session.role = role(...got);
  return session;
}

/** How an app with an agent of its own is started (startWithAgent): (step 27.3) `machine`, the machine its instance
 * runs on -- its backend there, as apps.open's -- none: this one. Its agent runs here either way, in `cwd`; an instance
 * on another machine has no folder, since the home's folders are not there. */
export interface AppStarting {
  machine?: string | null;
  /** (step 31, provisional) both on their own: the agent an actor on its own, the instance in its group of one */
  alone?: boolean;
}

/** A new instance of `app` and a new actor working with it (app_agents.py's `start`, as the page's "+ ⋯" menu and
 * apps.start ask it): the instance opened in `cwd` (relationships/'), on `opening.machine` if one is named, a new agent
 * there (AgentAPI's `start`), recorded as the instance's own and attached to it before its harness starts, so the tool
 * gateway gives it the app's tools at launch, their task filed in the App agents folder (DESIGN.md 44.8)
 * -- named once its group has it (`name`, else the manifest's `[agent] name`) -> {instance, session}. `opening.alone`
 * (step 31, provisional: DESIGN.md): both on their own, outside every group -- the agent an actor on its own run under
 * `gatherer` (AgentAPI's `start`, `alone`), started first, then the instance opened in its group of one
 * (`self:<agent>`), as dragging an app's agent out of its group leaves them; the instance not opening, the agent
 * discarded (never started: nothing kept). */
export async function startWithAgent(
  o: {
    agents: AgentCalls;
    own: OwnAgents;
    places: AppPlaces;
    manifest: (app: string) => Manifest;
    agentWorkspace: (app: string) => string;
  },
  app: string,
  gatherer: string,
  cwd: string,
  harness: string,
  model: string | null = null,
  name: string | null = null,
  opening: AppStarting = {},
): Promise<{ instance: Instance; session: Record<string, unknown> }> {
  const m = o.manifest(app);
  if (!m.agent.offered) throw new AppError(`${m.label} has no agent of its own. Open it and put an agent in its task.`);
  const workspace = app === "browser" && !cwd.trim() ? o.agentWorkspace(app) : null; // (Browser's: no folder asked)
  if (workspace) fs.mkdirSync(workspace, { recursive: true });
  const given = cwd.trim() || workspace || ".";
  const at = path.resolve(given.startsWith("~") ? path.join(os.homedir(), given.slice(1)) : given);
  let where = at;
  try {
    where = fs.realpathSync(at);
  } catch {
    // (as given: none there)
  }
  let isDir: boolean;
  try {
    isDir = fs.statSync(where).isDirectory();
  } catch {
    isDir = false;
  }
  if (!isDir) throw new AppError(`no directory ${where}`);
  const there = opening.machine || null;
  /** the instance opened in `group` (on its machine: no folder there) */
  const openIn = (group: string) => o.places.open(app, group, there ? null : where, {}, "user", null, there);
  let inst: Instance;
  let agent: string;
  let machinePart: boolean;
  let group = gatherer;
  if (opening.alone) {
    try {
      ({ agent, machinePart } = await startAgent(o.agents, gatherer, where, harness || null, model, null, true));
    } catch (err) {
      throw new AppError((err as Error).message);
    }
    group = ALONE + agent; // (its group of one)
    try {
      inst = await openIn(group);
    } catch (err) {
      await o.agents.call("discard", { agent }).catch(() => {});
      throw err;
    }
  } else {
    inst = await openIn(gatherer);
    try {
      ({ agent, machinePart } = await startAgent(o.agents, gatherer, where, harness || null, model));
    } catch (err) {
      await o.places.close(gatherer, inst.id, "user");
      throw new AppError((err as Error).message);
    }
  }
  o.own.put(agent, app, inst.id); // the instance's own agent
  // one task, filed in App agents (44.8) as any app's own agent is, whatever folder it works in
  if (await o.places.link(group, inst.id, agent, false, true)) await o.places.attach(group, inst.id, agent, "user");
  if (machinePart) await withExecutor(o.places, group, agent, where); // (its own executor, in that task)
  const folder = path.basename(where.replace(/\/+$/, "")) || where;
  void named(o.agents, group, agent, name || format(m.agent.name, { app: m.label, folder }));
  const session = (await o.agents.call("session", { agent })) as Record<string, unknown>;
  return { instance: inst, session: said(o.own, session) };
}
