// frontend/desktop/src/servers.ts: a window onto another machine's Lighthouse, known by its address in its folder.
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, test } from "node:test";
import { ownFolder } from "../src/platform.ts";
import { clientsRoot, clientWindows, galaxiaAt, serverWindowAt } from "../src/servers.ts";

const home = mkdtempSync(path.join(os.tmpdir(), "ag-desktop-servers-"));
after(() => rmSync(home, { recursive: true, force: true }));

function opened(machine: string, url: string | null): string {
  const folder = path.join(home, "windows", machine);
  mkdirSync(path.join(folder, "run"), { recursive: true });
  if (url) writeFileSync(path.join(folder, "run", "address.json"), JSON.stringify({ url, pid: 1 }));
  return folder;
}

describe("a window onto a server, by its address", () => {
  test("none open: nothing", () => {
    assert.equal(serverWindowAt(home, "http://127.0.0.1:53725/"), null);
  });

  test("the window whose origin it is, whatever its path", () => {
    const vm = opened("vm", "http://127.0.0.1:53725");
    opened("box", "http://127.0.0.1:53999");
    opened("off", null); // (its folder there, no window open)
    assert.deepEqual(serverWindowAt(home, "http://127.0.0.1:53725/?x=1"), {
      machine: "vm",
      folder: vm,
      origin: "http://127.0.0.1:53725",
    });
    assert.equal(serverWindowAt(home, "http://127.0.0.1:53999/")?.machine, "box");
  });

  test("any other address: not one", () => {
    assert.equal(serverWindowAt(home, "http://127.0.0.1:4200/"), null);
    assert.equal(serverWindowAt(home, "https://example.com/"), null);
    assert.equal(serverWindowAt(home, "not a url"), null);
  });
});

// (step 32.1) this machine's clients: each a folder of its own, marked, its window onto its server laid out as a home's
describe("this machine's clients, each a window onto its server", () => {
  const root = mkdtempSync(path.join(os.tmpdir(), "ag-desktop-clients-"));
  after(() => rmSync(root, { recursive: true, force: true }));

  function client(name: string, server: string | null, url: string | null): string {
    const folder = path.join(root, name, "windows", server || name);
    mkdirSync(path.join(folder, "run"), { recursive: true });
    if (server) writeFileSync(path.join(root, name, "client.json"), JSON.stringify({ server, as: "mac1" }));
    if (url) writeFileSync(path.join(folder, "run", "address.json"), JSON.stringify({ url, pid: 1 }));
    return folder;
  }

  test("where they live: GALAXIA_CLIENTS, else ~/.galaxia-clients where that is there, else ~/.lighthouse-clients", () => {
    assert.equal(clientsRoot({ GALAXIA_CLIENTS: root }), root);
    assert.equal(clientsRoot({ LIGHTHOUSE_CLIENTS: root }), root); // (its name since the rename to Lighthouse)
    // (HOME a folder of the test's own: what this machine's home holds is never read)
    const top = mkdtempSync(path.join(os.tmpdir(), "gx-own-"));
    try {
      assert.equal(clientsRoot({ HOME: top }), path.join(top, ".lighthouse-clients"));
      assert.equal(clientsRoot({ HOME: top, GALAXIA_CLIENTS: "~/c" }), path.join(top, "c"));
      mkdirSync(path.join(top, ".galaxia-clients"));
      assert.equal(clientsRoot({ HOME: top }), path.join(top, ".galaxia-clients"));
      assert.equal(ownFolder(".galaxia-clients", ".lighthouse-clients", top), path.join(top, ".galaxia-clients"));
    } finally {
      rmSync(top, { recursive: true, force: true });
    }
  });

  test("each whose window is open, by its server; a folder not marked, or with no window open, not one", () => {
    const vm = client("vm", "vm", "http://127.0.0.1:54001");
    client("off", "off", null);
    client("stray", null, "http://127.0.0.1:54002");
    assert.deepEqual(clientWindows(root), [{ machine: "vm", folder: vm, origin: "http://127.0.0.1:54001" }]);
    assert.deepEqual(clientWindows(path.join(root, "none")), []);
  });

  test("a link to a client's page is its window, as a home's window onto a server is", () => {
    assert.equal(serverWindowAt(home, "http://127.0.0.1:54001/x", root)?.machine, "vm");
    assert.equal(serverWindowAt(home, "http://127.0.0.1:54001/"), null, "(no clients looked at)");
    // (the home's own window onto a server still found first)
    assert.equal(serverWindowAt(home, "http://127.0.0.1:53725/", root)?.folder, path.join(home, "windows", "vm"));
  });
});

