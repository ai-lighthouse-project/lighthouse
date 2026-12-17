// The Sidebar's snapshot build's script (snapshot.html; vite.config.ts's mode "snapshot": one file, no chunks of its
// own -- a page in a snapshot has no server to load them from): the panel in a snapshot's frame, which the snapshot's
// page makes of this build (frontend/compositor's features/apps/snapshot-side.ts). Its `lighthouse` the kit's fake
// (@lighthouse/kit/snapshot), fed the snapshot's home and answered by the page around it (its LIGHTHOUSE_SNAPSHOT_HOST); the
// snapshot's data the frame's own AG_SNAPSHOT, so the list draws as a snapshot's (no starts, no server's calls, its
// avatars' pictures inside it); then the panel's own script, as a panel's -- or a popup's page's, in a popup's frame.
import { snapshotConnect, type SnapshotHost } from "@lighthouse/kit/snapshot";

declare global {
  interface Window {
    /** The snapshot's page's answers to its panels' frames. */
    LIGHTHOUSE_SNAPSHOT_HOST?: SnapshotHost;
    AG_SNAPSHOT?: unknown;
    /** This page a popup's (the panel's own `?popup=1`). */
    sidebarPopup?: boolean;
  }
}

const host = window.parent.LIGHTHOUSE_SNAPSHOT_HOST!;
window.AG_SNAPSHOT = host.snapshot;
const connected = snapshotConnect(host, { name: "sidebar", label: "Sidebar" });
window.sidebarPopup = connected.popup; // (a popup's frame: kept loaded and waiting till the page opens it)
(window as unknown as { Lighthouse: { connect(): Promise<unknown> } }).Lighthouse = Object.freeze({
  connect: connected.connect,
});
void import("./main");
