// WHETHER THIS BROWSER REACHES THE APPS (github issue 1): each app's panel is on an origin of its own,
// http://127.0.0.1:<its port> (the platform's connections/http/app_ports.ts) -- out of this browser's reach where
// Lighthouse runs on another machine and only the page's port is forwarded here: every pane blank, nothing said why.
// So, once the apps are first read: each app's origin asked whose it is (the platform's WHOSE, app_origins.ts: read
// across origins by this page alone, CORS) and taken for this Lighthouse's only where it says the word this page's own
// origin says -- an answer of anything else on that port where the browser is (another program's: no CORS, or another
// word) is not -- and where any is not, a notice over the page saying which and what makes them reachable: the relay,
// run here (lighthouse/cli/relay.py: `lighthouse relay`, or the copy this Lighthouse serves, for a machine without
// Lighthouse), which also moves an app whose port another program has here. Asked again a few seconds after each ask
// ends, each time of the apps as they are listed then (one the relay moved: its new origin); once every one is this
// Lighthouse's -- or more are than at first, and no more after a few asks (the rest the relay said it could not reach)
// -- the page loaded again, its panes made where they are reached now. No more than at first: no load again (a page
// whose some apps are out of reach for good says so, once a load).
//
// (github issue 2) Before any notice, the other way of framing them: where their own origins don't all answer, each
// app through the page's port (through-page.ts: p<its port>.localhost on this page's port, which a browser resolves
// to its own machine -- the forwarded port), and where that way doesn't, on their own ports again. Where the other way
// reaches every one, it is chosen (kept for this page's origin) and the page loaded again: the panes made there, no
// command run, nothing said. Through the page's port chosen once per tab at most (sessionStorage), so a way that
// answers and then doesn't never loads the page again and again -- and the page loaded again only once the choice and
// that mark are kept, read back so: where the browser keeps neither (storage off), the notice instead, as where the
// other way doesn't answer. Safari resolves no *.localhost name: there the notice.
import { Fragment, useEffect, useState } from "react";
import { hold, PAGE } from "../../core/ui/FrameHost";
import { ownOrigin, setThroughPage, throughOrigin, throughPage } from "./through-page";

const WHOSE = "/_lighthouse/whose";
/** ms between an ask's end and the next, while the notice shows */
export const AGAIN_MS = 3000;
/** ms an ask is given */
const WAIT_MS = 4000;
/** asks with more answering than at first, the same number, before the page is loaded again without the rest */
const SETTLED = 3;
/** an app's origin as this page frames it: its own port's, or through the page's port (through-page.ts) */
const APP = /^http:\/\/(?:127\.0\.0\.1:\d+|p\d+\.localhost(?::\d+)?)$/;
/** (sessionStorage) set once this tab chose the apps through the page's port */
const CHOSEN = "lighthouse.apps-through-page-chosen";

/** The page loaded again (a test's to stand in for). */
export const page = { reload: (): void => location.reload() };

/** Whether this tab chose the apps through the page's port already. */
function chosenHere(): boolean {
  try {
    return sessionStorage.getItem(CHOSEN) === "1";
  } catch {
    return false;
  }
}

/** This tab marked as having chosen it -> whether the mark is kept (read back). */
function markChosen(): boolean {
  try {
    sessionStorage.setItem(CHOSEN, "1");
    return sessionStorage.getItem(CHOSEN) === "1";
  } catch {
    return false;
  }
}

/** `url`'s JSON {lighthouse}'s word, asked across origins where it is another's (CORS: only a page it lets read it
 * reads it), in WAIT_MS at most -> null: no answer, not one this page may read, or none said. */
async function wordAt(url: string): Promise<string | null> {
  const stop = new AbortController();
  const late = setTimeout(() => stop.abort(), WAIT_MS);
  try {
    const got = await fetch(url, { mode: "cors", cache: "no-store", credentials: "omit", signal: stop.signal });
    if (!got.ok) return null;
    const said = (await got.json()) as { lighthouse?: unknown } | null;
    return typeof said?.lighthouse === "string" ? said.lighthouse : null;
  } catch {
    return null;
  } finally {
    clearTimeout(late);
  }
}

/** This page's platform's word (its own origin's WHOSE). */
const mine = (): Promise<string | null> => wordAt(WHOSE);

/** Whether `origin` is this Lighthouse's: its WHOSE says `word`. */
export const ours = async (origin: string, word: string): Promise<boolean> =>
  (await wordAt(`${origin}${WHOSE}`)) === word;

