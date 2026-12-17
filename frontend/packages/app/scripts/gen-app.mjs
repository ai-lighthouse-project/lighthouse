// What the Node SDK for an app's backend (@lighthouse/app) takes from the `lighthouse` object's definition -- the interface's
// data, lighthouse/platform/protocols/definition.json, read as it is (no Python run), as the panel
// kit's gen-kit.mjs reads it -- so a backend in TypeScript has each call typed, with its doc, as lighthouse_app's calls.py
// and system.py type a Python one's:
//
//   frontend/packages/app/src/calls.gen.ts    the calls of the bound object (`lighthouse.at(instance)`: every call made from
//                                             the backend's side, `where` both or backend), of the unbound object (those
//                                             the definition marks `unbound`: the app's own), and of the system tier
//                                             (system.at(here)), part by part, as interfaces; and UNBOUND, their names
//
//   pnpm gen:app      write it
//   pnpm check:app    it as it would be written compared with the one there: different, an error (CI's check)
//
// The names are the panel's: camelCase where the definition has snake_case (`docs.clear_zone` is `docs.clearZone`). A
// call's required parameters are its arguments, in the definition's order; its optional ones, by name, an object after
// them; a call answered by a stream returns a LighthouseStream (a function as its last argument: each item's).
import fs from "node:fs";
import path from "node:path";
import * as prettier from "prettier";

const ROOT = path.resolve(import.meta.dirname, "../../../..");
const OUT = path.resolve(import.meta.dirname, "../src/calls.gen.ts");
/** The interface's definition, as data: its format is definition.schema.json beside it. */
const SOURCE = path.join(ROOT, "lighthouse/platform/protocols/definition.json");

const camel = (s) => s.replace(/_([a-z])/g, (_, c) => c.toUpperCase());
const pascal = (s) => camel(s).replace(/^./, (c) => c.toUpperCase());

/** A definition's type as TypeScript has it. */
const ts = (type) =>
  ({
    string: "string",
    integer: "number",
    number: "number",
    boolean: "boolean",
    object: "JSONObject",
    array: "unknown[]",
    bytes: "Uint8Array",
    null: "void",
  })[type] || "unknown";

/** A parameter's name in the SDK where the definition (and the wire) names it otherwise: `agent` for `channel`
 * (@lighthouse/protocol's args.ts SDK_NAMES, which takes `channel` too). */
const SDK_NAMES = { channel: "agent" };
const sdk = (p) => SDK_NAMES[p] ?? p;
/** An option renamed: its name before too, marked deprecated (taken until the release that drops it). */
const was = (p) =>
  SDK_NAMES[p] ? `; /** @deprecated the agent, as it was named before: use \`${SDK_NAMES[p]}\` */ ${p}?: string` : "";

/** One call's member: its doc, then its signature (a stream's twice: with its options, and with its function alone). */
function signature(name, c) {
  const params = Object.keys(c.params);
  const typeOf = (p) => c.params[p] ?? c.params[`${p}?`];
  const required = params.filter((p) => !p.endsWith("?"));
  const optional = params.filter((p) => p.endsWith("?")).map((p) => p.slice(0, -1));
  const args = required.map((p) => `${sdk(p)}: ${ts(typeOf(p))}`);
  const opts = optional.length
    ? `{ ${optional.map((p) => `${sdk(p)}?: ${ts(typeOf(p))}${was(p)}`).join("; ")} }`
    : null;
  const what = camel(name.split(".")[1]);
  const said = [c.doc, c.capability ? `(capability \`${c.capability}\`)` : ""].filter(Boolean).join(" ");
  const doc = said ? `/** ${said.replace(/\*\//g, "*\\/")} */\n` : "";
  if (!c.stream)
    return `${doc}${what}(${[...args, ...(opts ? [`options?: ${opts}`] : [])].join(", ")}): Promise<${ts(c.returns)}>;`;
  const item = ts(c.returns) === "void" ? "unknown" : ts(c.returns);
  const each = `each?: (item: ${item}) => void`;
  const out = [
    `${doc}${what}(${[...args, ...(opts ? [`options?: ${opts}`] : []), each].join(", ")}): LighthouseStream<${item}>;`,
  ];
  if (opts) out.push(`${what}(${[...args, `each: (item: ${item}) => void`].join(", ")}): LighthouseStream<${item}>;`);
  return out.join("\n");
}

