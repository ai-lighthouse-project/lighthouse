// A Files panel hosted here for a machine with no window. The local backend serves its package assets only.
import path from "node:path";
import type { Instance } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { LOCAL } from "../interfaces/machines.ts";
import type { Apps } from "./apps.ts";

export class RemoteFilesRouting {
  private readonly host: Pick<Apps, "o" | "hostedApps" | "backend" | "live" | "galaxias">;

  constructor(host: RemoteFilesRouting["host"]) {
    this.host = host;
  }

  applies<T extends Pick<Instance, "machine">>(app: string, instance: T | null): instance is T & { machine: string } {
    const { o, hostedApps, galaxias } = this.host;
    if (!o.remoteFiles || app !== "files" || !instance?.machine || instance.machine === LOCAL) return false;
    if (!hostedApps.get(app)?.manifest.capabilities?.docs) return false;
    if ("id" in instance && galaxias?.elsewhere(String(instance.id))) return false;
    const machine = o.machines?.list().find((m) => m.name === instance.machine);
    // A removed machine must still follow the remote path, which reports it as unavailable.
    return !machine?.client || machine.window === false;
  }

  folder(app: string, machine: string, folder: string) {
    return this.applies(app, { machine }) ? (this.host.o.remoteFiles?.folder(machine, folder) ?? null) : null;
  }

  opened(instance: Instance) {
    return this.applies(instance.app, instance)
      ? { title: path.posix.basename(instance.folder || "/") || "/", data: instance.data }
      : null;
  }

  open(instance: Instance, args: Record<string, unknown>) {
    const { o, live } = this.host;
    if (!o.remoteFiles || !this.applies(instance.app, instance)) return null;
    if (!live.panelsOf(instance)) throw new AppError("The user's Files app is not open now");
    return o.remoteFiles.open(instance, args, (path, line) => live.tell(instance, { show: { path, line } }));
  }

  async request(
    name: string,
    instance: Instance | null,
    method: string,
    route: string,
    query: Record<string, string>,
    body: Buffer,
  ) {
    const { o } = this.host;
    if (!o.remoteFiles || !this.applies(name, instance))
      return (await this.host.backend(name, instance)).request(instance, method, route, query, body);
    if (isPanelAsset(method, route)) {
      return (await this.host.backend(name)).request(null, method, route, {}, Buffer.alloc(0));
    }
    return o.remoteFiles.request(instance, method, route, query, body);
  }
}

function isPanelAsset(method: string, route: string): boolean {
  if ((method !== "GET" && method !== "HEAD") || !route.startsWith("fileedit/")) return false;
  return route
    .slice("fileedit/".length)
    .split("/")
    .every((part) => /^[\w.-]+$/.test(part) && part !== "." && part !== "..");
}
