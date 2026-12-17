// Lighthouse's Python, as the platform runs Python (DESIGN.md, step 15, choice 9): a Python app's environment made by the
// Python SDK's command (installer/: `python -m lighthouse_app.environment make FOLDER`), an app's backend on Lighthouse's
// Python (apps/). Which Python: the one the web service's declaration names (lighthouse/cli/supervised.py's PYTHON_ENV:
// the Python `lighthouse start` runs on), else python3 on PATH -- with this Lighthouse's lighthouse_app first on its path (in a
// checkout, lighthouse/sdk: built.ts's `sdk`, what the Python server's apps/process.py's `library_root` is; a
// wheel has it installed beside Lighthouse, nothing added), and nothing of a virtual environment or an app's own.
export const PYTHON_ENV = "LIGHTHOUSE_PLATFORM_PYTHON";

/** Lighthouse's Python (module doc). */
export function lighthousePython(env: NodeJS.ProcessEnv = process.env): string {
  return env[PYTHON_ENV] || "python3";
}

/** The environment a Python of Lighthouse's is run in: `env` less what would point it elsewhere (PYTHONHOME,
 * VIRTUAL_ENV, an app's own name), this Lighthouse's lighthouse_app (`sdk`) first on PYTHONPATH. */
export function pythonEnv(sdk: string | null, env: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  const out: NodeJS.ProcessEnv = { ...env };
  for (const k of ["PYTHONHOME", "VIRTUAL_ENV", "LIGHTHOUSE_APP"]) delete out[k];
  if (sdk) out.PYTHONPATH = [sdk, ...(env.PYTHONPATH || "").split(":").filter((p) => p && p !== sdk)].join(":");
  return out;
}
