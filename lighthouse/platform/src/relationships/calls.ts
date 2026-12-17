// One change of the list at a time (application_layer/server/folders/__init__.py's `changing`): made whole (`Whole`),
// the coordinator agents' scopes set after it (coordinators.ts's `follow`), and every open page's list rung (`ring`).
// What changes the list -- the page's tree.* calls (tree/calls.ts), `lighthouse actors` and `lighthouse groups`
// (commands/) -- goes through it.
import type { Coordinators } from "./coordinators.ts";
import { PartlyDone } from "./errors.ts";
import type { Lock } from "./lock.ts";

export type Ring = () => void;

/** One change of the folders at a time, counted as it begins and as it ends (`changes`): a home read whose count moved
 * overlapped one (folders/__init__.py's `changing`). */
export class Whole {
  count = 0;
  readonly lock: Lock;
  constructor(lock: Lock) {
    this.lock = lock;
  }

  run<T>(fn: () => Promise<T> | T): Promise<T> {
    return this.lock.run(async () => {
      this.count += 1;
      try {
        return await fn();
      } finally {
        this.count += 1;
      }
    });
  }
}

export class Changing {
  private d: { whole: Whole; coordinators: Coordinators; ring: Ring };
  constructor(d: { whole: Whole; coordinators: Coordinators; ring: Ring }) {
    this.d = d;
  }

  /** A change of the list made whole (`Whole`), the coordinator agents' scopes set as the tree has them after it
   * (coordinators.ts's `follow`, `follow` false: not), still inside it -- then, once it is over, every open page's
   * list rung. Also after one the list could not finish (PartlyDone); never after a refusal, which changed nothing. */
  async made<T>(fn: () => Promise<T> | T, follow = true): Promise<T> {
    let made = false;
    try {
      return await this.d.whole.run(async () => {
        let ok = false;
        try {
          const value = await fn();
          ok = true;
          return value;
        } catch (err) {
          ok = err instanceof PartlyDone;
          throw err;
        } finally {
          made = ok;
          if (ok && follow) await this.d.coordinators.follow();
        }
      });
    } finally {
      if (made) this.d.ring();
    }
  }
}
