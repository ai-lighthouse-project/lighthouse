// Remote agent links use Lighthouse ownership. A machine that serves an app's files need not own the app instance.
// A LINK AN AGENT WROTE (writtenLinkInstance) says where it opens, and nothing else is tried: `?instance=<id>` that
// instance, `?new=1&machine=<name>` a new one there (linkMachine reads the name).
import { cwdOf } from "@lighthouse/ui/start-rules";
import { LOCAL, machineTrouble } from "@lighthouse/ui/home/executors";
import * as appHost from "../apps/host";
import { CTX } from "./home";
import type { Actor, AppManifest, Instance } from "./types";

type LinkOwner = NonNullable<Instance["elsewhere"]>;

function ownerOf(instance: Instance): LinkOwner | undefined {
  return instance.elsewhere ?? CTX.home.instances?.[instance.id]?.elsewhere;
}

function ownerIsReachable(owner: LinkOwner): boolean {
  return (owner.up ?? CTX.home.launch_instances?.find((peer) => peer.name === owner.name)?.up) === true;
}

export function requireReachableLinkInstance(app: AppManifest, instance: Instance): void {
  const owner = ownerOf(instance);
  if (owner && !ownerIsReachable(owner)) {
    throw new Error(`${app.label}: instance ${instance.id} is on ${owner.name}, which is not reachable`);
  }
}

export async function openRemoteLinkApp(
  app: AppManifest,
  group: string,
  agent: Actor,
  named: string,
  make: boolean,
  shown: (id: string) => unknown,
  elsewhere: (id: string) => boolean,
): Promise<{ instance: Instance; fresh: boolean }> {
  const home = CTX.home;
  const peers = home.launch_instances ?? [];
  const source = peers.find((peer) => peer.name === agent.instance?.name);
  const listed = make ? null : await appHost.groupApps(group);
  const open = (listed?.instances ?? []).filter((i) => i.app === app.name);
  if (named) {
    if (!listed) throw new Error(`${app.label}: could not check instance ${named}`);
    const exact = open.find((i) => i.id === named);
    if (!exact) throw new Error(`${app.label}: that one (${named}) is closed`);
    requireReachableLinkInstance(app, exact);
    return { instance: exact, fresh: false };
  }
  const pick = (instances: Instance[], folder?: string | null) =>
    instances.find((i) => shown(i.id)) ??
    instances.find((i) => listed?.attached[i.id]?.includes(agent.channel)) ??
    instances.find((i) => i.folder === folder && !elsewhere(i.id)) ??
    instances.find((i) => !elsewhere(i.id)) ??
    instances.find((i) => i.folder === folder) ??
    instances[0];

  if (source?.up === true) {
    const folder = cwdOf(agent) || null;
    const existing = pick(
      open.filter((i) => {
        const owner = ownerOf(i);
        return owner?.name === source.name && ownerIsReachable(owner);
      }),
      folder,
    );
    if (existing) return { instance: existing, fresh: false };
    try {
      const instance = await appHost.open(app.name, group, folder, null, false, `lighthouse:${source.id}`);
      return { instance, fresh: true };
    } catch (error) {
      const kind = (error as { kind?: string }).kind;
      if (!["not_found", "gone", "refused", "invalid", "launch_pending", "unavailable"].includes(kind ?? ""))
        throw error;
    }
  }

  const existing = pick(open.filter((i) => !ownerOf(i)));
  if (existing) return { instance: existing, fresh: false };
  const folder = app.capabilities.docs || app.instances === "per-folder" ? "~" : null;
  const instance = await appHost.open(app.name, group, folder);
  return { instance, fresh: true };
}

/** The machine an agent's link names (`?machine=<name>`), as appHost.open takes one: `local`, the Lighthouse the agent
 * runs on (its, not the reader's); a Lighthouse of this server by its name (apps_mine's "on <name>"), or by
 * `lighthouse:<id>`; else a machine the reader's Lighthouse reaches, by its name. None of these, or one not running or
 * not reachable now: an error saying so. */
export function linkMachine(app: AppManifest, agent: Actor, name: string): string {
  const home = CTX.home;
  const peers = home.launch_instances ?? [];
  const lighthouse = (said: string): string | null => {
    if (home.this_instance?.name === said) return LOCAL;
    const peer = peers.find((p) => p.name === said || `lighthouse:${p.id}` === said);
    if (!peer) return null;
    if (peer.up !== true)
      throw new Error(`${app.label}: ${peer.name} is ${peer.up === false ? "not running" : "connecting"}`);
    return `lighthouse:${peer.id}`;
  };
  if (name === LOCAL) {
    if (!agent.instance) return LOCAL;
    const there = lighthouse(agent.instance.name);
    if (!there) throw new Error(`${app.label}: the agent's Lighthouse, ${agent.instance.name}, is not known here`);
    return there;
  }
  const named = lighthouse(name);
  if (named) return named;
  if (!home.machines?.some((m) => m.name === name))
    throw new Error(`${app.label}: no Lighthouse or machine called ${name} here`);
  const trouble = machineTrouble(home, name);
  if (trouble) throw new Error(`${app.label}: ${name} is ${trouble}`);
  return name;
}

/** The instance a link agent `agent` wrote opens in: the one it names (`named`), else a new one (`make`) on the machine
 * it names (`machine`), at `folder` if one is given (a file's link: the file's folder) -- else the agent's folder where
 * it runs on that machine, else the home's for an app of folders (docs or per-folder), else none. "New" is as apps.open
 * makes it, under the app's instance policy: an app of one per folder (checkout, repository) gives the one open for that
 * folder on that machine, if there is one (`fresh` false then) -- never one on another machine. What the link does not
 * say is not guessed: a link naming no instance, a new one with no machine, or a new one of an app of one per group, is
 * an error saying so; as is an instance closed, or on a Lighthouse not reachable. */
export async function writtenLinkInstance(
  app: AppManifest,
  group: string,
  agent: Actor,
  named: string,
  make: boolean,
  machine: string | null,
  folder: string | null,
): Promise<{ instance: Instance; fresh: boolean }> {
  if (named && (make || machine))
    throw new Error(`${app.label}: a link names its instance, or a new one's machine -- not both`);
  if (named) {
    const instance = await appHost.instanceOf(app.name, group, named);
    if (!instance) throw new Error(`${app.label}: that one (${named}) is closed`);
    requireReachableLinkInstance(app, instance);
    return { instance, fresh: false };
  }
  if (!make)
    throw new Error(
      `${app.label}: the link names no instance (?instance=<id>) and asks for no new one (?new=1&machine=<machine>)`,
    );
  if (app.instances === "one")
    throw new Error(`${app.label}: a group has one ${app.label}, so its link names it (?instance=<id>)`);
  if (!machine) throw new Error(`${app.label}: a new one needs its machine (?new=1&machine=<machine>)`);
  const on = linkMachine(app, agent, machine);
  // (the agent's own Lighthouse, as linkMachine names it, whether it runs now or not: its folder is there)
  const said = agent.instance?.name;
  const own = said ? CTX.home.launch_instances?.find((p) => p.name === said) : null;
  const agents = !said || said === CTX.home.this_instance?.name ? LOCAL : own ? `lighthouse:${own.id}` : null;
  const at =
    folder ??
    (on === agents ? cwdOf(agent) || null : null) ??
    (app.capabilities.docs || app.instances === "per-folder" ? "~" : null);
  const before = app.instances === "many" ? null : await appHost.groupApps(group);
  const instance = await appHost.open(app.name, group, at, null, false, on);
  return { instance, fresh: !before?.instances.some((i) => i.id === instance.id) };
}
