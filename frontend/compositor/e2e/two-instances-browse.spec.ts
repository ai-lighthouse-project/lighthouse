// (App protocol 1.30, router 1.4) The Sidebar's "+" starting an agent on another Lighthouse instance of the same server,
// its folder browsed there: a server and two instances of it, a and b (tests/two_instances.py's bed, started here). On
// b's page, the list head's "+" (the start group's) -> Where -> a picked -> Browse… walks a's own folders (machines.listing of a, for the start's
// group: the server's router checking it as a launch) -> a folder gone into -> Start: the agent starts on a in that
// folder, nothing asked after (no form, no box). Chromium alone: the bed is one for the spec, not a worker's.
import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { side, sideBox, sidePopup } from "./sidebar";
import { lineChip, lineOf, whereFolder, whereMachine } from "./sidebar-starts-kit";
import { closeUnasked } from "./settings-app";

const ROOT = path.resolve(import.meta.dirname, "../../..");
const PY = process.env.LIGHTHOUSE_PYTHON || path.join(ROOT, ".venv", "bin", "python");
type Bed = { a: string; b: string; homes: { a: string; b: string }; instance: string; app: string; group: string };
type Agent = { channel?: string; cwd?: string | null; instance?: { name?: string } | null };

let bed: ChildProcessWithoutNullStreams | null = null;
let said: Bed | null = null;
let root = "";

test.beforeAll(async ({ browserName }) => {
  if (browserName !== "chromium") return;
  test.setTimeout(300_000);
  root = fs.mkdtempSync(path.join(os.tmpdir(), "gx-2b-e2e-"));
  const env: Record<string, string | undefined> = { ...process.env, PYTHONPATH: ROOT, GX_TESTING: "1" };
  for (const k of Object.keys(env)) if (k.startsWith("LIGHTHOUSE_") && k !== "LIGHTHOUSE_PYTHON") delete env[k];
  bed = spawn(
    PY,
    [path.join(ROOT, "tests", "two_instances.py"), "serve", root, path.join(ROOT, "tests", "apps", "notepad")],
    { cwd: ROOT, env },
  );
  let out = "";
  let err = "";
  bed.stderr.on("data", (d) => (err += String(d)));
  said = await new Promise<Bed>((ok, fail) => {
    bed!.stdout.on("data", (d) => {
      out += String(d);
      const line = out.split("\n").find((l) => l.startsWith("{"));
      if (line) ok(JSON.parse(line) as Bed);
    });
    bed!.on("exit", (code) => fail(new Error(`the bed ended (${code}): ${err.slice(-2000)}`)));
  });
});

test.afterAll(async () => {
  if (!bed) return;
  const ended = new Promise((ok) => bed!.on("exit", ok));
  bed.stdin.end();
  await Promise.race([ended, new Promise((ok) => setTimeout(ok, 120_000))]);
  fs.rmSync(root, { recursive: true, force: true });
});

/** The agents of every group as instance `url`'s home lists them. */
async function agentsOf(url: string): Promise<Agent[]> {
  const home = (await (await fetch(`${url}/api/home`)).json()) as { gatherers?: { name: string; agents: Agent[] }[] };
  return (home.gatherers ?? []).flatMap((g) => g.agents);
}

test("b's Sidebar + starts an agent on a in a folder browsed on a: one menu, nothing asked after", async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== "chromium", "one bed for the spec: Chromium's");
  test.setTimeout(240_000);
  const s = said!;
  // a's own folders, a tree no other test's: what b's Browse… lists of a
  const tree = path.join(s.homes.a, "work", "browse-me");
  for (const sub of ["api", "web", ".hidden"]) fs.mkdirSync(path.join(tree, sub), { recursive: true });
  const picked = path.join(fs.realpathSync(tree), "web");
  const before = new Set((await agentsOf(s.b)).map((a) => a.channel));

  await page.goto(`${s.b}/`);
  await closeUnasked(page); // (the bed's homes have no model set: Settings opened over the page)
  // (the list's top: its "+", the list head's, starts in the home's start group -- as a folder's "+" in look and use)
  const plus = side(page).getByRole("button", { name: "New agent", exact: true });
  await expect(plus).toBeVisible({ timeout: 60_000 });
  await plus.click();
  await expect(lineOf(page)).toBeVisible();
  await lineChip(page, "Where").click();
  // a, as b offers it: another Lighthouse of the server (lighthouse:<a's id>)
  const peer = await whereMachine(page)
    .locator("option")
    .evaluateAll((os) => (os as HTMLOptionElement[]).map((o) => o.value).find((v) => v.startsWith("lighthouse:")));
  expect(peer).toBeTruthy();
  await whereMachine(page).selectOption(peer!);
  await whereFolder(page).fill(path.join(s.homes.a, "work"));
  await lineOf(page).getByRole("button", { name: "Browse…" }).click();
  const browse = lineOf(page).getByRole("group", { name: "Browse folders" });
  await expect(browse.locator(".b-dir", { hasText: "browse-me" })).toHaveCount(1, { timeout: 30_000 });
  await browse.locator(".b-dir", { hasText: "browse-me" }).click();
  await expect(browse.locator(".b-dir")).toHaveText(["api", "web"]); // (a's own: folders alone, no hidden one)
  await browse.locator(".b-dir", { hasText: "web" }).click();
  await expect(whereFolder(page)).toHaveValue(picked);
  await lineOf(page).getByRole("button", { name: "Start" }).click();

  // started on a, in the folder picked there -- the menu closed, no form or box asking after
  await expect(sidePopup(page)).toHaveCount(0);
  await expect(sideBox(page)).toHaveCount(0);
  await expect(side(page).locator("form.newform")).toHaveCount(0);
  await expect
    .poll(async () => (await agentsOf(s.b)).filter((a) => !before.has(a.channel)).map((a) => a.cwd), {
      timeout: 60_000,
    })
    .toEqual([picked]);
  const started = (await agentsOf(s.a)).find((a) => !before.has(a.channel) && a.cwd === picked);
  expect(started).toBeTruthy(); // (a lists it as its own: it runs there)
  const onB = (await agentsOf(s.b)).find((a) => a.channel === started!.channel);
  expect(onB?.instance?.name).toBe("a"); // (b lists it on a)
});
