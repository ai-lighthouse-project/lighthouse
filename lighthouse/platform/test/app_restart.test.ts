// An installed app's backend kept to the code installed (apps.ts's `find`, hosted.ts's `stopsOf`,
// apps/backends/supervised.ts's INSTALLED): an update or an uninstall stops its backend -- one a platform before this one
// started and left running too, not attached to yet; and an update whose app.toml is the same -- while another app's
// backend runs on; the same code installed again keeps it; a platform started again restarts a backend running code
// other than its app's now, and keeps one whose app is unchanged, or one started before its code was labelled. Each
// backend a process of a real supervisor's (test/supervisor.ts), installed by the installer (installer/installing.ts),
// found by its finding (installer/finding.ts), as main.ts wires them: the apps found again after each install, the
// host told. Each test stops what it started, and the suite's end the supervisor, with all it runs.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { Apps } from "../src/apps/apps.ts";
import type { Backend } from "../src/apps/backends/backend.ts";
import { INSTALLED } from "../src/apps/backends/supervised.ts";
import { Finding } from "../src/installer/finding.ts";
import { Installing } from "../src/installer/installing.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import type { InstalledApps } from "../src/interfaces/installer.ts";
import type { Jobs } from "../src/interfaces/services.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());

/** An app's backend by hand: it reads its code (code.txt) as it starts, says which, and its pid, to "who"; it takes a
 * reattach (its hello again). */
const BACKEND = `
import fs from "node:fs";
import readline from "node:readline";
const code = fs.readFileSync(new URL("./code.txt", import.meta.url), "utf8").trim();
const rl = readline.createInterface({ input: process.stdin });
const send = (m) => process.stdout.write(JSON.stringify(m) + "\\n");
const hello = { hello: { protocol: "1.10", app: "fake", library: "fake 1", reattach: true } };
const late = new URL("./late.txt", import.meta.url); // (its hello said that many ms late: a loaded machine's)
setTimeout(() => send(hello), fs.existsSync(late) ? Number(fs.readFileSync(late, "utf8")) : 0);
let hellos = 0;
rl.on("line", (line) => {
  const m = JSON.parse(line);
  if (m.hello) { hellos += 1; if (hellos > 1 && m.hello.reattach) send(hello); return; }
  if (m.call === "tool")
    return send({ reply: m.id, value: { content: [{ type: "text", text: JSON.stringify({ pid: process.pid, code }) }], isError: false } });
  if (m.call) send({ reply: m.id, value: null });
});
`;

const MANIFEST = (name: string, description: string) => `
name = "${name}"
label = "${name}"
version = "1"
description = "${description}"
instances = "many"
[backend]
command = ["node", "backend.mjs"]
`;

const NO_JOBS = {} as Jobs; // (a folder is installed without git)
const EACH = { timeout: 60_000 };

let sup: TestSupervisor;
const fixtures = new Set<Fixture>();
before(async () => {
  sup = await startSupervisor("gx-restart-sup-");
});
after(async () => {
  for (const f of fixtures) await f.close(); // (one a test that timed out left)
  sup.stop(); // (and everything it runs)
});

const inst = (app: string): Instance => ({
  id: "0123456789abcdef",
  app,
  gatherer: "g",
  folder: null,
  title: "",
  data: {},
  name: "",
});

/** `test()` true within `ms`, else the assertion's failure saying `what`. */
async function until(test: () => boolean | Promise<boolean>, what: string, ms = 15000): Promise<void> {
  const end = Date.now() + ms;
  while (!(await test())) {
    if (Date.now() > end) assert.fail(`not within ${ms} ms: ${what}`);
    await new Promise((ok) => setTimeout(ok, 50));
  }
}

/** A home with the installer's parts, and a platform on it that can end and start again. */
class Fixture {
  readonly home = fs.mkdtempSync(path.join(TMP, "gx-restart-"));
  readonly finding = new Finding(this.home, path.join(this.home, "shipped"), {});
  readonly installing = new Installing({
    home: this.home,
    shipped: path.join(this.home, "shipped"),
    clock: new Clock(),
    index: "",
    environment: async () => {},
    jobs: NO_JOBS,
    env: {},
  });
  host: Apps | null = null;
  private unfollow: (() => void) | null = null;
  private apps = new Set<string>();

  constructor() {
    fixtures.add(this);
  }

