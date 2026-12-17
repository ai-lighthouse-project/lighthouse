// The fake platform's end of its connection to an app (fake-platform.ts), the hellos made: the Peer of the attachment
// now -- Lighthouse's ids even, from 2 -- and a reattach (the interface's README, "The wire"), as the platform attaches an
// app's process again by a new stream once a dropped one is back: the attachment before over (its Peer gone: what it
// asked the app failed, its streams ended, nothing more of it sent), a new Peer, the platform's hello again with
// `reattach`, and what the app sends passed over until its hello again comes.
import { failure, Peer, type Incoming, type Message } from "@lighthouse/protocol";
import type { Pipe } from "./pipe.ts";

export class FakeLink {
  readonly pipe: Pipe;
  /** The app's first hello. */
  readonly theirs: Message;
  /** How many times it was attached: 1, and one more each reattach. */
  attachments = 1;
  #peer: Peer;
  #awaiting: ((hello: Message) => void) | null = null;
  readonly #what: string;
  readonly #serve: (call: string, args: Record<string, unknown>, inc: Incoming) => unknown;

  constructor(
    pipe: Pipe,
    theirs: Message,
    what: string,
    serve: (call: string, args: Record<string, unknown>, inc: Incoming) => unknown,
  ) {
    this.pipe = pipe;
    this.theirs = theirs;
    this.#what = what;
    this.#serve = serve;
    this.#peer = this.#attached(1);
    pipe.each((msg) => {
      if (!this.#awaiting) return this.#peer.take(msg);
      if (msg.hello === undefined) return; // (the app's, for the attachment before: its hello again not come yet)
      const take = this.#awaiting;
      this.#awaiting = null;
      take(msg.hello as Message);
    });
    void pipe.closed.then((why) => {
      this.#peer.gone(why);
      this.#awaiting?.({ refused: why, gone: true });
    });
  }

  /** The Peer of the attachment now. */
  get peer(): Peer {
    return this.#peer;
  }

  /** A Peer for attachment `n`: open while the pipe is and `n` is the attachment now. */
  #attached(n: number): Peer {
    const pipe = this.pipe;
    return new Peer({
      send: (msg) => pipe.send(msg),
      open: () => pipe.isOpen && this.attachments === n,
      first: 2,
      what: this.#what,
      serve: async (call, args, inc) => this.#serve(call, args, inc),
      ready: () => pipe.ready(),
    });
  }

  /** The app attached again, `mine` the platform's hello (sent with `reattach`) -> the app's hello again. Refused: its
   * first hello did not say it takes one, or its hello again refuses this one; Gone: it went first. */
  async reattach(mine: Message): Promise<Message> {
    if (this.theirs.reattach !== true)
      throw failure("refused", `${this.#what}: the app did not say it takes a reattach: restart it instead`);
    const before = this.#peer;
    this.attachments += 1;
    this.#peer = this.#attached(this.attachments);
    before.gone(`${this.#what}: attached again`); // (its `open` false already: nothing more of it sent)
    const again = new Promise<Message>((resolve) => {
      this.#awaiting = resolve;
    });
    this.pipe.send({ hello: { ...mine, reattach: true } });
    const theirs = await again;
    if (theirs.gone) throw failure("gone", String(theirs.refused));
    if (theirs.refused) {
      this.pipe.close(String(theirs.refused));
      throw failure("refused", String(theirs.refused));
    }
    return theirs;
  }
}
