// A FOLDER ON ANOTHER MACHINE (32.3d1, 32.4c; DESIGN.md "Step 32"): where an agent started on a client works, and
// where an app with a panel that works in a folder (its manifest asks `docs`, or its instances are "per-folder")
// opened there works -- the user's "same as an agent" (2026-12-07).
//
//   lastPartOn(cwd)                  a folder here by its last part under the home there: `~/<name>`
//   folderThere(machines, m, folder) that folder resolved and made on machine m, by a job of its supervisor's there:
//                                    {folder: its real path there, made: whether it was made now}; AppError (409)
//                                    saying why where it can't be -- never opened with no folder
import { randomBytes } from "node:crypto";
import { AppError } from "../interfaces/dispatch.ts";
import type { MachinesOffered } from "../interfaces/machines.ts";

/** How long making a folder there may take, in seconds. */
export const MAKE_WAIT = 30;

/** On another machine, a folder here by its last part under the home there: `~/<name>`. */
export const lastPartOn = (cwd: string): string => {
  const name = cwd.replace(/\/+$/, "").split("/").pop() || "";
  return name ? `~/${name}` : "~";
};

/** What the job runs there ($1: the folder as named): `~` its user's home -- from the user database, for a job's
 * environment is its spec's alone and has no HOME -- the folder made where it is not, its real path said after a
 * line saying whether it was made ("made" / "had"). */
const MAKE = `h=$(eval "echo ~$(id -un)")
case "$h" in /?*) ;; *) echo "no home folder found for $(id -un)" >&2; exit 6;; esac
case "$1" in "~") d="$h";; "~/"*) d="$h/\${1#\\~/}";; /*) d="$1";; *) echo "not a full path: $1" >&2; exit 4;; esac
if [ -d "$d" ]; then m=had; else mkdir -p -- "$d" || exit 5; m=made; fi
cd -- "$d" && echo "$m" && pwd -P`;

/** Folder `folder` (a full path there, `~` allowed) resolved and made on machine `machine` (module doc). */
export async function folderThere(
  machines: MachinesOffered | null | undefined,
  machine: string,
  folder: string,
): Promise<{ folder: string; made: boolean }> {
  const why = machines ? machines.unreachable(machine) : "this platform reaches no machines";
  const sup = machines?.supervisor(machine);
  if (why !== null || !sup?.output) throw new AppError(`${folder} not made on ${machine}: ${why ?? "no way to"}`, 409);
  const name = `folder-${randomBytes(6).toString("hex")}`;
  await sup.start({
    name,
    argv: ["/bin/sh", "-c", MAKE, "lighthouse-folder", folder],
    env: { PATH: "/usr/local/bin:/usr/bin:/bin" },
    cwd: "/",
    output: "ring",
    restart: "never",
  });
  try {
    const code = await sup.wait(name, MAKE_WAIT);
    const said = (await sup.output(name)).toString("utf8").trim().split("\n");
    const real = said.pop() || "";
    const how = said.pop() || "";
    if (code !== 0 || !real.startsWith("/") || !["made", "had"].includes(how))
      throw new AppError(
        `${folder} not made on ${machine}: ${code === null ? `no answer in ${MAKE_WAIT} s` : [...said, how, real].join(" ").trim() || `exit ${code}`}`,
        409,
      );
    return { folder: real, made: how === "made" };
  } finally {
    await sup.stop(name).catch(() => undefined);
    await sup.collect(name).catch(() => null);
  }
}
