import type { RemoteFilesPanel } from "../interfaces/apps.ts";
import type { InstalledApps } from "../interfaces/installer.ts";
import type { MachinesOffered } from "../interfaces/machines.ts";
import type { AgentCalls, LogCalls, SupervisorCalls } from "../interfaces/services.ts";
import type { Clock } from "../shared/clock.ts";
import type { Home } from "../shared/home_folder.ts";
import type { Store } from "../shared/store.ts";
import type { ServeAs } from "./backends/streamed.ts";
import type { ListedWith } from "./connected.ts";

export interface AppsOptions {
  home: Home;
  clock: Clock;
  /** the installed apps -- and (step 28) those that connected, beside them: connected.ts's `over`, its `connected` */
  installed: InstalledApps & { dataFolder?(name: string): string; connected?: ListedWith["connected"] };
  agents: AgentCalls;
  log: LogCalls;
  store: Store;
  /** a call an app's backend makes, served as the gate serves it (its seat named for the connection it came on) */
  serve: ServeAs;
  /** the calls the platform serves app `app`'s backend: what its hello lists */
  callsServed: (app: string) => string[];
  /** the app's panel's origin */
  origin: (app: string) => string | null;
  /** the folder this Lighthouse's lighthouse_app is in, in a checkout (built.ts's `sdk`) */
  sdk?: string | null;
  /** the supervisor the platform runs under (step 23): each app's backend its process, attached to by its stream; none
   * (a platform started on its own), no backend started (NO_SUPERVISOR) */
  supervisor?: SupervisorCalls | null;
  /** (step 23) the machines: an instance's backend on the machine it runs on, through that machine's supervisor */
  machines?: MachinesOffered | null;
  remoteFiles?: RemoteFilesPanel;
  /** (step 27.3) app `name` placed on machine `machine` where an instance there needs it (the installer's `place`) */
  place?: (name: string, machine: string) => Promise<unknown>;
  say?: (line: string) => void;
}
