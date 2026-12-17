// (step 28, C4b) A connected app's panel's files as @lighthouse/app answers `panel_file` (dial.ts's panelFile): its entry
// at `/`, a file of its panel's folder with its type -- and nothing outside that folder: no `..`, no absolute path, no
// link out; as lighthouse_app's dial.panel_file does.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, describe, it } from "node:test";
import { panelFile } from "./dial.ts";

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(os.tmpdir()), "gxpf-"));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
fs.mkdirSync(path.join(tmp, "panel", "dist", "assets"), { recursive: true });
fs.writeFileSync(path.join(tmp, "panel", "dist", "index.html"), "<p>memo</p>");
fs.writeFileSync(path.join(tmp, "panel", "dist", "assets", "a.js"), "1");
fs.writeFileSync(path.join(tmp, "secret"), "not the panel's");
fs.symlinkSync(path.join(tmp, "secret"), path.join(tmp, "panel", "dist", "out"));
const data = { name: "memo", panel: { entry: "panel/dist/index.html" } };
const said = (p: string) => {
  const got = panelFile(tmp, data, p);
  return [got.status, got.headers["Content-Type"], new TextDecoder().decode(got.body)];
};

describe("a connected app's panel's files (panel_file)", () => {
  it("its entry at /, a file of its panel's folder with its type", () => {
    assert.deepEqual(said("/"), [200, "text/html; charset=utf-8", "<p>memo</p>"]);
    assert.deepEqual(said("/assets/a.js"), [200, "text/javascript; charset=utf-8", "1"]);
    assert.deepEqual(said("/assets/../index.html"), [200, "text/html; charset=utf-8", "<p>memo</p>"]);
  });

  it("nothing outside its panel's folder: no .., no absolute path, no link out", () => {
    for (const p of ["/../../secret", "/../../app.toml", `/${tmp}/secret`, "//etc/passwd", "\\..\\..\\secret", "/out"])
      assert.equal(said(p)[0], 404, p);
    assert.equal(said("/assets")[0], 404); // (a folder)
  });

  it("no panel: 404", () => {
    assert.equal(panelFile(tmp, { name: "memo" }, "/").status, 404);
  });
});
