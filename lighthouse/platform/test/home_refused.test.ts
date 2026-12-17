// Under tests the user's own home is refused (lighthouse/core/home.py's UNDER TESTS): the platform's homeFolder -- the
// home it serves, said or not -- refuses one of the user's own Lighthouse folders (~/.lighthouse, its server's folder, the
// clients'), or a folder in one, said with its path, where GX_TESTING=1 and no test means it (GX_TESTING_DEFAULT_HOME).
// HOME is a folder of the test's own throughout: nothing of the user's is read.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { socketFor } from "../src/connections/services/db_client.ts";
import { dataFolder, homeFolder, ownFolder, refusedHome } from "../src/shared/home_folder.ts";

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "gx-uh-")));
const user = path.join(tmp, "user");
fs.mkdirSync(user);
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

describe("the platform's home, under tests", () => {
  const env = { HOME: user, GX_TESTING: "1" } as NodeJS.ProcessEnv;

  it("refuses the user's own, said or not, with its path", () => {
    // (its default: ~/.lighthouse -- ownFolder)
    assert.throws(() => homeFolder(undefined, env), new RegExp(`${path.join(user, ".lighthouse")} is the user's own`));
    for (const said of [".lighthouse", ".lighthouse-server", ".lighthouse-clients/srv", ".lighthouse/agents"])
      assert.throws(() => homeFolder(path.join(user, said), env), /refused/);
  });

  it("keeps a test's own, and the user's where not under tests or meant", () => {
    const mine = path.join(tmp, "home");
    assert.equal(homeFolder(mine, env), mine);
    assert.equal(homeFolder(undefined, { ...env, LIGHTHOUSE_HOME: mine }), mine);
    assert.equal(refusedHome(path.join(user, ".lighthouse-node"), env), null);
    assert.equal(homeFolder(undefined, { HOME: user }), path.join(user, ".lighthouse"));
    assert.equal(homeFolder(undefined, { ...env, GX_TESTING_DEFAULT_HOME: "1" }), path.join(user, ".lighthouse"));
  });

  it("takes ~/.lighthouse (ownFolder)", () => {
    const top = fs.mkdtempSync(path.join(tmp, "top-"));
    assert.equal(ownFolder(".lighthouse", top), path.join(top, ".lighthouse"));
    assert.equal(ownFolder(".lighthouse-clients", top), path.join(top, ".lighthouse-clients"));
    assert.equal(homeFolder(undefined, { HOME: top }), path.join(top, ".lighthouse"));
  });
});

// (2026-12-10) a rehearsal's copy of ~/.lighthouse whose data.json still named ~/.lighthouse-server: its data refused, and a
// database socket named there, under tests (core/home.py's `_data_refused`, `refused_socket`).
describe("a home's data, under tests", () => {
  const server = path.join(user, ".lighthouse-server");
  const copy = path.join(tmp, "rehearsal");
  fs.mkdirSync(server, { recursive: true });
  fs.mkdirSync(copy, { recursive: true });
  fs.writeFileSync(path.join(copy, "data.json"), JSON.stringify({ folder: server }));
  // (the suite's own database service, named by LIGHTHOUSE_DB_SOCKET for every other test: not this one's)
  const testing = { ...process.env, HOME: user, GX_TESTING: "1" } as NodeJS.ProcessEnv;
  delete testing.LIGHTHOUSE_DB_SOCKET;
  const was = {
    HOME: process.env.HOME,
    GX_TESTING: process.env.GX_TESTING,
    GX_TESTING_DEFAULT_HOME: process.env.GX_TESTING_DEFAULT_HOME,
  };
  const as = (env: NodeJS.ProcessEnv, f: () => void) => {
    Object.assign(process.env, { HOME: env.HOME, GX_TESTING: env.GX_TESTING ?? "" });
    delete process.env.GX_TESTING_DEFAULT_HOME;
    if (env.GX_TESTING_DEFAULT_HOME) process.env.GX_TESTING_DEFAULT_HOME = env.GX_TESTING_DEFAULT_HOME;
    try {
      f();
    } finally {
      for (const [k, v] of Object.entries(was))
        if (v === undefined) delete process.env[k];
        else process.env[k] = v;
    }
  };

  it("refuses a data.json naming the user's own server, said with both paths, and the sockets there", () =>
    as(testing, () => {
      assert.throws(() => dataFolder(copy), new RegExp(`${path.join(copy, "data.json")} names ${server}`));
      assert.throws(() => dataFolder(copy), /refused/); // (read again from what it kept: refused all the same)
      assert.throws(() => socketFor(path.join(copy, "lighthouse.db"), copy, testing), /refused/);
      assert.throws(
        () => socketFor("x.db", undefined, { ...testing, LIGHTHOUSE_DB_SOCKET: path.join(server, "run", "db.sock") }),
        /LIGHTHOUSE_DB_SOCKET/,
      );
    }));

  it("keeps it where not under tests, or meant", () => {
    as({ HOME: user }, () => assert.equal(dataFolder(copy), server));
    as({ ...testing, GX_TESTING_DEFAULT_HOME: "1" }, () => assert.equal(dataFolder(copy), server));
  });
});
