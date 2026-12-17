// The Launcher reads its start settings independently of the workspace stream.
import { lighthouse } from "./lighthouse";
import { useLauncher, type AppFound, type LauncherHome } from "./store";

let loading: Promise<void> | null = null;

export function readLaunchOptions(recent = false): Promise<void> {
  if (loading) return recent ? loading.then(() => readLaunchOptions(true)) : loading;
  loading = lighthouse()
    .system.home.launchOptions(recent ? { recent: true } : undefined)
    .then((value) => {
      const home = value as unknown as LauncherHome;
      if (!Array.isArray(home.gatherers)) return;
      const error = useLauncher.getState().error;
      useLauncher.setState({ home, ...(error.startsWith("Could not load launch settings:") ? { error: "" } : {}) });
    })
    .catch((error: unknown) => {
      if (!useLauncher.getState().home)
        useLauncher.setState({ error: `Could not load launch settings: ${(error as Error).message}` });
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}

/** The apps found read again (apps.list): those the reader opens -- none of Lighthouse's own -- into the store. */
export async function readApps(): Promise<void> {
  try {
    const got = (await lighthouse().system.apps.list()) as unknown as {
      apps?: AppFound[];
    };
    useLauncher.setState({
      apps: (got.apps || []).filter((a) => !a.first_party),
    });
  } catch {
    /* kept as they were */
  }
}
