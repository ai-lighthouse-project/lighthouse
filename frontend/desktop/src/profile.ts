// The app's own files, its Electron profile, in Lighthouse's home: <home>/desktop/
// (lighthouse/platform/src/shared/home_folder.ts: the home's layout).
import path from "node:path";

export const PROFILE = "desktop"; // the app's own folder in Lighthouse's home

/** The app's profile's folder in `home`. */
export function profileOf(home: string): string {
  return path.join(home, PROFILE);
}
