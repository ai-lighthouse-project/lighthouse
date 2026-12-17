// Links to files from an agent of another Lighthouse client of this server (DESIGN.md step 43): its "local" is its own
// machine, never this one's, so a path it writes opens in an app on that machine -- one this home reaches, read as any
// backend-only machine (Files shows every machine this home is connected to), else through that client itself -- and
// never in an app on this machine. The test app is Shelf (tests/apps/shelf/), whose [[links]] take `file/<path...>`.
import path from "node:path";
import { expect, lighthouseAs, homeAs, PASS, test } from "./test";
import { CLAUDE, CODEX, GATHERER, openActor } from "./home";
import { appPane, project, says } from "./app-home";

const CLAUDE_CHANNEL = "5f0c2a2e-8d1b-4c7e-9a3f-1b2c3d4e5f60";
const CODEX_CHANNEL = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b";

test("a file's path from an agent of another Lighthouse client opens in an app on that client's machine, never on this one", async ({
  page,
}) => {
  const { repo } = project();
  // a Shelf open here, on this machine: the path is not this machine's
  const opened = await page.request.post("/api/apps/open", {
    data: { app: "shelf", gatherer: GATHERER, folder: repo },
  });
  const here = ((await opened.json()) as { id: string }).id;
  // Claude runs on vm-client, another Lighthouse client of this server on machine vm (one this home reaches, not used as a
  // client of it), its own executor opened there -- "local" to vm-client, so no machine. Codex runs on far-client, on a
  // machine this home doesn't reach, with no executor yet; then on asleep-client, which is not running.
  const codexOn = { name: "far-client" };
  const faked = await homeAs(page, (home) => ({
    ...home,
    machines: [
      ...((home.machines as unknown[]) || []),
      {
        name: "vm",
        label: "vm",
        reach: [],
        home: "~/.g",
        state: "reachable",
        since: null,
        why: null,
        there: "/g",
        used: false,
      },
    ],
    launch_instances: [
      { id: "peer1", name: "vm-client", machine: "vm", up: true },
      { id: "peer2", name: "far-client", machine: "far.example", up: true },
      { id: "peer3", name: "asleep-client", machine: "far.example", up: false },
    ],
    instances: {
      ...((home.instances as Record<string, unknown>) || {}),
      "ex-peer": {
        id: "ex-peer",
        app: "executor",
        gatherer: GATHERER,
        folder: "/home/me",
        agent: CLAUDE_CHANNEL,
        title: "me",
        name: "",
        data: {},
        elsewhere: { name: "vm-client", home: "/home/me/.lighthouse-clients/vm-client", up: true },
      },
    },
    gatherers: ((home.gatherers as { agents: { channel: string }[] }[]) || []).map((g) => ({
      ...g,
      agents: g.agents.map((a) =>
        a.channel === CODEX_CHANNEL ? { ...a, cwd: "/srv", instance: { ...codexOn, home: "/x", up: true } } : a,
      ),
    })),
  }));
  const asked = await lighthouseAs(page, {
    // what vm-client's executor makes of the path, asked through vm-client: its own machine, "local" to it
    "agents.paths": (args) => ({
      machine: "local",
      paths: (args.paths as string[]).map((p) =>
        p === "." ? { path: "/home/me", type: "folder" } : { path: path.posix.resolve("/home/me", p), type: null },
      ),
    }),
    "apps.open": (args) => {
      if (args.machine) throw Object.assign(new Error(`Shelf: opened on ${args.machine}`), { kind: "refused" });
      return PASS;
    },
  });
  const shelfOpens = () => asked.made("apps.open").filter((args) => args.app === "shelf");
  await openActor(page, CLAUDE);
  await (await says(page, "said-g1", "[notes](/home/me/notes/today.md)")).click();
  await expect(page.locator(".pane-note")).toHaveText(/Shelf: opened on vm\b/);
  expect(shelfOpens()).toEqual([expect.objectContaining({ app: "shelf", folder: "/home/me", machine: "vm" })]);
  // a relative path made whole by that client's executor
  await (await says(page, "said-g2", "[notes](notes/a.md)")).click();
  await expect.poll(() => shelfOpens().length).toBe(2);
  expect(shelfOpens()[1]).toMatchObject({ machine: "vm", folder: "/home/me" });
  // an agent of a client on a machine this home doesn't reach: opened through that client
  await openActor(page, CODEX);
  await (await says(page, "said-g3", "[x](/srv/x.py)")).click();
  await expect.poll(() => shelfOpens().length).toBe(3);
  expect(shelfOpens()[2]).toMatchObject({ machine: "lighthouse:peer2" });
  // and of one that is not running: said, nothing opened
  codexOn.name = "asleep-client";
  faked.again();
  // (clicked till the home that says so has come: one before it opens through far-client again)
  const asleep = page.locator(".pane-note").filter({ hasText: "Shelf: asleep-client is not running" });
  let n = 0;
  await expect(async () => {
    await (await says(page, `said-g4-${n++}`, "[y](/srv/y.py)")).click();
    await expect(asleep).toBeVisible({ timeout: 1000 });
  }).toPass();
  expect(shelfOpens().filter((args) => args.machine === "lighthouse:peer3")).toHaveLength(0);
  await expect(appPane(page, "shelf").filter({ visible: true })).toHaveCount(0); // never this machine's Shelf
  await page.request.post("/api/apps/close", { data: { gatherer: GATHERER, instance: here } });
});
