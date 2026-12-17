// apps/backends/native_pages.ts: the desktop app's link, as the apps are handed it -- to a backend that comes up while
// the link is open, not only as it opens: the app updated (its backend stopped, another in its place), the pages the
// one before made in the desktop app closed first; an app installed meanwhile, once its backend starts. Each app's
// backend a process of a real supervisor's (test/supervisor.ts), the desktop app the test's.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, it } from "node:test";
import { parseManifest as parsed, type Manifest } from "@lighthouse/protocol";
import { parse as parseToml } from "smol-toml";
import { Apps } from "../src/apps/apps.ts";
import type { Instance } from "../src/interfaces/apps.ts";
import { Clock } from "../src/shared/clock.ts";
import { Home } from "../src/shared/home_folder.ts";
import { Store } from "../src/shared/store.ts";
import { open } from "./db_service.ts";
import { startSupervisor, type TestSupervisor } from "./supervisor.ts";

const TMP = fs.realpathSync(process.env.TMPDIR || os.tmpdir());
/** A manifest from its TOML's text. */
const parseManifest = (text: string): Manifest => parsed(parseToml(text));

let sup: TestSupervisor;
before(async () => {
  sup = await startSupervisor("gx-native-sup-");
});
after(() => sup.stop());

const inst = (id: string, app: string): Instance => ({
  id,
  app,
  gatherer: "g",
  folder: null,
  title: "",
  data: {},
  name: "",
});

// An app asking `native_view`, its backend by hand -- taking the link, it
// asks the desktop app for a page at once (as the Browser opens its tabs again); `got` answers what came on it, and its
// pid -- and a desktop app of the test's, playing the browser for the apps' pages and the platform's own calls

const NATIVE = `
import readline from "node:readline";
const rl = readline.createInterface({ input: process.stdin });
const send = (m) => process.stdout.write(JSON.stringify(m) + "\\n");
send({ hello: { protocol: "1.5", app: "pages", library: "fake 1" } });
const got = [];
let native = null;
rl.on("line", (line) => {
  const m = JSON.parse(line);
  if (m.hello || m.reply !== undefined) return;
  if (m.stream !== undefined) { if (m.stream === native && m.item !== undefined) got.push(JSON.parse(m.item)); return; }
  if (m.call === "native") {
    native = m.id;
    send({ reply: m.id, stream: true });
    return send({ stream: m.id, item: JSON.stringify({ id: 1, method: "Target.createTarget", params: { url: "about:blank" } }) });
  }
  if (m.call === "tool" && m.args.tool === "got")
    return send({ reply: m.id, value: { content: [{ type: "text", text: JSON.stringify({ pid: process.pid, got }) }], isError: false } });
  if (m.call) send({ reply: m.id, value: null });
});
`;

const PAGES = `
name = "pages"
label = "Pages"
version = "1"
description = "native pages"
instances = "many"
[backend]
command = ["node", "pages.mjs"]
[panel]
entry = "panel/index.html"
[capabilities]
native_view = true
`;

/** The desktop app, as the test plays it: a page made for an app's Target.createTarget, its app's pages listed and
 * closed for the platform's calls -- each answered as the desktop app answers, its app's name on it. */
class Desktop {
  pages = new Map<string, string>(); // a page's target id -> its app
  closed: string[] = [];
  take: ((text: string | null) => void) | null = null;
  private n = 0;
  send = (text: string): void => {
    const m = JSON.parse(text) as { id: unknown; method: string; params: Record<string, unknown>; app: string };
    const answer = (result: unknown) =>
      setTimeout(() => this.take?.(JSON.stringify({ id: m.id, result, app: m.app })), 0);
    if (m.method === "Target.createTarget") {
      const id = `T${++this.n}`;
      this.pages.set(id, m.app);
      answer({ targetId: id });
    } else if (m.method === "Target.getTargets") {
      const mine = [...this.pages].filter(([, app]) => app === m.app);
      answer({ targetInfos: mine.map(([targetId]) => ({ targetId, type: "page" })) });
    } else if (m.method === "Target.closeTarget") {
      const id = String(m.params.targetId);
      const ok = this.pages.get(id) === m.app;
      if (ok) {
        this.pages.delete(id);
        this.closed.push(id);
      }
      answer({ success: ok });
    }
  };
}

/** `test()` true within `ms`, else the assertion's failure saying `what`. */
async function until(test: () => boolean | Promise<boolean>, what: string, ms = 15000): Promise<void> {
  const end = Date.now() + ms;
  while (!(await test())) {
    if (Date.now() > end) assert.fail(`not within ${ms} ms: ${what}`);
    await new Promise((ok) => setTimeout(ok, 50));
  }
}

