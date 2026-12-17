// A read of the home as the streams send it: whole to a stream's page first, then as the changes from the read it sent
// before (patch.ts), each made once for every stream that sent that one (the Python server's
// application_layer/server/sync/versions.py).
import type { HomeRead } from "../interfaces/overview.ts";
import { diff, type Change } from "./patch.ts";

let serials = 0;

/** One read of the home: the hub's version it was read at (`v`, which the page is told), the home as JSON has it
 * (`home`: what the page gets, never changed), and the changes to it from each read a stream sent before it (`since`).
 * Two reads can have the same `v` -- the time alone changes a home, read again with nothing rung -- so a read is known
 * by itself, not by its `v`. */
export class Version implements HomeRead {
  /** the reads it keeps its changes from: the streams open are at a few at most */
  static KEPT = 8;
  readonly v: number;
  readonly home: Record<string, unknown>;
  readonly serial: number;
  private sinces = new Map<number, Change[]>();

  constructor(v: number, home: unknown) {
    this.v = v;
    this.home = structuredClone(home) as Record<string, unknown>;
    this.serial = ++serials;
  }

  /** The changes that make `base`'s home this one's (patch.ts's `diff`): made by the first stream that asks, the
   * others at that base given the same. */
  since(base: HomeRead): Change[] {
    let got = this.sinces.get(base.serial);
    if (got === undefined) {
      got = diff(base.home, this.home);
      this.sinces.set(base.serial, got);
      while (this.sinces.size > Version.KEPT) this.sinces.delete(this.sinces.keys().next().value as number);
    } else {
      this.sinces.delete(base.serial); // (the newest asked last: kept longest)
      this.sinces.set(base.serial, got);
    }
    return got;
  }
}
