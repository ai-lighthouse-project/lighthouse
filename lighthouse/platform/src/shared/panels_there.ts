// WHERE AN APP WITH A PANEL RUNS (32.4a, DESIGN.md "Step 32"): only where Lighthouse's platform runs -- this server, or a
// full client whose window onto it runs -- never a backend-only client. Asked by apps/' hosted.ts (a backend's start on
// a machine) and installer/'s `place` (never copied where it can't run), so shared by both.
import { randomBytes } from "node:crypto";
import { LOCAL } from "../interfaces/machines.ts";
import type { SupervisorCalls } from "../interfaces/services.ts";

/** How long a look on a machine (a job of its supervisor's there) may take, in seconds. */
export const LOOK_WAIT = 30;

/** (32.4a, DESIGN.md "Step 32") Why app `app` can't run on machine `machine`, in words for a refusal, or null: it can.
 * An app with a panel runs only where Lighthouse's platform runs -- this server, or a full client (one that joined it:
 * machines.list's `client`) whose window onto this server runs (an app's panel is served from its machine's window:
 * 32.4b) -- never on a backend-only client, which runs panel-less apps (the executor) and agents' commands. */
export async function panelRefusal(
  app: { label: string; panel?: unknown },
  machine: string,
  at: { client?: boolean; there: string; sup: SupervisorCalls },
): Promise<string | null> {
  if (!app.panel || machine === LOCAL) return null;
  const instead = `open ${app.label} on this server, or on a full client with a window`;
  if (!at.client)
    return (
      `${app.label} has a panel, and ${machine} is a backend-only client: it runs panel-less apps and commands. ` +
      `Instead, ${instead} (a machine that joined this server with \`lighthouse client connect\`)`
    );
  if (!(await windowThere(at.sup, at.there)))
    return (
      `${app.label} has a panel, and ${machine} is a client with no window onto this server (connected with ` +
      `--no-window, or its window stopped): an app's panel is served from its machine's window. Instead, connect ` +
      `${machine} with a window (\`lighthouse client connect\` there), or ${instead}`
    );
  return null;
}

/** Whether a client's window onto this server runs: its address said there -- run/address.json in its window's folder,
 * the parent of the node folder `there` (core/machines/client.py's `page_of`) -- looked for by a job of its own there,
 * as apps/backends/on_machine.ts's `placedThere` looks. Not in time, or the job not started: an error, as the machine's. */
export async function windowThere(sup: SupervisorCalls, there: string): Promise<boolean> {
  const window = there.replace(/\/+$/, "").replace(/\/[^/]*$/, "");
  const job = `window-${randomBytes(6).toString("hex")}`;
  await sup.start({
    name: job,
    argv: ["/bin/sh", "-c", 'test -f "$1/run/address.json"', "lighthouse-window", window],
    env: { PATH: "/usr/local/bin:/usr/bin:/bin" },
    cwd: "/",
    output: "ring",
    restart: "never",
  });
  try {
    const code = await sup.wait(job, LOOK_WAIT);
    if (code === null) throw new Error(`the look for its window did not end in ${LOOK_WAIT} s`);
    return code === 0;
  } finally {
    await sup.stop(job).catch(() => undefined);
    await sup.collect(job).catch(() => null);
  }
}
