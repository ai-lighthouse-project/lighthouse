// connections/http/app_ports.ts's moves (github issue 1: the relay's, an app whose port is taken where the browser is):
// two asked for at once made one after the other -- the second finds no app at the port the first moved it from, so
// one app never gets two listeners; a new port that is not kept (the file not written) closed again, the app where it
// was; a move after it, of the port it left, nothing.
import assert from "node:assert/strict";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { Ports } from "../src/connections/http/app_ports.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxp-"));
const made: net.Server[] = [];
/** A server a move listens with, each kept to look at. */
const serve = () => {
  const s = net.createServer((c) => c.destroy());
  made.push(s);
  return s;
};
const listening = () => made.filter((s) => s.listening).map((s) => (s.address() as net.AddressInfo).port);

after(() => {
  for (const s of made) s.close();
  fs.rmSync(tmp, { recursive: true, force: true });
});

describe("an app's port moved", () => {
  it("once when asked twice at once: the second finds the app gone from that port, no second listener", async () => {
    const ports = new Ports(path.join(tmp, "a", "app_ports.json"));
    await ports.listen(["a"], serve);
    const old = ports.ports.get("a") as number;
    const got = await Promise.all([ports.move(old, serve), ports.move(old, serve, [old + 1])]);
    const now = ports.ports.get("a") as number;
    assert.deepEqual(got, [now, null]);
    assert.notEqual(now, old);
    assert.deepEqual(listening(), [now]); // (the old one closed; none for nothing)
    assert.equal(ports.nameAt(now), "a");
    assert.equal(ports.nameAt(old), null);
    assert.deepEqual(ports.kept(), { a: now });
    assert.equal(await ports.move(old, serve), null); // (that port is no app's now)
  });

  it("not where its new port can't be kept: that listener closed, the app where it was, the failure said", async () => {
    for (const s of made) s.close();
    made.length = 0;
    const ports = new Ports(path.join(tmp, "b", "app_ports.json"));
    await ports.listen(["b"], serve);
    const old = ports.ports.get("b") as number;
    fs.writeFileSync(path.join(tmp, "not-a-folder"), "");
    (ports as { file: string }).file = path.join(tmp, "not-a-folder", "app_ports.json"); // (its folder a file)
    await assert.rejects(ports.move(old, serve));
    assert.equal(made.length, 2);
    assert.deepEqual(listening(), [old]);
    assert.equal(ports.ports.get("b"), old);
    assert.equal(ports.nameAt(old), "b");
    (ports as { file: string }).file = path.join(tmp, "b", "app_ports.json");
    const now = await ports.move(old, serve); // (moves go on after one failed)
    assert.equal(ports.ports.get("b"), now);
    assert.deepEqual(listening(), [now]);
  });
});
