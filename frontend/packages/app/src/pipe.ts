// The protocol over a pair of Node streams -- an app's stdin and stdout, or the fake Lighthouse's in-memory pipes: each
// message written as a line and its bytes (wire.ts), each read back as it comes, the first held for the hellos; the
// connection lost as its input ends, fails or breaks the protocol, told once.
import { failure, type Message } from "@lighthouse/protocol";
import type { Readable, Writable } from "node:stream";
import { encode, LineReader } from "./wire.ts";

/** What a Session runs over: a Pipe (a process's stdin and stdout), or (step 28) a connected app's socket (dial.ts). */
export interface PipeLike {
  readonly what: string;
  readonly closed: Promise<string>;
  readonly isOpen: boolean;
  readonly why: string;
  send(m: Message): void;
  ready(): Promise<void> | null;
  first(): Promise<Message | null>;
  each(fn: (m: Message) => void): void;
  close(why?: string): void;
}

export class Pipe implements PipeLike {
  readonly what: string;
  /** Settled once the connection is lost, with why. */
  readonly closed: Promise<string>;
  #open = true;
  #why = "";
  #lost: (why: string) => void = () => {};
  #held: Message[] = [];
  #take: ((m: Message) => void) | null = null;
  #first: ((m: Message | null) => void) | null = null;
  readonly #in: Readable;
  readonly #out: Writable;
  readonly #reader = new LineReader();

  constructor(input: Readable, output: Writable, what: string) {
    this.what = what;
    this.#in = input;
    this.#out = output;
    this.closed = new Promise((resolve) => {
      this.#lost = resolve;
    });
    input.on("data", (chunk: Uint8Array | string) => {
      if (!this.#open) return;
      let got: Message[];
      try {
        got = this.#reader.push(typeof chunk === "string" ? new TextEncoder().encode(chunk) : chunk);
      } catch (e) {
        return this.close(`the other side broke the protocol: ${(e as Error).message}`);
      }
      for (const m of got) this.#deliver(m);
    });
    input.on("end", () => this.close("the other side ended"));
    input.on("close", () => this.close("the other side ended"));
    input.on("error", (e: Error) => this.close(`its input failed: ${e.message}`));
    output.on("error", (e: Error) => this.close(`the other side is gone (${e.message})`));
  }

  get isOpen(): boolean {
    return this.#open;
  }
  get why(): string {
    return this.#why;
  }

  #deliver(m: Message): void {
    if (this.#first) {
      const f = this.#first;
      this.#first = null;
      return f(m);
    }
    if (this.#take) this.#take(m);
    else this.#held.push(m);
  }

  /** A message sent. Gone: the connection is lost; TypeError: not something JSON carries. */
  send(m: Message): void {
    if (!this.#open) throw failure("gone", `${this.what} is closed (${this.#why})`);
    this.#out.write(encode(m));
  }

  /** While the output holds more than it has sent: when it no longer does (or the connection goes); else null. */
  ready(): Promise<void> | null {
    const out = this.#out as Writable & { writableNeedDrain?: boolean };
    if (!this.#open || !out.writableNeedDrain) return null;
    return Promise.race([new Promise<void>((r) => out.once("drain", () => r())), this.closed.then(() => {})]);
  }

  /** The next message, before any is handed on (the hello): null if the connection is lost first. */
  first(): Promise<Message | null> {
    if (this.#held.length) return Promise.resolve(this.#held.shift() as Message);
    if (!this.#open) return Promise.resolve(null);
    return new Promise((resolve) => {
      this.#first = resolve;
      void this.closed.then(() => {
        if (this.#first === resolve) {
          this.#first = null;
          resolve(null);
        }
      });
    });
  }

  /** Each message from now on to `fn`, those held first. */
  each(fn: (m: Message) => void): void {
    this.#take = fn;
    for (const m of this.#held.splice(0)) fn(m);
  }

  /** Over from this side (or lost, `why`): its output ended -- what it held sent first -- and its input let go. */
  close(why = "closed"): void {
    if (!this.#open) return;
    this.#open = false;
    this.#why = why;
    try {
      this.#out.end();
    } catch {
      // (gone already)
    }
    this.#in.destroy();
    this.#lost(why);
  }
}
