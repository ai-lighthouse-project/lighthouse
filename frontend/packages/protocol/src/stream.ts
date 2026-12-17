// A call answered by a stream: its items as they come, until either side ends it (a LighthouseStream, lighthouse.d.ts).

/** A call's answer that comes as a stream of items, until either side ends it. */
export interface LighthouseStream<T> extends AsyncIterable<T> {
  /** Each item, as it comes, given to `fn` too. */
  on(fn: (item: T) => void): LighthouseStream<T>;
  /** Ended from this side. */
  close(): void;
  /** Settled once it has ended, either side ending it; with why the other side ended it, if it failed. */
  readonly done: Promise<Error | null>;
}

/** What starts a stream: given `item` (one came) and `end` (it ended, failed or not: whether it was still going), it
 * returns what stops it from this side, if anything. */
export type StreamStart<T> = (
  item: (v: T) => void,
  end: (error: Error | null) => boolean,
) => (() => void) | null | void;

/** An error thrown where nothing waits for it, apart: one listener's error stops none of the rest. */
export const raiseApart = (e: unknown): void => {
  setTimeout(() => {
    throw e;
  });
};

/** A stream, its items given by `start`'s `item` until its `end`: to each listener (`on`), and to each `for await`. */
export function makeStream<T>(start: StreamStart<T>): LighthouseStream<T> {
  const each = new Set<(v: T) => void>();
  const queues = new Set<{ items: T[]; wake: (() => void) | null }>();
  let ended = false,
    failedWith: Error | null = null,
    settle: (e: Error | null) => void = () => {};
  const done = new Promise<Error | null>((resolve) => {
    settle = resolve;
  });
  let stop: (() => void) | null = null;
  const s: LighthouseStream<T> = {
    on(fn) {
      if (typeof fn === "function") each.add(fn);
      return s;
    },
    close() {
      if (end(null) && stop) stop();
    },
    get done() {
      return done;
    },
    [Symbol.asyncIterator]() {
      const q: { items: T[]; wake: (() => void) | null } = { items: [], wake: null };
      queues.add(q);
      const next = (): Promise<IteratorResult<T>> => {
        if (q.items.length) return Promise.resolve({ value: q.items.shift() as T, done: false });
        if (ended) {
          queues.delete(q);
          return failedWith ? Promise.reject(failedWith) : Promise.resolve({ value: undefined, done: true });
        }
        return new Promise((resolve) => {
          q.wake = () => {
            q.wake = null;
            resolve(next());
          };
        });
      };
      return {
        next,
        return() {
          queues.delete(q);
          s.close();
          return Promise.resolve({ value: undefined, done: true });
        },
      };
    },
  };
  function item(v: T) {
    if (ended) return;
    for (const fn of each) {
      try {
        fn(v);
      } catch (e) {
        raiseApart(e);
      }
    }
    for (const q of queues) {
      q.items.push(v);
      if (q.wake) q.wake();
    }
  }
  function end(error: Error | null): boolean {
    if (ended) return false;
    ended = true;
    failedWith = error || null;
    settle(failedWith);
    for (const q of queues) if (q.wake) q.wake();
    return true;
  }
  stop = start(item, end) || null;
  return s;
}

/** A stream as makeStream makes one, but what comes before anything reads it -- its items, its end -- held for the
 * first that does (`on`, or a `for await`): a stream handed over a little after it opened (a promise's continuation)
 * loses none of it. */
export function makeHeldStream<T>(start: StreamStart<T>): LighthouseStream<T> {
  const held: T[] = [];
  let read = false,
    ended: { error: Error | null } | null = null,
    give: (v: T) => void = () => {},
    finish: (error: Error | null) => boolean = () => false;
  const s = makeStream<T>((item, end) => {
    give = item;
    finish = end;
    return start(
      (v) => (read ? item(v) : void held.push(v)),
      (error) => {
        if (read) return end(error);
        if (ended) return false;
        ended = { error };
        return true;
      },
    );
  });
  const flush = () => {
    if (read) return;
    read = true;
    for (const v of held.splice(0)) give(v);
    if (ended) finish(ended.error);
  };
  const out: LighthouseStream<T> = {
    on(fn) {
      s.on(fn);
      flush();
      return out;
    },
    close() {
      read = true;
      s.close();
    },
    get done() {
      return s.done;
    },
    [Symbol.asyncIterator]() {
      const it = s[Symbol.asyncIterator]();
      flush();
      return it;
    },
  };
  return out;
}