/** Each part's interface, `prefix<Part>`, of `calls`; and the object's interface, `object`, of every part. */
function parts(prefix, object, calls, what) {
  const byPart = {};
  for (const [name, c] of Object.entries(calls)) (byPart[name.split(".")[0]] ||= []).push(signature(name, c));
  const names = Object.keys(byPart).sort();
  const each = names.map(
    (part) =>
      `/** ${what}: \`${part}.*\`. */\nexport interface ${prefix}${pascal(part)} {\n${byPart[part].map((m) => m.replace(/^/gm, "  ")).join("\n")}\n}`,
  );
  const whole = `/** ${what}, part by part. */\nexport interface ${object} {\n${names
    .map((part) => `  readonly ${part}: ${prefix}${pascal(part)};`)
    .join("\n")}\n}`;
  return [...each, whole].join("\n\n");
}

export async function generated() {
  const def = JSON.parse(fs.readFileSync(SOURCE, "utf8"));
  const backend = Object.fromEntries(Object.entries(def.calls).filter(([, c]) => c.where !== "panel"));
  const unbound = Object.fromEntries(Object.entries(backend).filter(([, c]) => c.unbound));
  const system = Object.fromEntries(Object.entries(def.system).filter(([, c]) => c.where !== "panel"));
  const body = `// The \`lighthouse\` object's calls as an app's backend in TypeScript makes them (@lighthouse/app), generated from the
// interface's definition (lighthouse/platform/protocols/definition.json) by
// frontend/packages/app/scripts/gen-app.mjs: \`pnpm gen:app\` writes it again, and \`pnpm check:app\` fails when it is
// stale. Not edited by hand.
//
// A call's required parameters are its arguments, in order; its optional ones an object after them, by name; one
// answered by a stream returns a LighthouseStream. Its failure rejects with a LighthouseError of its kind (errors.ts).
import type { LighthouseStream } from "@lighthouse/protocol";

export type JSONObject = Record<string, unknown>;

/** Protocol ${def.protocol}: within a major version only additions. */
export const PROTOCOL = ${JSON.stringify(def.protocol)};
/** The media type of a stream of frames (a request answered with Response.stream). */
export const FRAMES = ${JSON.stringify(def.frames)};
/** The calls of the unbound object: the app's own, not one instance's. */
export const UNBOUND: readonly string[] = ${JSON.stringify(Object.keys(unbound))};

${parts("Here", "HereCalls", backend, "The calls bound to one instance (`lighthouse.at(instance)`)")}

${parts("Lighthouse", "LighthouseCalls", unbound, "The app's own calls, bound to no instance (`lighthouse`)")}

${parts("System", "SystemCalls", system, "The system tier's calls (`system.at(here)`), Lighthouse's own apps' alone")}
`;
  const options = { ...(await prettier.resolveConfig(OUT)), filepath: OUT, printWidth: 120 };
  return [[OUT, await prettier.format(body, options)]];
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const files = await generated();
  if (process.argv.includes("--check")) {
    const stale = files.filter(([f, text]) => !fs.existsSync(f) || fs.readFileSync(f, "utf8") !== text);
    for (const [f] of stale)
      console.error(
        `${path.relative(process.cwd(), f)} is not what the interface's definition makes: run \`pnpm gen:app\``,
      );
    if (stale.length) process.exit(1);
  } else {
    for (const [f, text] of files) fs.writeFileSync(f, text);
  }
}