/** Those of `origins` that are this Lighthouse's. */
const reached = async (origins: string[], word: string): Promise<string[]> => {
  const each = await Promise.all(origins.map((o) => ours(o, word)));
  return origins.filter((_, i) => each[i]);
};

/** The apps' origins as listed now (each app's own: 127.0.0.1 and its port; or through the page's port). */
type Origins = () => string[];
const own = (origins: Origins): string[] => [...new Set(origins().filter((o) => APP.test(o)))];

/** (issue 2) The apps framed the other way -- through the page's port, or on their own ports -- where that way reaches
 * every one of `shown` (their origins as framed now): chosen, and the page loaded again -> whether it was. Through the
 * page's port at most once per tab; the page loaded again only once the choice -- and that mark -- is kept (module
 * doc): else nothing done, the notice said. */
async function otherWay(shown: string[], word: string): Promise<boolean> {
  const through = throughPage();
  if (!through && chosenHere()) return false;
  const other = shown.map((o) => (through ? ownOrigin(o) : throughOrigin(o)));
  if ((await reached(other, word)).length !== other.length) return false;
  if (!through && !markChosen()) return false;
  if (!setThroughPage(!through)) return false;
  page.reload();
  return true;
}

/** Once the apps are first read (page-start.ts): where any of their origins is not this Lighthouse's, the notice
 * (module doc), and the page loaded again once they are. */
export async function watchReach(origins: Origins): Promise<void> {
  const first = own(origins);
  if (!first.length || typeof fetch !== "function") return;
  const word = await mine();
  if (!word) return; // (its own origin unread: nothing to tell them by)
  const answered = await reached(first, word);
  const at = answered.length;
  if (at === first.length) return;
  if (await otherWay(first, word)) return;
  if (throughPage() && setThroughPage(false)) {
    // (through the page's port, some out of reach and their own ports no better: on their own ports again, where the
    // relay can reach them -- the notice said there)
    page.reload();
    return;
  }
  const out = first.filter((o) => !answered.includes(o)).map(ownOrigin); // (the ports the relay is to pass)
  const shown = hold(PAGE, <Unreached page={location.origin} out={out} all={first.length} />);
  let last = at,
    same = 0;
  const ask = async (): Promise<void> => {
    const now = own(origins);
    const n = (await reached(now, (await mine()) ?? word)).length;
    same = n === last ? same + 1 : 0;
    last = n;
    if (n === now.length || (n > at && same >= SETTLED)) {
      shown.release();
      page.reload();
      return;
    }
    setTimeout(() => void ask(), AGAIN_MS);
  };
  setTimeout(() => void ask(), AGAIN_MS);
}

/** The notice: what is out of reach, and the command that relays it here. */
function Unreached({ page, out, all }: { page: string; out: string[]; all: number }) {
  const [hidden, setHidden] = useState(false);
  const [copied, setCopied] = useState("");
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(""), 1500);
    return () => clearTimeout(t);
  }, [copied]);
  if (hidden) return null;
  const ports = out.map((o) => new URL(o).port);
  const said = ports.length > 3 ? `${ports.slice(0, 3).join(", ")} and ${ports.length - 3} more` : ports.join(", ");
  const commands = [`lighthouse relay ${page}`, `curl -s ${page}/relay.py | python3 - ${page}`];
  const copy = (text: string) =>
    void navigator.clipboard?.writeText(text).then(
      () => setCopied(text),
      () => undefined,
    );
  return (
    <div className="apps-unreached" role="alert">
      <button type="button" className="apps-unreached-x" aria-label="Dismiss" onClick={() => setHidden(true)}>
        ×
      </button>
      <strong>
        {out.length === all
          ? "This browser can't reach the apps' panels."
          : `This browser can't reach ${out.length} of the ${all} apps' panels.`}
      </strong>
      <p>
        Each app is on a port of its own ({said}) on the machine Lighthouse runs on. Here, those ports don&apos;t answer
        as this Lighthouse: only this page&apos;s port is forwarded here, or another program has them. To pass them
        through this page&apos;s port, moving any app whose port is taken here, run this on this machine:
      </p>
      {commands.map((c, i) => (
        <Fragment key={c}>
          {i > 0 && <p>or, where Lighthouse isn&apos;t installed:</p>}
          <div className="apps-unreached-command">
            <code>{c}</code>
            <button type="button" onClick={() => copy(c)}>
              {copied === c ? "Copied" : "Copy"}
            </button>
          </div>
        </Fragment>
      ))}
      <p>This page loads again by itself once they answer.</p>
    </div>
  );
}
