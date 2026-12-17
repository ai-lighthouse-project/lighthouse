// One at a time, across awaits: where the Python server held a lock across an AgentAPI call (a change of the folders,
// a coordinator agent's start, the scopes followed), the TypeScript platform holds one of these -- the same scope, an
// await where the Python blocked (DESIGN.md, step 15, section 8: "Threads to one event loop").
export class Lock {
  private tail: Promise<void> = Promise.resolve();
  private held = 0;

  /** `fn` run once every holder before it has let go; the lock held till it ends, thrown or not. */
  async run<T>(fn: () => T | Promise<T>): Promise<T> {
    const before = this.tail;
    let free!: () => void;
    this.tail = new Promise<void>((resolve) => (free = resolve));
    await before;
    this.held += 1;
    try {
      return await fn();
    } finally {
      this.held -= 1;
      free();
    }
  }

  /** Whether a holder holds it now. */
  get busy(): boolean {
    return this.held > 0;
  }
}