function nativeHostOf(home: string, found: Map<string, Manifest>): Apps {
  return new Apps({
    home: new Home(home),
    clock: new Clock(),
    installed: {
      found: () => ({ apps: new Map(found), broken: new Map() }),
      firstParty: () => false,
      origin: () => "path",
    },
    agents: {
      call: async () => [],
      feed: async () => ({ cancel() {}, [Symbol.asyncIterator]: async function* () {} }) as never,
    },
    log: { call: async () => ({ rows: [] }), feed: async () => ({}) as never },
    store: new Store(path.join(home, "lighthouse.db"), open),
    serve: async () => null,
    callsServed: () => [],
    origin: () => null,
    supervisor: sup.client,
  });
}

describe("the desktop app's link", () => {
  const pagesApp = (home: string, description = "native pages"): Manifest => {
    const folder = path.join(home, "pages-app");
    fs.mkdirSync(folder, { recursive: true });
    fs.writeFileSync(path.join(folder, "pages.mjs"), NATIVE);
    return { ...parseManifest(PAGES.replace("native pages", description)), folder } as Manifest;
  };
  const got = async (host: Apps) => {
    const b = await host.backend("pages");
    const r = await b.call(inst("0123456789abcdef", "pages"), "got", {}, { channel: null, gatherer: "g" });
    return JSON.parse((r.content[0] as { text: string }).text) as { pid: number; got: Record<string, unknown>[] };
  };
  const stopAll = async (host: Apps) => {
    for (const h of host.hostedApps.values()) for (const b of h.backends()) await b.stop().catch(() => {});
    await host.close();
    await sup.client.collect("app-pages").catch(() => null);
  };

  it("is handed to the app's new backend, the app updated while it is open: the pages the one before made closed", async () => {
    // (live, Dec 5: an update replaced the Browser's backend; the new one was never handed the link, its panes blank
    // until the desktop app connected again)
    const home = fs.mkdtempSync(path.join(TMP, "gx-native-"));
    const found = new Map([["pages", pagesApp(home)]]);
    const host = nativeHostOf(home, found);
    const desktop = new Desktop();
    try {
      desktop.take = await host.nativeLink(desktop.send);
      await until(() => desktop.pages.size === 1, "the first backend's page made");
      const first = await got(host);
      await until(async () => (await got(host)).got.length === 1, "the first backend answered");
      const [made] = [...desktop.pages.keys()];
      // the app updated (its manifest changed): its backend stopped, another started in its place
      found.set("pages", pagesApp(home, "native pages, updated"));
      assert.deepEqual(host.find().changed, ["pages"]);
      await until(() => desktop.closed.includes(made), "the page the backend before made closed");
      await until(() => desktop.pages.size === 1 && !desktop.pages.has(made), "the new backend's page made");
      const second = await got(host);
      assert.notEqual(second.pid, first.pid);
      await until(async () => (await got(host)).got.length === 1, "the new backend answered over the link");
      assert.deepEqual((await got(host)).got[0], {
        id: 1,
        result: { targetId: [...desktop.pages.keys()][0] },
        app: "pages",
      });
    } finally {
      desktop.take?.(null);
      await stopAll(host);
      fs.rmSync(home, { recursive: true, force: true });
    }
  });

  it("is handed to the apps as it opens without waiting on the desktop app: none of their pages there to close", async () => {
    // (lighthouse-browser's CI, Dec 5: the link was handed only once the platform's call listing the app's pages, which a
    // desktop app not reading yet never answered, had waited out ASK_WAIT: the Browser linked 5 s late)
    const home = fs.mkdtempSync(path.join(TMP, "gx-native-"));
    const host = nativeHostOf(home, new Map([["pages", pagesApp(home)]]));
    const said: { method: string; app: string }[] = []; // what came over the link, never answered
    let take: ((text: string | null) => void) | null = null;
    try {
      take = await host.nativeLink((text) => {
        const m = JSON.parse(text) as { method: string; app: string };
        said.push({ method: m.method, app: m.app });
      });
      await until(() => said.length > 0, "the app's first message over the link");
      assert.deepEqual(said, [{ method: "Target.createTarget", app: "pages" }]);
    } finally {
      take?.(null);
      await stopAll(host);
      fs.rmSync(home, { recursive: true, force: true });
    }
  });

  it("is handed to an app installed while it is open, once its backend starts", async () => {
    const home = fs.mkdtempSync(path.join(TMP, "gx-native-"));
    const found = new Map<string, Manifest>();
    const host = nativeHostOf(home, found);
    const desktop = new Desktop();
    try {
      desktop.take = await host.nativeLink(desktop.send);
      found.set("pages", pagesApp(home));
      assert.deepEqual(host.find().added, ["pages"]);
      await got(host); // (its backend started by a call of its own, as a panel's request starts one)
      await until(() => desktop.pages.size === 1, "its page made over the link");
      await until(async () => (await got(host)).got.length === 1, "it answered over the link");
    } finally {
      desktop.take?.(null);
      await stopAll(host);
      fs.rmSync(home, { recursive: true, force: true });
    }
  });
});
