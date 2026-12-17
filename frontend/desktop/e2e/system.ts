// The platform's system tier, called as its page calls it -- on the page's own connection, by the harness's
// lighthouse/testing/system.py -- for what no route of the platform answers (DESIGN.md, "Step 15", choice 6):
// here, an app started with an agent of its own (apps.start).
import { execFileSync } from "node:child_process";

/** `call` with `args` asked of the platform at `port`, through `python` (the harness's, run in `cwd` with `env`): its
 * value. Throws, with what the platform said, where it is refused. */
export function systemCall(
  python: string,
  cwd: string,
  env: NodeJS.ProcessEnv,
  port: number,
  call: string,
  args: object,
): Record<string, unknown> {
  const out = execFileSync(
    python,
    ["-m", "lighthouse.testing.system", "--port", String(port), call, JSON.stringify(args)],
    { cwd, env, encoding: "utf8" },
  );
  return JSON.parse(out) as Record<string, unknown>;
}
