// WHAT A START'S BROWSE… WALKS, in the Sidebar's panel (a popup has no connection of its own: a start box's, popup/
// start.tsx, and a "+" menu's Where, list/AgentLine.tsx, ask it here -- StartBoxList -- answered StartBoxListed): a
// folder's folders on This Mac (docs.listing), on another machine (machines.listing: its folders only, nothing placed
// there), or on another Lighthouse of this server (machines.listing of its `lighthouse:<id>`, for a start in a group: its
// own folders, listed there, the data server's router checking it as a launch in that group).
import type { LighthousePopup } from "@lighthouse/kit/lighthouse";
import { listingVia, listVia, type ListFolders } from "@lighthouse/ui/FolderBrowser";
import { LOCAL } from "@lighthouse/ui/home/executors";
import { peerLaunch } from "@lighthouse/ui/home/instances";
import { lighthouse } from "../frame/features";
import type { StartBoxList, StartBoxListed } from "./card-wire";

/** A folder's folders on This Mac, as a start box's Browse… shows them (the Sidebar's docs.listing). */
export const listFolders = listVia((dir, root) => lighthouse.docs.listing(dir, root));
/** A folder's folders on `machine` (none, or This Mac: listFolders; another: the platform's machines.listing (a read,
 * under organize), its folders only, nothing placed there; another Lighthouse's, for a start in `scope`'s group) --
 * what a start's Browse… walks on the machine it starts on. */
export const listFoldersOn = (machine?: string, scope?: { group?: string; alone?: boolean }): ListFolders =>
  !machine || machine === LOCAL
    ? listFolders
    : listingVia((dir) =>
        lighthouse.system.machines.listing(machine, {
          dir,
          ...(peerLaunch(machine) && scope?.group
            ? { group: scope.group, ...(scope.alone ? { alone: true } : {}) }
            : {}),
        }),
      );
/** A popup's ask for a folder's folders answered in it. */
export function answerList(popup: LighthousePopup, { n, dir, machine, group, alone }: StartBoxList["list"]): void {
  const tell = (listed: StartBoxListed["listed"]) => popup.post({ listed } satisfies StartBoxListed);
  listFoldersOn(machine, { group, alone })(String(dir)).then(
    (got) => tell({ n, got }),
    (e: unknown) => tell({ n, error: String((e as Error)?.message || e) }),
  );
}