describe("(step 34) a Lighthouse page this machine serves, by its folder", () => {
  const at = (name: string) => path.join(home, "found", name);
  const said = (folder: string, url: string) => {
    mkdirSync(path.join(folder, "run"), { recursive: true });
    writeFileSync(path.join(folder, "run", "address.json"), JSON.stringify({ url, pid: 1 }));
  };

  test("a home's: its own address", () => {
    const h = at("home");
    mkdirSync(h, { recursive: true });
    writeFileSync(path.join(h, "galaxia.db"), "");
    said(h, "http://127.0.0.1:4934");
    assert.deepEqual(galaxiaAt(h), { machine: h, folder: h, origin: "http://127.0.0.1:4934" });
  });

  test("(step 42) an instance's: its own address, its data in its server's folder", () => {
    const h = at("instance");
    mkdirSync(h, { recursive: true });
    writeFileSync(path.join(h, "data.json"), JSON.stringify({ folder: at("instance-server") })); // (no galaxia.db here)
    said(h, "http://127.0.0.1:4935");
    assert.deepEqual(galaxiaAt(h), { machine: h, folder: h, origin: "http://127.0.0.1:4935" });
  });

  test("(step 42) a server's folder: no Lighthouse to open, its data alone", () => {
    const s = at("server");
    mkdirSync(path.join(s, "agents"), { recursive: true });
    for (const f of ["galaxia.db", "log.db", path.join("agents", "agents.db")]) writeFileSync(path.join(s, f), "");
    writeFileSync(path.join(s, "role.json"), JSON.stringify({ role: "server" }));
    said(s, "http://127.0.0.1:4936"); // (even an address there: no page of its own)
    assert.equal(galaxiaAt(s), null);
    writeFileSync(path.join(s, "role.json"), "{not json"); // (a role.json that says nothing: a home's folder as before)
    assert.deepEqual(galaxiaAt(s), { machine: s, folder: s, origin: "http://127.0.0.1:4936" });
  });

  test("a client's: its window's address", () => {
    const c = at("client");
    mkdirSync(c, { recursive: true });
    writeFileSync(path.join(c, "client.json"), JSON.stringify({ server: "gcpt", as: "mac" }));
    said(path.join(c, "windows", "gcpt"), "http://127.0.0.1:58698");
    assert.deepEqual(galaxiaAt(c), {
      machine: "gcpt",
      folder: path.join(c, "windows", "gcpt"),
      origin: "http://127.0.0.1:58698",
    });
  });

  test("refused: no Lighthouse there, no page now, or a page not this machine's", () => {
    const plain = at("plain");
    said(plain, "http://127.0.0.1:5000"); // (an address, but no home or client)
    assert.equal(galaxiaAt(plain), null);
    const off = at("off");
    mkdirSync(off, { recursive: true });
    writeFileSync(path.join(off, "galaxia.db"), ""); // (a home serving no page now)
    assert.equal(galaxiaAt(off), null);
    const far = at("far");
    mkdirSync(far, { recursive: true });
    writeFileSync(path.join(far, "log.db"), "");
    said(far, "http://10.0.0.5:4200"); // (a page elsewhere)
    assert.equal(galaxiaAt(far), null);
    const sly = at("sly");
    mkdirSync(sly, { recursive: true });
    writeFileSync(path.join(sly, "galaxia.db"), "");
    said(sly, "https://example.com"); // (not a page here at all)
    assert.equal(galaxiaAt(sly), null);
    assert.equal(galaxiaAt(at("none")), null);
  });
});
