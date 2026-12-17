// The system tier's agent's pane (`chat`), as the fake Lighthouse answers it (lighthouse_app.testing's): agents.view tells
// each channel's view (setView tells it again) and, asked, its detail; agents.terminal plays a channel's terminal
// (setTerminal, printTo, exitTerminal), what is typed and resized kept; agents.upload keeps the file in data.home's
// uploads/ (the platform's layout of its home). And the changes the fake's streams wait on.
import { Streamed, type Incoming } from "@lighthouse/protocol";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

type Args = Record<string, unknown>;

/** What the fake's streams wait on: a change rung, or a while gone by. */
export class Changes {
  readonly #waiting = new Set<() => void>();
  ring(): void {
    for (const fn of [...this.#waiting]) fn();
  }
  changed(ms = 500): Promise<void> {
    return new Promise((resolve) => {
      const done = () => {
        clearTimeout(t);
        this.#waiting.delete(done);
        resolve();
      };
      const t = setTimeout(done, ms);
      t.unref?.();
      this.#waiting.add(done);
    });
  }
}

const CALLS: Readonly<Record<string, string>> = {
  "agents.view": "view",
  "agents.detail": "detail",
  "agents.terminal": "terminal",
  "agents.type": "type",
  "agents.resize": "resize",
  "agents.upload": "upload",
};

export class FakePane {
  /** What agents.view tells of each channel, and its detail. */
  readonly views: Record<string, Args> = {};
  readonly details: Record<string, Args> = {};
  /** Each channel's terminal: what it printed, its exit code (null: running). */
  readonly terminals: Record<string, { out: Uint8Array; exit: number | null }> = {};
  readonly typed: [string, Uint8Array][] = [];
  readonly resized: [string, number, number][] = [];
  readonly #changes: Changes;
  readonly #home: () => string;

  constructor(changes: Changes, home: () => string) {
    this.#changes = changes;
    this.#home = home;
  }

  serves(call: string): boolean {
    return call in CALLS;
  }
  serve(call: string, args: Args, inc: Incoming): unknown {
    const channel = String(args.channel ?? "");
    switch (CALLS[call]) {
      case "view":
        return new Streamed(this.#view(channel, !!args.detail, inc), () => this.#changes.ring());
      case "detail":
        return this.details[channel] || {};
      case "terminal":
        if (args.open && !this.terminals[channel]) this.terminals[channel] = { out: new Uint8Array(0), exit: null };
        if (Number(args.cols) > 0 && Number(args.rows) > 0)
          this.resized.push([channel, Number(args.cols), Number(args.rows)]);
        return new Streamed(this.#terminal(channel, inc), () => this.#changes.ring());
      case "type":
        this.typed.push([channel, args.data as Uint8Array]);
        return null;
      case "resize":
        this.resized.push([channel, Number(args.cols), Number(args.rows)]);
        return null;
      case "upload": {
        const folder = path.join(this.#home(), "uploads");
        fs.mkdirSync(folder, { recursive: true });
        const file = path.join(folder, randomBytes(8).toString("hex") + path.extname(String(args.name || "")));
        fs.writeFileSync(file, args.data as Uint8Array);
        return { path: file };
      }
    }
    return null;
  }

  async *#view(channel: string, detail: boolean, inc: Incoming): AsyncGenerator<Args> {
    const seen: Record<string, string> = {};
    while (!inc.cancelled) {
      const now: Args = { chat: this.views[channel] || {}, ...(detail ? { detail: this.details[channel] || {} } : {}) };
      for (const [name, value] of Object.entries(now)) {
        if (seen[name] !== JSON.stringify(value)) {
          seen[name] = JSON.stringify(value);
          yield { [name]: value };
        }
      }
      await this.#changes.changed();
    }
  }

  async *#terminal(channel: string, inc: Incoming): AsyncGenerator<Args> {
    let at = -1;
    while (!inc.cancelled) {
      const t = this.terminals[channel];
      if (!t) {
        yield { exit: null, ...(at >= 0 ? {} : { none: true }) };
        return;
      }
      if (t.out.length > at) {
        yield { data: t.out.slice(Math.max(at, 0)), at: t.out.length, reset: at < 0 };
        at = t.out.length;
      }
      if (t.exit !== null) {
        yield { exit: t.exit };
        return;
      }
      await this.#changes.changed();
    }
  }

  /** What agents.view tells of `channel` (and its detail), told again to its streams. */
  setView(channel: string, view: Args, detail?: Args): void {
    this.views[channel] = view;
    if (detail) this.details[channel] = detail;
    this.#changes.ring();
  }
  /** Agent `channel`'s terminal open, having printed `printed`. */
  setTerminal(channel: string, printed: Uint8Array = new Uint8Array(0)): void {
    this.terminals[channel] = { out: printed, exit: null };
    this.#changes.ring();
  }
  printTo(channel: string, data: Uint8Array): void {
    const t = this.terminals[channel];
    const out = new Uint8Array(t.out.length + data.length);
    out.set(t.out);
    out.set(data, t.out.length);
    t.out = out;
    this.#changes.ring();
  }
  exitTerminal(channel: string, code: number | null = 0): void {
    this.terminals[channel].exit = code;
    this.#changes.ring();
  }
}
