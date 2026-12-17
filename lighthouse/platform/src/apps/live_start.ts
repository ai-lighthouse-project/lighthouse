import type { AgentCalls } from "../interfaces/services.ts";
import type { Clock } from "../shared/clock.ts";
import type { Home } from "../shared/home_folder.ts";
import type { Apps } from "./apps.ts";
import { adoptAll } from "./own_agents.ts";
import { scheduleHostOf, Schedules } from "./schedules.ts";

/** The apps' backends started with the platform (server.py's STARTED_WITH: Chat's, the Monitor's), so the first pane
 * after a restart waits for no process to start; each one's failure said, then started on first need. */
const STARTED_WITH: readonly [string, string][] = [
  ["chat", "Chat"],
  ["monitor", "the Monitor"],
];

/** Start the apps' live work. Warm the first home read after the backends start, attach existing app agents to
 * their instances, and start scheduled calls. Return the schedule cleanup. */
export function startLiveApps(
  {
    apps,
    agents,
    homeView,
    home,
    clock,
  }: {
    apps: Apps;
    agents: AgentCalls;
    homeView: { read(force: boolean): Promise<unknown> };
    home: Pick<Home, "schedulesFile">;
    clock: Pick<Clock, "now">;
  },
  say: (line: string) => void,
): () => void {
  void (async () => {
    for (const [name, label] of STARTED_WITH) {
      try {
        if (apps.hosted(name)) await apps.backend(name);
      } catch (err) {
        say(`platform: ${label}'s backend not started with the platform (${(err as Error).message})`);
      }
    }
    try {
      await homeView.read(false);
    } catch (err) {
      say(`platform: the home not read as it started (${(err as Error).message})`);
    }
  })();
  void (async () => {
    try {
      const rows = (await agents.call("sessions", {})) as Record<string, unknown>[];
      await adoptAll(rows, apps.ownAgents, (app) => apps.hosted(app) !== null, apps.places);
    } catch {
      // (none adopted now: each attached as its app is next opened)
    }
  })();
  const schedules = new Schedules({
    host: scheduleHostOf(apps),
    file: home.schedulesFile,
    clock: () => clock.now(),
  }).start();
  return () => schedules.close();
}