  /** App `app`'s source written -- its code `code`, its manifest's description `description` -- and installed from it
   * (`update`: in place of the one there), the apps found again (as the catalog's `install` does). */
  async install(app: string, code: string, description = app, update = false): Promise<void> {
    const source = path.join(this.home, "source", app);
    fs.mkdirSync(source, { recursive: true });
    fs.writeFileSync(path.join(source, "app.toml"), MANIFEST(app, description));
    fs.writeFileSync(path.join(source, "backend.mjs"), BACKEND);
    fs.writeFileSync(path.join(source, "code.txt"), code);
    const st = await this.installing.stage(source);
    await this.installing.install(st.id, update);
    this.apps.add(app);
    this.finding.refind();
  }

  uninstall(app: string): void {
    this.installing.uninstall(app, path.join(this.home, "apps", app), "home", false);
    this.finding.refind();
  }

  /** A platform started on the home (`follow`: told the apps found changed, as main.ts's is; `labels`: false, a
   * platform before the installed code was: told none). */
  start(o: { follow?: boolean; labels?: boolean } = {}): Apps {
    const f = this.finding;
    const installed: InstalledApps =
      o.labels === false
        ? {
            found: () => ({ apps: f.found().apps, broken: f.found().broken }),
            firstParty: (m) => f.firstParty(m),
            origin: (folder) => f.origin(folder),
          }
        : f;
    const host = new Apps({
      home: new Home(this.home),
      clock: new Clock(),
      installed,
      agents: {
        call: async () => [],
        feed: async () => ({ cancel() {}, [Symbol.asyncIterator]: async function* () {} }) as never,
      },
      log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
      store: new Store(path.join(this.home, `lighthouse-${Date.now()}.db`), open),
      serve: async () => null,
      callsServed: () => [],
      origin: () => null,
      supervisor: sup.client,
    });
    this.host = host;
    if (o.follow !== false) this.unfollow = f.follow(() => host.find());
    return host;
  }

  /** The platform ended as a platform ends: its backends let go of, running on. */
  async end(): Promise<void> {
    this.unfollow?.();
    this.unfollow = null;
    await this.host?.close();
    this.host = null;
  }

  /** What app `app`'s backend runs: its pid and its code (started, or attached to, as a panel's call would). */
  async who(app = "kept"): Promise<{ pid: number; code: string }> {
    const b = await (this.host as Apps).backend(app);
    const r = await b.call(inst(app), "who", {}, { channel: null, gatherer: "g" });
    return JSON.parse((r.content[0] as { text: string }).text) as { pid: number; code: string };
  }

  /** The supervisor's process of app `app`'s backend, while it runs (null: none). */
  async running(app = "kept"): Promise<number | null> {
    const p = (await sup.client.list()).find((x) => x.name === `app-${app}`);
    return p && p.state !== "exited" ? p.pid : null;
  }

  /** Everything it started stopped: its platform, its apps' processes, its home. */
  async close(): Promise<void> {
    fixtures.delete(this);
    for (const h of this.host?.hostedApps.values() ?? []) for (const b of h.backends()) await b.stop().catch(() => {});
    await this.end().catch(() => {});
    for (const app of this.apps) {
      await sup.client.stop(`app-${app}`).catch(() => null);
      await sup.client.wait(`app-${app}`, 10).catch(() => null);
      await sup.client.collect(`app-${app}`).catch(() => null);
    }
    fs.rmSync(this.home, { recursive: true, force: true });
  }
}

