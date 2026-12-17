// The interface's data the protocol's readers read -- lighthouse/platform/protocols/'s
// manifest.schema.json (app.toml's format: what manifest.ts's tables are made of, and schedules.ts's keys),
// capabilities.json (what an app may ask, in the user's words) and contributions.json (Lighthouse's contribution points),
// read here as they are (no Python run) -- into src/interface.gen.ts, as kit's scripts/gen-kit.mjs writes the
// definition's into src/definition.gen.ts: the package imports nothing from outside itself, and runs in a browser too.
//
//   pnpm gen:interface      write it
//   pnpm check:interface    it as it would be written compared with the one there: different, an error (its test,
//                           src/interface.test.ts, also fails when its data is not the interface's)
import fs from "node:fs";
import path from "node:path";
import * as prettier from "prettier";

const ROOT = path.resolve(import.meta.dirname, "../../../..");
const DATA = path.join(ROOT, "lighthouse/platform/protocols");
export const OUT = path.resolve(import.meta.dirname, "../src/interface.gen.ts");

/** Each file of the interface's data written, by the name it is exported as, with what it is. */
const FILES = [
  ["MANIFEST_SCHEMA", "manifest.schema.json", "app.toml's format, as JSON Schema"],
  [
    "CAPABILITIES_DATA",
    "capabilities.json",
    "what an app may ask in its manifest's [capabilities], each as the user is told it",
  ],
  [
    "CONTRIBUTIONS_DATA",
    "contributions.json",
    "(1.4) Lighthouse's contribution points: each one's target and the facts a `when` there tests",
  ],
];

/** src/interface.gen.ts, as it is written. */
export async function generated() {
  const parts = FILES.map(([name, file, what]) => {
    const data = JSON.parse(fs.readFileSync(path.join(DATA, file), "utf8"));
    return `/** data/${file}: ${what}. */\nexport const ${name} = ${JSON.stringify(data)} as const;\n`;
  });
  const body = `// The interface's data (lighthouse/platform/protocols/) the protocol's readers read: the manifest's
// (manifest.ts), its schedules' (schedules.ts) and the contribution points' (contributions.ts) -- generated from it by
// frontend/packages/protocol/scripts/gen-interface.mjs: \`pnpm gen:interface\` writes it again, and \`pnpm
// check:interface\` fails when it is stale (as interface.test.ts does). Not edited by hand.

${parts.join("\n")}`;
  const options = { ...(await prettier.resolveConfig(OUT)), filepath: OUT };
  return prettier.format(body, options);
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const text = await generated();
  if (process.argv.includes("--check")) {
    if (!fs.existsSync(OUT) || fs.readFileSync(OUT, "utf8") !== text) {
      console.error(
        `${path.relative(process.cwd(), OUT)} is not what the interface's data makes: run \`pnpm gen:interface\``,
      );
      process.exit(1);
    }
  } else {
    fs.writeFileSync(OUT, text);
  }
}
