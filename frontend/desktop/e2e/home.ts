import { execFileSync } from "node:child_process";

/** Configure a scratch home that the desktop tests serve with --as-is. It uses the same harnesses as the browser
 * tests, and its context model cannot run a real CLI. */
export function configureHome(python: string, cwd: string, env: NodeJS.ProcessEnv, home: string, headless = false) {
  execFileSync(
    python,
    [
      "-c",
      [
        "from lighthouse.agents.context.building import home, set_table_keys",
        "from lighthouse.testing.home import NO_MODEL_CLI, set_harnesses",
        "h = home(); h.ensure()",
        "set_table_keys(h.config_path, 'context.model', dict(model='claude-code/haiku', claude_command=NO_MODEL_CLI, codex_command=NO_MODEL_CLI))",
        "set_harnesses(h.config_path)",
        ...(headless ? ["set_table_keys(h.config_path, 'platform', {'chat': 'headless'})"] : []),
      ].join("\n"),
    ],
    { cwd, env: { ...env, LIGHTHOUSE_HOME: home, GX_TESTING: "1" } },
  );
}