describe("an installed app's backend", () => {
  it("is stopped as its app is updated, the platform attached to it", EACH, async () => {
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start();
      const first = await f.who();
      const log = path.join(f.home, "apps", "kept", "log");
      const starts = () => (fs.readFileSync(log, "utf8").match(/started by the supervisor/g) || []).length;
      assert.equal(starts(), 1);
      await f.install("kept", "v2", "kept, updated", true);
      await until(async () => (await f.running()) !== first.pid, "the backend stopped");
      assert.equal((await f.who()).code, "v2");
      // its log kept by the update: its lines from before it, and the start after, in the one file
      assert.equal(starts(), 2, fs.readFileSync(log, "utf8"));
    } finally {
      await f.close();
    }
  });

  it("is stopped as its app is updated, though a platform before this one started it", EACH, async () => {
    // (live, Dec 8: Mail and Calendar updated at 14:02, their backends -- started the night before, by an earlier
    // platform, not attached to by this one yet -- left running; the new panels talked to the old backends)
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      await f.install("other", "o1");
      f.start();
      const first = await f.who();
      assert.equal(first.code, "v1");
      const other = await f.who("other");
      await f.end();
      f.start(); // (a platform started again: the backends left running, not attached to)
      assert.equal(await f.running(), first.pid);
      await f.install("kept", "v2", "kept, updated", true);
      await until(async () => (await f.running()) !== first.pid, "the backend left running stopped");
      const now = await f.who();
      assert.equal(now.code, "v2");
      assert.notEqual(now.pid, first.pid);
      assert.equal(await f.running("other"), other.pid); // (another app's untouched)
      assert.deepEqual(await f.who("other"), other);
    } finally {
      await f.close();
    }
  });

  it("is stopped as its app is updated whose app.toml is the same", EACH, async () => {
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start();
      const first = await f.who();
      await f.install("kept", "v2", "kept", true); // (its code alone changed)
      await until(async () => (await f.running()) !== first.pid, "the backend stopped");
      assert.equal((await f.who()).code, "v2");
    } finally {
      await f.close();
    }
  });

  it("is kept as the same code is installed again: by this platform, and by one started again", EACH, async () => {
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start();
      const first = await f.who();
      await f.install("kept", "v1", "kept", true); // (an Update with nothing new)
      await new Promise((ok) => setTimeout(ok, 1000));
      assert.equal(await f.running(), first.pid);
      assert.deepEqual(await f.who(), first);
      await f.end();
      f.start();
      await f.install("kept", "v1", "kept", true);
      await new Promise((ok) => setTimeout(ok, 1000));
      assert.deepEqual(await f.who(), first);
    } finally {
      await f.close();
    }
  });

  it("is stopped as its app is uninstalled, though a platform before this one started it", EACH, async () => {
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      await f.install("other", "o1");
      f.start();
      await f.who();
      const other = await f.who("other");
      await f.end();
      f.start();
      f.uninstall("kept");
      await until(async () => (await f.running()) === null, "the backend of the app uninstalled stopped");
      assert.equal(await f.running("other"), other.pid); // (another app's untouched)
    } finally {
      await f.close();
    }
  });

  it("is kept by a platform started again, its app unchanged: the same process", EACH, async () => {
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start();
      const first = await f.who();
      const labels = (await sup.client.list()).find((x) => x.name === "app-kept")?.labels ?? {};
      assert.match(String(labels[INSTALLED]), /^sha256:[0-9a-f]{32}$/); // (the code it runs, labelled)
      await f.end();
      f.start();
      assert.deepEqual(await f.who(), first);
    } finally {
      await f.close();
    }
  });

  it("is restarted by a platform started again, its app updated after it started", EACH, async () => {
    // (live, Dec 8: the 15:00 update's platform attached again to Mail's and Calendar's backends of the night before,
    // though both apps were updated at 14:02)
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start();
      const first = await f.who();
      await f.end();
      await f.install("kept", "v2", "kept, updated", true); // (no platform told: as if its stop was missed)
      assert.equal(await f.running(), first.pid);
      f.start();
      const now = await f.who();
      assert.equal(now.code, "v2");
      assert.notEqual(now.pid, first.pid);
    } finally {
      await f.close();
    }
  });

  it("is kept by a platform started again, started before its code was labelled", EACH, async () => {
    // (the backends running as this came: a platform before it labelled none with their code)
    const f = new Fixture();
    try {
      await f.install("kept", "v1");
      f.start({ labels: false });
      const first = await f.who();
      const labels = (await sup.client.list()).find((x) => x.name === "app-kept")?.labels ?? {};
      assert.equal(labels[INSTALLED], undefined);
      await f.end();
      f.start();
      assert.deepEqual(await f.who(), first);
    } finally {
      await f.close();
    }
  });
});

describe("a platform ending", () => {
  it(
    "lets go of a backend still starting once it has started: the platform ended starts it no more",
    EACH,
    async () => {
      const f = new Fixture();
      let b: Backend | null = null;
      try {
        await f.install("late", "v1");
        fs.writeFileSync(path.join(f.home, "apps", "late", "late.txt"), "1500");
        const starting = f.start().backend("late");
        await until(async () => (await f.running("late")) !== null, "its process started");
        await f.end(); // (before its hello)
        b = await starting; // (its hello said, to the platform ended)
        await new Promise((ok) => setImmediate(ok));
        // let go of, it runs on -- stopped now (as the next platform, or the user, may), the platform ended starts it no
        // more: before, it stayed the app's backend for good, attached again and again (apps.test.ts's file never ended)
        await sup.client.stop("app-late");
        await sup.client.wait("app-late", 10);
        await new Promise((ok) => setTimeout(ok, 2000)); // (its retries come every 0.2 s to 5 s)
        assert.equal(await f.running("late"), null, "started again by the platform that ended");
      } finally {
        await b?.stop().catch(() => {});
        await f.close();
      }
    },
  );
});
