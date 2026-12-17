// The system tier's calls of the shell's apps (`home`, `organize`, `layout`, `config`, `manage_apps`, `notifications`:
// the Sidebar's, Settings', ...), as the fake Lighthouse answers them (lighthouse_app.testing's): home.read answers `homeData`
// (the home as the platform lists it: an empty one by default) and home.watch tells it whole, {home, v} -- each setHome
// a new one, told whole again (a real platform tells its changes after the first: the fake never does) -- `topics`
// keeping those fields alone and `now`; apps.list lists the fake's own instances; apps.close closes one of them (any
// other id only recorded, in `closed`); every other stream tells `answers[call]` first, if given (a value, or fn(args)
// -> it), then each item `push(call, item)` pushes to the streams of it open. Every other call is the platform's
// default: `answers[call]`, else {} (or null).
import { Streamed, type Incoming } from "@lighthouse/protocol";
import type { Instance } from "./answers.ts";
import type { Changes } from "./fake-pane.ts";

type Args = Record<string, unknown>;

/** The home a fake platform lists until a test sets one (home.read, home.watch: setHome): no group, nothing kept. */
export const EMPTY_HOME: Readonly<Args> = Object.freeze({
  home: "",
  merged: true,
  now: 0,
  running_seconds: 0,
  gatherers: [],
  hook_servers: [],
  hiding: {},
  titles: {},
  saved: {},
  folders: {},
  gatherer_folders: { folders: [], filed: {} },
  places: {},
  tasks: {},
  seen: null,
  harness_info: {},
  harness_default: "harness", // (as the fake's harnesses: it names none)
  app_groups: {},
  instances: {},
  cwd: "",
  permission_modes: [],
  terminals: true,
  harnesses: ["harness"],
  home_dir: "",
  app_requests: [],
});

/** What the shell's calls read of the fake platform around them. */
export interface ShellHost {
  readonly instances: Map<string, Instance>;
  readonly attached: Map<string, string[]>;
  readonly closed: string[];
  readonly answers: Record<string, unknown>;
  closeInstance(inst: Instance): Promise<void>;
}

const copy = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

export class FakeShell {
  /** The home, as home.read answers it and home.watch tells it (setHome). */
  homeData: Args = copy(EMPTY_HOME) as Args;
  #v = 1;
  /** Each stream of a call open with no answer of its own here: the items pushed, not yet told. */
  readonly #pushed = new Map<string, Args[][]>();
  readonly #changes: Changes;
  readonly #host: ShellHost;

  constructor(changes: Changes, host: ShellHost) {
    this.#changes = changes;
    this.#host = host;
  }

  serves(call: string): boolean {
    return call in OWN;
  }
  serve(call: string, args: Args, inc: Incoming): unknown {
    return OWN[call](this, args, inc);
  }

  /** The home as the platform lists it now: told whole to each home.watch stream. */
  setHome(home: Args): void {
    this.homeData = copy(home);
    this.#v += 1;
    this.#changes.ring();
  }
  homeOf(topics: unknown): Args {
    const home = copy(this.homeData);
    if (!Array.isArray(topics) || !topics.length) return home;
    return Object.fromEntries(Object.entries(home).filter(([k]) => topics.includes(k) || k === "now"));
  }
  watchHome(topics: unknown, inc: Incoming): Streamed {
    async function* items(s: FakeShell, changes: Changes, v: () => number) {
      let told = 0;
      while (!inc.cancelled) {
        if (v() !== told) {
          told = v();
          yield { home: s.homeOf(topics), v: told };
        }
        if (v() === told) await changes.changed();
      }
    }
    return new Streamed(
      items(this, this.#changes, () => this.#v),
      () => this.#changes.ring(),
    );
  }

  /** A system stream with no answer of its own here: `answers[call]` first, if given, then each item pushed. */
  pushes(call: string, args: Args, inc: Incoming): Streamed {
    const first = this.#host.answers[call];
    const waiting: Args[] = first === undefined ? [] : [(typeof first === "function" ? first(args) : first) as Args];
    this.#pushed.set(call, [...(this.#pushed.get(call) || []), waiting]);
    const changes = this.#changes;
    const done = () =>
      this.#pushed.set(
        call,
        (this.#pushed.get(call) || []).filter((w) => w !== waiting),
      );
    async function* items() {
      try {
        while (!inc.cancelled) {
          if (!waiting.length) await changes.changed();
          yield* waiting.splice(0);
        }
      } finally {
        done();
      }
    }
    return new Streamed(items(), () => changes.ring());
  }
  /** An item told to every open stream of system call `call` (one with no answer of its own here). */
  push(call: string, item: unknown): void {
    for (const waiting of this.#pushed.get(call) || []) waiting.push(item as Args);
    this.#changes.ring();
  }

  appsList(args: Args): Args {
    const mine = [...this.#host.instances.values()].filter((i) => !args.group || i.gatherer === args.group);
    return {
      apps: [],
      broken: [],
      instances: mine.map((i) => ({ ...i })),
      attached: Object.fromEntries(mine.map((i) => [i.id, [...(this.#host.attached.get(i.id) || [])]])),
    };
  }
  async appsClose(args: Args): Promise<null> {
    const own = this.#host.instances.get(String(args.id));
    if (own) await this.#host.closeInstance(own);
    this.#host.closed.push(String(args.id));
    return null;
  }
}

const OWN: Readonly<Record<string, (s: FakeShell, args: Args, inc: Incoming) => unknown>> = {
  "home.read": (s, args) => s.homeOf(args.topics),
  "home.watch": (s, args, inc) => s.watchHome(args.topics, inc),
  "apps.list": (s, args) => s.appsList(args),
  "apps.close": (s, args) => s.appsClose(args),
};
