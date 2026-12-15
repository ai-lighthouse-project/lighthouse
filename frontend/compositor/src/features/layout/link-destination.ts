// Remote agent links use Lighthouse ownership. A machine that serves an app's files need not own the app instance.
import { cwdOf } from "@galaxia/ui/start-rules";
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
      const instance = await appHost.open(app.name, group, folder, null, false, `galaxia:${source.id}`);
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
