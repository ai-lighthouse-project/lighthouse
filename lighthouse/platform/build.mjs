// The platform built as Chat's backend is (apps/chat/backend/build.mjs): src/main.ts and all it imports -- its parts,
// @lighthouse/protocol, `ws`, utils/rpc's client.ts -- bundled into one ES module for Node, dist/platform.mjs, which the
// home's web service runs (`node lighthouse/platform/dist/platform.mjs --home H ...`: lighthouse/cli/supervised.py's
// TS_PLATFORM; the harness's LIGHTHOUSE_TEST_SERVER). Node's own modules stay imports. Run by the front end's build with
// the page's (build.mjs at the repository's root) and by `pnpm --filter @lighthouse/platform build`. Written whole or not
// at all (a file beside it, renamed), so a platform started meanwhile reads the one before.
import fs from "node:fs";
import path from "node:path";
import { rolldown } from "rolldown";

const HERE = import.meta.dirname;
const OUT = path.join(HERE, "dist", "platform.mjs");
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
