import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { draftUploadPrefix, stageDraftImages, storeDraftImages } from "../src/agents/draft_images.ts";
import { saveUpload } from "../src/agents/uploads.ts";

const tag = (name: string): string => "[Image: " + name + "]";
const bytes = Buffer.from([137, 80, 78, 71]);

test("only the current draft's managed references move, in the order of the message", async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "gxdraft-images-"));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const origin = path.join(root, "origin (+ images)");
  const first = path.join(root, "first");
  const second = path.join(root, "second");
  const one = saveUpload(origin, "image/png", bytes, draftUploadPrefix("t1")).path;
  const two = saveUpload(origin, "image/gif", Buffer.from("GIF8"), draftUploadPrefix("t1")).path;
  const other = saveUpload(origin, "image/png", bytes, draftUploadPrefix("t2")).path;
  const arbitrary = path.join(origin, "private.png");
  fs.writeFileSync(arbitrary, "private");
  const text = [tag(arbitrary), tag(two), tag(other), tag(one), tag(two)].join(" ");

  let stored: string[] = [];
  const staged = (folder: string) =>
    stageDraftImages(origin, "t1", text, async (images) => {
      assert.deepEqual(
        images.map(({ type }) => type),
        ["image/gif", "image/png"],
      );
      const result = storeDraftImages(folder, { gatherer: "demo", images });
      stored = result.paths;
      return result;
    });

  const sent = await staged(first);
  assert.equal(sent.text, [tag(arbitrary), tag(stored[0]), tag(other), tag(stored[1]), tag(stored[0])].join(" "));
  assert.equal(fs.readFileSync(stored[0], "utf8"), "GIF8");
  assert.deepEqual(fs.readFileSync(stored[1]), bytes);
  const saved = [...stored];
  assert.deepEqual(await staged(first), sent);
  assert.deepEqual(stored, saved);
  const switched = await staged(second);
  assert.ok(stored.every((file) => path.dirname(file) === second));
  assert.ok(saved.every((file) => !switched.text.includes(file)));
  assert.deepEqual(fs.readFileSync(one), bytes);
});

test("invalid or missing draft uploads fail before sending any image data", async (t) => {
  const origin = fs.mkdtempSync(path.join(os.tmpdir(), "gxdraft-images-"));
  t.after(() => fs.rmSync(origin, { recursive: true, force: true }));
  const original = saveUpload(origin, "image/png", bytes, draftUploadPrefix("t1")).path;
  const linked = saveUpload(origin, "image/png", bytes, draftUploadPrefix("t1")).path;
  fs.unlinkSync(linked);
  fs.symlinkSync(original, linked);
  const unexpected = () => assert.fail("the peer was called");
  await assert.rejects(stageDraftImages(origin, "t1", tag(linked), unexpected), /unavailable/);
  fs.unlinkSync(linked);
  await assert.rejects(stageDraftImages(origin, "t1", tag(linked), unexpected), /unavailable/);
  await assert.rejects(stageDraftImages(origin, "../t1", tag(original), unexpected), /Invalid Launcher draft/);
  assert.deepEqual(await stageDraftImages(origin, "t2", tag(original), unexpected), { text: tag(original) });
  await assert.rejects(
    stageDraftImages(origin, "t1", tag(original), async () => null),
    /didn't confirm/,
  );
});

test("the destination rejects invalid bundles before writing anything", (t) => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "gxdraft-images-"));
  t.after(() => fs.rmSync(folder, { recursive: true, force: true }));
  assert.throws(
    () =>
      storeDraftImages(folder, {
        images: [
          { type: "image/png", data: "iVBORw==" },
          { type: "image/svg+xml", data: "eA==" },
        ],
      }),
    /Invalid attached image/,
  );
  assert.throws(
    () => storeDraftImages(folder, { images: [{ type: "image/png", data: "%zzz" }] }),
    /Invalid attached image bytes/,
  );
  assert.deepEqual(fs.readdirSync(folder), []);
});
