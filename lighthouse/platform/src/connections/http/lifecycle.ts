// What the front (http.ts) holds of its listeners' lives, beyond the servers themselves (github issue 1's moves):
//
//   Upgraded   each app's port's sockets upgraded there (its panels' connections, those through a relay's tunnel too),
//              held from the upgrade's request on, till each closes: all those of one port ended once a move retires
//              it -- a server's closeAllConnections leaves an upgraded socket open -- and every one as the front closes
//   Underway   its start, the apps' ports' binds and the moves under way: the front closing waits for them first, so
//              what they listen with is closed too, and starts no other once it is closing
import type { Duplex } from "node:stream";

export class Upgraded {
  private readonly on = new Map<number, Set<Duplex>>();

  /** A socket upgraded on app port `port`, held till it closes. */
  hold(port: number, socket: Duplex): void {
    let held = this.on.get(port);
    if (!held) this.on.set(port, (held = new Set()));
    const these = held;
    these.add(socket);
    socket.once("close", () => {
      these.delete(socket);
      if (!these.size && this.on.get(port) === these) this.on.delete(port);
    });
  }

  /** Every socket upgraded on `port` ended (its listener retired). */
  end(port: number): void {
    const held = this.on.get(port);
    this.on.delete(port);
    for (const s of held ?? []) s.destroy();
  }

  /** Every one, of every port, ended. */
  endAll(): void {
    for (const port of [...this.on.keys()]) this.end(port);
  }
}

export class Underway {
  private readonly works = new Set<Promise<unknown>>();
  private closed: Promise<void> | null = null;

  /** Whether the front is closing (no start, bind or move begins then). */
  get closing(): boolean {
    return this.closed !== null;
  }

  /** `work`, held as under way till it ends. */
  track<T>(work: Promise<T>): Promise<T> {
    this.works.add(work);
    const done = () => void this.works.delete(work);
    work.then(done, done);
    return work;
  }

  /** `close` once every work under way now has ended -- asked again, the same close. */
  close(close: () => Promise<void>): Promise<void> {
    this.closed ??= Promise.allSettled([...this.works]).then(close);
    return this.closed;
  }
}
