// THE APPS THROUGH THE PAGE'S PORT (github issue 2): where this browser can't reach the apps' own ports -- Lighthouse on
// another machine, only the page's port forwarded here -- each app's panel framed through the page's port instead, under
// a name of its own: http://p<its port>.localhost:<this page's port> (the platform's connections/http/through_page.ts,
// which answers it as the app's own port does). A browser resolves every *.localhost name to its own machine by itself
// (Chromium, Firefox, Electron), so that name reaches the forwarded port; each app keeps an origin of its own. Chosen
// by reach.tsx where the apps' own origins don't answer this page and those names do, and kept for this page's origin
// (its localStorage): the apps listed (found.ts) are framed through it from the page's next start on. Safari resolves
// no *.localhost name, so it never chooses it: there the relay's notice is what makes the apps reachable.

const KEY = "lighthouse.apps-through-page";
/** an app's own origin, as the platform lists it */
const OWN = /^http:\/\/127\.0\.0\.1:(\d+)$/;
/** an app's origin through the page's port */
const THROUGH = /^http:\/\/p(\d+)\.localhost(?::\d+)?$/;

/** Whether this page frames the apps through its own port. */
export function throughPage(): boolean {
  try {
    return localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** This page's choice set: the apps through its port (on), or on their own ports (off) -- taken at its next start. */
export function setThroughPage(on: boolean): void {
  try {
    if (on) localStorage.setItem(KEY, "1");
    else localStorage.removeItem(KEY);
  } catch {
    /* (no storage: the apps stay on their own ports) */
  }
}

/** An app's own origin (http://127.0.0.1:<its port>) through the page's port: p<its port>.localhost on this page's
 * port (none said where the page is on the default one, as the browser says an origin); any other origin as it is. */
export function throughOrigin(origin: string): string {
  const m = OWN.exec(origin);
  return m ? `http://p${m[1]}.localhost${location.port ? `:${location.port}` : ""}` : origin;
}

/** An app's origin through the page's port, as its own (http://127.0.0.1:<its port>); any other as it is. */
export function ownOrigin(origin: string): string {
  const m = THROUGH.exec(origin);
  return m ? `http://127.0.0.1:${m[1]}` : origin;
}

/** An app's origin as the platform lists it, as this page frames it: through the page's port, where it chose that. */
export const shownOrigin = (origin: string): string => (throughPage() ? throughOrigin(origin) : origin);
