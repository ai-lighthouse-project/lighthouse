// Memo's backend built as a TypeScript app's is: src/main.ts and all it imports -- @lighthouse/app, and any other
// dependency -- bundled into one ES module for Node, dist/backend.mjs, which its manifest's command runs (`node
// dist/backend.mjs`). Node's own modules stay imports. Installing the app then installs nothing: its folder is all.
// Written whole or not at all (a file beside it, renamed), so a backend started meanwhile reads the one before.
import fs from "node:fs";
import path from "node:path";
import { rolldown } from "rolldown";

const HERE = import.meta.dirname;
const OUT = path.join(HERE, "dist", "backend.mjs");
const bundle = await rolldown({ input: path.join(HERE, "src", "main.ts"), platform: "node", treeshake: true, logLevel: "warn" });
const { output } = await bundle.generate({ format: "esm" });
await bundle.close();
fs.mkdirSync(path.dirname(OUT), { recursive: true });
const part = `${OUT}.${process.pid}.part`;
fs.writeFileSync(part, output[0].code);
fs.renameSync(part, OUT);
console.log(`built ${OUT}`);
