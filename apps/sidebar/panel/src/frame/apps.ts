// THE APPS FOUND, as the Sidebar knows them (the page's apps' host was the list's): apps.list's manifests -- read as it
// starts, again as the home's `apps_version` moves on -- each app's mark from the platform's origin.
import type { AppManifest } from "../list/types";
import { lighthouse } from "./features";

let found: AppManifest[] = [];
let read: Promise<void> | null = null;
const told = new Set<() => void>();

/** The apps found read (again). */
export function readApps(): Promise<void> {
  const now = lighthouse.system.apps
    .list()
    .then((got) => {
      found = ((got as { apps?: AppManifest[] }).apps || []) as AppManifest[];
      for (const fn of [...told]) fn();
    })
    .catch(() => {
      /* none known: none shown */
    });
  read ??= now;
  return now;
}
export const appsFound = (): AppManifest[] => found;
/** The apps found as the panel has them (a popup's page: handed them, it reads none of its own). */
export function takeApps(list: AppManifest[]): void {
  found = list;
}
/** Once the apps found have been read (till then none found is not none installed). */
export const appsLoaded = (): Promise<void> => read || readApps();
export const appNamed = (name: string): AppManifest | undefined => found.find((a) => a.name === name);
/** fn told each time the apps found are read again; -> its stop. */
export function onApps(fn: () => void): () => void {
  told.add(fn);
  return () => told.delete(fn);
}
/** An app's mark, from the platform's own origin. */
export function appMarkImg(app: AppManifest): HTMLImageElement {
  const img = document.createElement("img");
  img.className = "app-mark";
  img.src = `${lighthouse.origin}/apps/mark/${encodeURIComponent(app.name)}.svg`;
  img.alt = "";
  img.draggable = false;
  return img;
}
