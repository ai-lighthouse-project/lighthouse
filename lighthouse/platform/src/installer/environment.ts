// An app's own Python environment, made as it is installed (DESIGN.md, step 15, choice 9): by the Python SDK's command
// -- `python -P -m lighthouse_app.environment make FOLDER --if-needed`, on Lighthouse's Python with this Lighthouse's
// lighthouse_app first on its path (shared/app_python.ts), a job of the home's supervisor (`jobs`:
// connections/services/jobs.ts; a platform under none makes none, saying so) -- as the Python installer makes it
// (application_layer/installer/venvs.py, the same code in its own process): for an app with dependencies (its
// requirements.txt, or its pyproject.toml's), at <its folder>/.venv, lighthouse_app installed in it first, its
// dependencies after; for one with none, nothing -- and no Python started either (`needsOne`, the SDK's `dependencies`
// rule read here: an app with none is installed at once, as the Python installer installs it, not found half there
// while a Python starts). pip's failure is the command's: its words on stderr, said to the user as why the app wasn't
// installed.
//
//   makeEnvironment(o)(folder)   the command run for `folder`, if it needs one (an Error, its words, when it fails)
//   needsOne(folder)             whether the app has dependencies: its requirements.txt's requirements (comments and
//                                blank lines aside), else its pyproject.toml's [project] dependencies
//   ownPython(folder)            the Python of the app's own environment, if it has one (lighthouse_app.environment's
//                                `python`)
import fs from "node:fs";
import path from "node:path";
import { parse as parseToml } from "smol-toml";
import type { Jobs } from "../interfaces/services.ts";
import { lighthousePython, pythonEnv } from "../shared/app_python.ts";
import { VENV } from "./installing.ts";

export const REQUIREMENTS = "requirements.txt";

/** Whether the app in `folder` has dependencies (lighthouse_app.environment's `dependencies`, not empty). */
export function needsOne(folder: string): boolean {
  const req = path.join(folder, REQUIREMENTS);
  if (isFile(req))
    return fs
      .readFileSync(req, "utf8")
      .split(/\r\n|\r|\n/)
      .some((ln) => ln.split("#")[0].trim() !== "");
  try {
    const project = (parseToml(fs.readFileSync(path.join(folder, "pyproject.toml"), "utf8")) as Record<string, unknown>)
      .project;
    if (!project || typeof project !== "object" || Array.isArray(project)) return false; // (tomllib's .get: none)
    const deps = (project as Record<string, unknown>).dependencies;
    const each: unknown[] = Array.isArray(deps)
      ? deps
      : typeof deps === "string"
        ? [...deps]
        : deps && typeof deps === "object"
          ? Object.keys(deps)
          : [];
    return each.some((d) => typeof d === "string" && d.trim() !== "");
  } catch {
    return false;
  }
}

function isFile(p: string): boolean {
  try {
    return fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

/** seconds the command may take: pip's PIP_WAIT (900), and the environment's making and the library's wheels */
export const MAKE_WAIT = 960;

/** The SDK's command, run for an app's folder (module doc). */
export function makeEnvironment(o: {
  sdk: string | null;
  jobs: Jobs;
  env?: NodeJS.ProcessEnv;
  python?: string;
}): (folder: string) => Promise<void> {
  return async (folder) => {
    if (!needsOne(folder)) return;
    const env = o.env ?? process.env;
    const python = o.python ?? lighthousePython(env);
    let got;
    try {
      got = await o.jobs.run([python, "-P", "-m", "lighthouse_app.environment", "make", folder, "--if-needed"], {
        wait: MAKE_WAIT,
        env: pythonEnv(o.sdk, env),
        cwd: folder,
      });
    } catch (err) {
      throw new Error(`Lighthouse's Python (${python}) couldn't make its environment: ${(err as Error).message}`, {
        cause: err,
      });
    }
    if (got.timedOut) throw new Error(`its environment took over ${MAKE_WAIT} s`);
    if (got.code !== 0) {
      const said = got.stderr
        .split(/\r?\n/)
        .map((l) => l.trim())
        .filter((l) => l);
      throw new Error(said.length ? said[said.length - 1] : `exit status ${got.code}`);
    }
  };
}

/** The interpreter of the app's own environment, if it has one. */
export function ownPython(folder: string): string | null {
  for (const rel of [
    ["bin", "python"],
    ["Scripts", "python.exe"],
  ]) {
    const p = path.join(folder, VENV, ...rel);
    try {
      if (fs.statSync(p).isFile()) return p;
    } catch {
      // (none there)
    }
  }
  return null;
}
