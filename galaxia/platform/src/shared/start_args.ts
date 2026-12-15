// `lighthouse start`'s own arguments, as the platform's command reads them (main.ts's `main`): its home, where it
// listens, what it does at its start, and what a test's platform is started with.
import { parseArgs } from "node:util";

/** The command's arguments read: an option it does not know is an error (strict). */
export function startArgs(argv: string[]) {
  return parseArgs({
    args: argv,
    options: {
      home: { type: "string" },
      host: { type: "string", default: "127.0.0.1" },
      port: { type: "string", default: "4200" },
      open: { type: "boolean", default: false },
      out: { type: "string" },
      routes: { type: "boolean" },
      build: { type: "boolean", default: true },
      "first-run": { type: "boolean", default: true },
      "live-updates": { type: "boolean", default: true },
      agents: { type: "string", default: "socket" },
      "clock-behind": { type: "string", default: "0" },
      "ready-file": { type: "string" },
      "watch-stdin": { type: "boolean" },
      "test-control": { type: "boolean" },
    },
    strict: true,
    allowNegative: true,
  }).values;
}
