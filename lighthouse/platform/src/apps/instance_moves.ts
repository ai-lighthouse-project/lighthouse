// An app instance moved to another machine (instances.ts's toMachine, step 23; definition 1.23: Files's switcher): where
// it is now -- one that works in a folder, at that folder there (none: the home folder there), found there or, on a
// full client, made there as an agent's is (32.4c); never copied, never looked for on another machine -- opened by its
// backend there before anything else changes, so a folder not found, a machine not reached or a backend that cannot
// open it refuses the move with the instance as it was. Then held and recorded (`app_machine`, with its folder, title,
// data and how many moves it has made, `moves`), its panels told, and its backend where it ran told it closed (its
// machine gone: said, not thrown). Its agents stay. (I5b) Another Lighthouse instance's: refused, its owner's to move.
//
// ONE AT A TIME (`Serial`): an instance's moves and closes run in turn, each on the instance as the one before left
// it, so two moves never both start from the same machine, and a close waits for a move under way. A move whose
// instance closed, or changed machine, while its target was being opened (a record another Lighthouse instance wrote)
// commits nothing: the backend it opened there is told it closed, and the move is refused.
import fs from "node:fs";
import type { Manifest } from "@lighthouse/protocol";
import type { AppsHost, Instance } from "../interfaces/relationships.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { folderOf, LOCAL, movedTo } from "./instance_keys.ts";

/** What of instances.ts's Instances a move reads and changes. */
export interface Movable {
  readonly byId: Map<string, Instance>;
  readonly closedIds: Set<string>;
  /** each instance's moves to another machine so far (none: 0) */
  readonly moves: Map<string, number>;
  readonly serial: Serial;
  apps: AppsHost;
  instance(group: string, id: string): Promise<Instance>;
  hosted(name: string): { manifest: Manifest };
  elsewhere(id: string): unknown;
  folderOn(m: Manifest, machine: string, folder: string | null): Promise<{ folder: string; made: boolean } | null>;
  record(instance: Instance, kind: string, payload: Record<string, unknown>): void;
  ring(instance: Instance, also?: Record<string, unknown>): void;
}

/** Work on one instance run in turn (module doc): each begun once the one before it has ended, however it ended. */
export class Serial {
  private readonly tails = new Map<string, Promise<unknown>>();

  run<T>(id: string, work: () => Promise<T>): Promise<T> {
    const done = (this.tails.get(id) ?? Promise.resolve()).then(work, work);
    const tail = done.catch(() => undefined);
    this.tails.set(id, tail);
    void tail.then(() => this.tails.get(id) === tail && this.tails.delete(id));
    return done;
  }
}

/** The placement a view of instance `i` shows, `<machine>@<moves>`: what instances.machines says and instances.move
 * and a Files panel's requests are checked against. */
export const viewOf = (ins: Pick<Movable, "moves">, i: Instance): string =>
  `${i.machine ?? LOCAL}@${ins.moves.get(i.id) ?? 0}`;

/** Instance `id` of group `group` run on machine `machine` from now on, at `folder` there (module doc) -> it. `view`:
 * the placement the asker shows (viewOf): refused if the instance has moved since. */
export function moveInstance(
  ins: Movable,
  group: string,
  id: string,
  machine: string,
  by: string,
  folder: string | null,
  view: string | null = null,
): Promise<Instance> {
  return ins.serial.run(id, async () => {
    const i = await ins.instance(group, id);
    const m = ins.hosted(i.app).manifest;
    if (ins.elsewhere(i.id)) throw new AppError(`${m.label}: moved only by the Lighthouse instance that opened it`, 409);
    if (view !== null && view !== viewOf(ins, i))
      throw new AppError(
        `${m.label} moved since this view opened: it shows ${i.machine ?? LOCAL} now. Reload ${m.label}`,
        409,
      );
    const was = i.machine ?? LOCAL;
    const to = machine || LOCAL;
    if (to === was) return i;
    const target = await opened(ins, m, i, to, folder);
    const now = ins.byId.get(i.id);
    if (!now || ins.closedIds.has(i.id) || (now.machine ?? LOCAL) !== was) {
      await ins.apps.movedFrom?.(target).catch(() => undefined); // (what was opened there, let go of)
      throw new AppError(`${m.label} closed or moved while it was being moved to ${to}: nothing changed`, 409);
    }
    const moved = movedTo(now, { machine: to, folder: target.folder, title: target.title, data: target.data });
    const moves = (ins.moves.get(i.id) ?? 0) + 1;
    ins.byId.set(i.id, moved);
    ins.moves.set(i.id, moves);
    ins.record(moved, "app_machine", {
      machine: to,
      was,
      by,
      folder: moved.folder,
      title: moved.title,
      data: moved.data,
      moves,
    });
    ins.ring(moved, { machine: to, folder: moved.folder }); // (the page's: its pane's instance where it is now)
    await ins.apps.movedFrom?.(now).catch((err: unknown) => ins.apps.say?.(`${m.label}: ${String(err)}`));
    return moved;
  });
}

/** Instance `i` of app `m` as it is on machine `to`, at `folder` there, opened by its backend there (module doc). */
async function opened(ins: Movable, m: Manifest, i: Instance, to: string, folder: string | null): Promise<Instance> {
  const inFolder = !!m.panel && !!(m.capabilities?.docs || m.instances === "per-folder");
  let where = i.folder;
  if (inFolder && to !== LOCAL) where = (await ins.folderOn(m, to, folder || "~"))?.folder ?? null;
  else if (inFolder) where = folderHere(m.label, folder || "~");
  const there = movedTo(i, { machine: to, folder: where });
  if (!ins.apps.hasBackend(i.app)) return there;
  const got = await ins.apps.opened(there, {});
  return { ...there, title: got.title, data: { ...got.data } };
}

/** Folder `folder` on this Lighthouse's own machine, for a move here: made absolute (~ the home folder) and found there
 * as a folder -- never made. */
function folderHere(label: string, folder: string): string {
  const where = folderOf(folder) as string;
  if (!fs.statSync(where, { throwIfNoEntry: false })?.isDirectory())
    throw new AppError(`${label}: no folder ${where} on this machine`, 404);
  return where;
}
