// A queue a waiter takes from as things come (Python's queue.Queue as the host's threads used it): `put`, and
// `take(ms)` -- the next item, or EMPTY once `ms` passed with none.
export const EMPTY = Symbol("empty");

export class Queue<T> {
  private items: T[] = [];
  private waiters: ((v: T | typeof EMPTY) => void)[] = [];

  put(item: T): void {
    const w = this.waiters.shift();
    if (w) w(item);
    else this.items.push(item);
  }

  take(ms: number | null = null): Promise<T | typeof EMPTY> {
    if (this.items.length) return Promise.resolve(this.items.shift() as T);
    return new Promise((resolve) => {
      let timer: NodeJS.Timeout | null = null;
      const w = (v: T | typeof EMPTY) => {
        if (timer) clearTimeout(timer);
        resolve(v);
      };
      this.waiters.push(w);
      if (ms !== null)
        timer = setTimeout(() => {
          const at = this.waiters.indexOf(w);
          if (at >= 0) this.waiters.splice(at, 1);
          resolve(EMPTY);
        }, ms);
    });
  }

  get size(): number {
    return this.items.length;
  }
}
