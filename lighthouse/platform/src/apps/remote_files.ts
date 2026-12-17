// A Files panel hosted here for a machine with no window. The local backend serves its package assets only.
import path from "node:path";
import type { Instance } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { LOCAL } from "../interfaces/machines.ts";
import type { Apps } from "./apps.ts";

export class RemoteFilesRouting {
  private readonly host: Pick<Apps, "o" | "hostedApps" | "backend" | "live" | "lighthouses" | "places">;

  constructor(host: RemoteFilesRouting["host"]) {
    this.host = host;
  }

  applies<T extends Pick<Instance, "machine">>(app: string, instance: T | null): instance is T & { machine: string } {
    const { o, hostedApps, lighthouses } = this.host;
    if (!o.remoteFiles || app !== "files" || !instance?.machine || instance.machine === LOCAL) return false;
    if (!hostedApps.get(app)?.manifest.capabilities?.docs) return false;
    if ("id" in instance && lighthouses?.elsewhere(String(instance.id))) return false;
    const machine = o.machines?.list().find((m) => m.name === instance.machine);
    // A removed machine must still follow the remote path, which reports it as unavailable.
    return !machine?.client || machine.window === false;
  }

  /** (1.23) Why request `method` of a Files panel (`query`) is not the instance's as it is now (module doc); null: it is. */
  /** (1.23) Why request `method` of a Files panel (`query`) is not the instance's as it is now (module doc); null: it is. */
  stale(name: string, instance: Instance | null, method: string, query: Record<string, string>): string | null {
    if (name !== "files" || !instance) return null;
    const on = instance.machine || LOCAL;
    const moves = this.host.places.moves?.(instance.id) ?? 0;
    const asked = query[VIEW] || query[SHOWN_ON];
    if (asked) {
      if (asked === `${on}@${moves}`) return null;
      const was = asked.slice(0, asked.lastIndexOf("@")) || asked;
      const now = was === on ? `${on} again, at another folder` : `${on}, not ${was}`;
      return `Files moved since this view opened: it shows ${now}. Nothing was read or written: reload Files`;
    }
    if (method === "GET" || method === "HEAD" || moves === 0) return null;
    return `Files now shows ${on}, and this view was opened before it moved. Nothing was written: reload Files`;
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
    const stale = this.stale(name, instance, method, query);
    if (stale) throw new AppError(stale, 412);
    const { o } = this.host;
    if (!o.remoteFiles || !this.applies(name, instance))
      return (await this.host.backend(name, instance)).request(instance, method, route, query, body);
    if (isPanelAsset(method, route)) {
      return (await this.host.backend(name)).request(null, method, route, {}, Buffer.alloc(0));
    }
    return o.remoteFiles.request(instance, method, route, query, body);
  }
}

// (1.23) A Files panel's request made for another placement than its instance has now -- a view opened before a move,
// its content and edits that machine's and folder's -- refused, never served where the instance is now. A placement is
// `<machine>@<moves>` (instance_moves.ts's viewOf), so a view of A is refused after A -> B -> A too. Files's panel says
// the placement it shows on every request (`files_view`); one that doesn't (a Files panel of before 1.23) is checked by
// the placement the instance had as its panel's connection opened (routes.ts sets `_shown`, the host's own key:
// panels.ts's `viewOn`); one naming no panel at all -- a request that outlived it -- is refused a write once the
// instance has moved.
export const VIEW = "files_view";
export const SHOWN_ON = "_shown";

function isPanelAsset(method: string, route: string): boolean {
  if ((method !== "GET" && method !== "HEAD") || !route.startsWith("fileedit/")) return false;
  return route
    .slice("fileedit/".length)
    .split("/")
    .every((part) => /^[\w.-]+$/.test(part) && part !== "." && part !== "..");
}
