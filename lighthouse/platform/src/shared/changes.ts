// The bus a part reports a change on, which those that follow changes hear (DESIGN.md, step 15, section 2's shared
// modules: the Python server's hub.py's ring, without a part importing another): each change rung with the group it
// was in (null: the whole home) and what changed ("list", "agents", ...), the bus's version one more; a follower
// listens, or waits for the version to pass one it has.
export interface Change {
  version: number;
  group: string | null;
  what: string;
}

export type Listener = (change: Change) => void;

export class Changes {
  version = 0;
  private listeners = new Set<Listener>();
  private waiting: { after: number; resolve: (c: Change | null) => void }[] = [];

  /** A change rung: every listener told, every wait past it let go. */
  ring(group: string | null, what: string): Change {
    this.version += 1;
    const change = { version: this.version, group, what };
    for (const fn of [...this.listeners]) {
      try {
        fn(change);
      } catch {
        // (a listener's own failure is its own)
      }
    }
    const waiting = this.waiting;
    this.waiting = [];
    for (const w of waiting) {
      if (change.version > w.after) w.resolve(change);
      else this.waiting.push(w);
    }
    return change;
  }

  /** `fn` told of each change from now on -> what stops it. */
  listen(fn: Listener): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  /** The next change after version `after` (null: `ms` passed with none). */
  wait(after: number, ms: number): Promise<Change | null> {
    return new Promise((resolve) => {
      const entry = { after, resolve: (c: Change | null) => resolve(c) };
      this.waiting.push(entry);
      setTimeout(() => {
        const at = this.waiting.indexOf(entry);
        if (at >= 0) {
          this.waiting.splice(at, 1);
          resolve(null);
        }
      }, ms).unref();
    });
  }
}
