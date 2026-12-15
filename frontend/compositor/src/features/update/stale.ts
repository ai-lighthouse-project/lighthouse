// A PAGE OLDER THAN ITS PLATFORM: the platform restarted on other code -- Lighthouse updated, its page built again --
// while this page stays open on the script of before, which reads the new platform's home by the rules of before and
// may read it wrong (step 35's untie: a page of before, the list made plain folders, took every task for gone and kept
// its tabs emptied). So once the page's connection comes back after going (the platform restarting: app/start.ts), the
// script it runs is compared with the one the platform's page loads now (its "/", read again); another, and the page
// keeps nothing of its layout from then on (core/store/layout.ts's holdWrites) and the logo's menu opens on the update
// card, asking the reader to reload it (app/Update.tsx) -- no reload of its own: what the reader is doing is theirs.
// (The page's other kept choices -- its look, the notifications', the list's shape -- are written as the reader picks
// them, not from the home: kept as ever.)
import { useChrome } from "../../core/store/chrome";
import { holdWrites } from "../../core/store/layout";
import { useUpdate } from "./store";

/** The script a page's document loads (its build's, /assets/index-<hash>.js); null: none (a page not built). */
export function scriptIn(doc: Document): string | null {
  return doc.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute("src") ?? null;
}

/** The page the platform serves now, read again (not from a cache); null: not read (it restarting still). */
export async function readServed(): Promise<string | null> {
  try {
    const r = await fetch("/", { cache: "no-store" });
    return r.ok ? await r.text() : null;
  } catch {
    return null;
  }
}

/** This page against the page the platform serves (`served`): another script, and the page is held and says so (true). */
export function compare(served: string, doc: Document = document): boolean {
  const mine = scriptIn(doc),
    theirs = scriptIn(new DOMParser().parseFromString(served, "text/html"));
  if (!mine || !theirs || mine === theirs) return false;
  markStale();
  return true;
}

/** The page held: its layout kept no more, and the update card shown asking to reload -- not while it follows an update
 * it started or saw (store.ts's follow: it loads the page again once it is done). */
export function markStale(): void {
  if (useUpdate.getState().stale) return;
  holdWrites();
  if (useUpdate.getState().following) {
    useUpdate.setState({ stale: true });
    return;
  }
  useUpdate.setState({ stale: true, open: true });
  useChrome.setState({ about: true });
}

/** How often the platform's page is read again after the connection went, and for how long at most, in ms. */
export const AGAIN = 1000;
export const FOR = 120_000;
let looking = false;
/** The page's connection gone (the platform restarting, most likely): the platform's page read again once it answers,
 * and compared. (`read`, `wait`: a test's own.) */
export async function connectionWent(
  read: () => Promise<string | null> = readServed,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
): Promise<void> {
  if (looking || useUpdate.getState().stale) return;
  looking = true;
  try {
    for (let t = 0; t < FOR; t += AGAIN) {
      await wait(AGAIN);
      const served = await read();
      if (served !== null) {
        compare(served);
        return;
      }
    }
  } finally {
    looking = false;
  }
}
