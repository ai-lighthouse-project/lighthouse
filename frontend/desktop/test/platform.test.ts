// frontend/desktop/src/platform.ts: finding the home's platform, or starting it, as `ag` does. Fake servers and a fake `ag`.
import assert from "node:assert/strict";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { connect, findGalaxia, homeOf, loginEnv, probe, startPlatform, urlOf, waitFor } from "../src/platform.ts";

const tmp = mkdtempSync(path.join(os.tmpdir(), "ag-desktop-test-"));
after(() => rmSync(tmp, { recursive: true, force: true }));

/** A server answering /api/home with `body`, on a free port: its port and a way to close it. */
async function serve(body: string): Promise<{ port: number; close: () => Promise<void> }> {
  const server = http.createServer((_req, res) => res.end(body));
  await new Promise<void>((r) => server.listen(0, "127.0.0.1", r));
  return {
    port: (server.address() as AddressInfo).port,
    close: () => new Promise<void>((r) => server.close(() => r())),
  };
}

/** A port nothing listens on. */
async function freePort(): Promise<number> {
  const s = await serve("");
  await s.close();
  return s.port;
}

function script(name: string, body: string): string {
  const file = path.join(tmp, name);
  writeFileSync(file, body);
  chmodSync(file, 0o755);
  return file;
}

describe("homeOf", () => {
  test("the one given, else GALAXIA_HOME or LIGHTHOUSE_HOME, else ~/.galaxia where it is a folder, else ~/.lighthouse", () => {
    // (made absolute, never AG_HOME; HOME a folder of the test's own: what this machine's home holds is never read)
    const user = mkdtempSync(path.join(tmp, "user-"));
    assert.equal(homeOf({ HOME: user }, "/x/home"), "/x/home");
    assert.equal(homeOf({ HOME: user, GALAXIA_HOME: "/y/home", AG_HOME: "/z/ag" }), "/y/home");
    assert.equal(homeOf({ HOME: user, LIGHTHOUSE_HOME: "/n/home" }), "/n/home");
    assert.equal(homeOf({ HOME: user, GALAXIA_HOME: "~/h/../h2" }), path.join(user, "h2"));
    assert.equal(homeOf({ HOME: user, AG_HOME: "/z/ag" }), path.join(user, ".lighthouse")); // (none from before)
    mkdirSync(path.join(user, ".lighthouse"));
    symlinkSync(path.join(user, ".lighthouse"), path.join(user, ".galaxia")); // (moved, a link left: the new one)
    assert.equal(homeOf({ HOME: user }), path.join(user, ".lighthouse"));
    rmSync(path.join(user, ".galaxia"));
    mkdirSync(path.join(user, ".galaxia")); // (the user's of before, a folder of its own: it still)
    assert.equal(homeOf({ HOME: user }), path.join(user, ".galaxia"));
  });
});

describe("probe", () => {
  test("nothing there", async () => {
    assert.deepEqual(await probe(await freePort(), "/h"), { kind: "none" });
  });
  test("this home's platform", async () => {
    const s = await serve(JSON.stringify({ home: "/h" }));
    assert.deepEqual(await probe(s.port, "/h"), { kind: "ours", url: urlOf(s.port) });
    await s.close();
  });
  test("another home's platform, or another program", async () => {
    const s = await serve(JSON.stringify({ home: "/other" }));
    assert.deepEqual(await probe(s.port, "/h"), { kind: "other", what: "the platform of another home (/other)" });
    await s.close();
    const t = await serve("<html>not a platform</html>");
    assert.deepEqual(await probe(t.port, "/h"), { kind: "other", what: "another program" });
    await t.close();
  });
});

describe("findGalaxia and loginEnv", () => {
  test("galaxia on the PATH, or none", () => {
    const bin = mkdtempSync(path.join(tmp, "bin-"));
    const galaxia = path.join(bin, "galaxia");
    writeFileSync(galaxia, "#!/bin/sh\n");
    chmodSync(galaxia, 0o755);
    assert.equal(findGalaxia({ PATH: `/nowhere${path.delimiter}${bin}` }), galaxia);
    assert.equal(findGalaxia({ PATH: "/nowhere" }), null);
  });
  test("the login shell's environment, else the one given", () => {
    const shell = script("fake-shell", '#!/bin/sh\nexport FROM_LOGIN=yes\nexec /bin/sh -c "$2"\n');
    assert.equal(loginEnv({ X: "1" }, shell).FROM_LOGIN, "yes");
    assert.deepEqual(loginEnv({ X: "1" }, script("broken-shell", "#!/bin/sh\nexit 3\n")), { X: "1" });
  });
});

describe("starting the platform", () => {
  // A fake `galaxia`: `lighthouse start --no-open --port N` serves /api/home with its GALAXIA_HOME, as the real one does (and
  // leaves its pid in the home, for the test to stop it).
  const fakeGalaxia = () =>
    script(
      "galaxia",
      `#!${process.execPath}\nconst port = Number(process.argv[process.argv.indexOf("--port") + 1]);\n` +
        `console.log("platform: starting", process.argv.slice(2).join(" "));\n` +
        `require("fs").writeFileSync(require("path").join(process.env.GALAXIA_HOME, "fake.pid"), String(process.pid));\n` +
        `require("http").createServer((q, s) => s.end(JSON.stringify({ home: process.env.GALAXIA_HOME }))).listen(port, "127.0.0.1");\n`,
    );

  test("started on its own, it answers for the home and runs on", async () => {
    const home = mkdtempSync(path.join(tmp, "home-"));
    const port = await freePort();
    const started = startPlatform(fakeGalaxia(), home, port, process.env);
    try {
      assert.equal(await waitFor(port, home, started, 10_000), urlOf(port));
      assert.deepEqual(await probe(port, home), { kind: "ours", url: urlOf(port) });
    } finally {
      process.kill(started.pid);
    }
  });

  test("one that stops says why", async () => {
    const home = mkdtempSync(path.join(tmp, "home-"));
    const galaxia = script("galaxia-fails", "#!/bin/sh\necho 'galaxia: cannot listen on 127.0.0.1:1: in use' >&2\nexit 1\n");
    const started = startPlatform(galaxia, home, await freePort(), process.env);
    await assert.rejects(waitFor(await freePort(), home, started, 10_000), /stopped \(exit 1\)[\s\S]*cannot listen/);
  });

  test("connect: the home's running platform as it is; a port taken by another home's, refused", async () => {
    const s = await serve(JSON.stringify({ home: "/h" }));
    const env = () => assert.fail("nothing is started when the home's platform runs");
    assert.equal(await connect("/h", s.port, env), urlOf(s.port));
    await assert.rejects(connect("/elsewhere", s.port, env), /Port \d+ is taken by the platform of another home \(\/h\)/);
    await s.close();
  });

  test("connect: none running, it is started", async () => {
    const home = mkdtempSync(path.join(tmp, "home-"));
    const port = await freePort();
    const bin = path.dirname(fakeGalaxia());
    try {
      const url = await connect(home, port, () => ({ ...process.env, PATH: `${bin}${path.delimiter}${process.env.PATH}` }));
      assert.equal(url, urlOf(port));
    } finally {
      process.kill(Number(readFileSync(path.join(home, "fake.pid"), "utf8")));
    }
  });
});
