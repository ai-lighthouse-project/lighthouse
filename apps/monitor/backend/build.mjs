// The Monitor's backend built as a TypeScript app's is (frontend/packages/app's README; tests/apps/memo's build.mjs):
// src/main.ts and all it imports -- @lighthouse/app, @lighthouse/turns and any other dependency -- bundled into one ES module for Node,
// dist/backend.mjs, which its manifest's command runs (`node backend/dist/backend.mjs`, in apps/monitor). Node's own
// modules stay imports. Run by the front end's build with the page's (build.mjs at the repository's root: `lighthouse
// start` in a checkout, a wheel's build) and by the tests (tests/node_apps.py, scripts/e2e.mjs). Written whole or
// not at all (a file beside it, renamed), so a backend started meanwhile reads the one before.
import fs from "node:fs";
import path from "node:path";
import { rolldown } from "rolldown";

const HERE = import.meta.dirname;
const OUT = path.join(HERE, "dist", "backend.mjs");
const bundle = await rolldown({
  input: path.join(HERE, "src", "main.ts"),
  platform: "node",
  treeshake: true,
  logLevel: "warn",
});
const { output } = await bundle.generate({ format: "esm" });
await bundle.close();
fs.mkdirSync(path.dirname(OUT), { recursive: true });
const part = `${OUT}.${process.pid}.part`;
fs.writeFileSync(part, output[0].code);
fs.renameSync(part, OUT);
console.log(`built ${OUT}`);
