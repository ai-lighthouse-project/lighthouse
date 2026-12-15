// THE APP RELAUNCHED WHEN ITS CODE CHANGES (DESIGN.md, Step 29's "An update relaunches the desktop app"): the code the
// app runs is its build, dist/ (`pnpm build`: what `lighthouse update` runs where the commits change it). The app keeps a
// hash of it as it starts (`codeOf`), watches the folder (`watchCode`), and once a build there has settled with code
// other than what it runs, relaunches itself -- its windows onto servers and its pages' own windows kept for the
// next start (`keepReopen`), and opened again once its platform's page is up (`takeReopen`) -- not while the user holds
// the mouse's button in a window's page (`Presses`: a drag the relaunch would cut). No Electron here.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, rmSync, statSync, watch, writeFileSync, type FSWatcher } from "node:fs";
import path from "node:path";
import { letGoBy, type MouseSeen } from "./drags.ts";
import type { Bounds, WindowSpec } from "./windows.ts";

/** ms a change to the build waits for the next before the build is taken as done (tsc writes its files one by one). */
export const SETTLE = 1500;
/** ms a kept list of windows stays good for: the relaunch's own start, not a start long after. */
export const REOPEN_FRESH = 120_000;

/** The code in `dir`, as one hash: each of its files (its folders' too), by its path there and its bytes. */
export function codeOf(dir: string): string {
  const h = createHash("sha256");
  const walk = (at: string, rel: string) => {
    let names: string[] = [];
    try {
      names = readdirSync(at).sort();
    } catch {
      return;
    }
    for (const name of names) {
      const full = path.join(at, name),
        r = rel ? `${rel}/${name}` : name;
      let isDir = false;
      try {
        isDir = statSync(full).isDirectory();
      } catch {
        continue; // (gone meanwhile)
      }
      if (isDir) walk(full, r);
      else {
        h.update(r).update("\0");
        try {
          h.update(readFileSync(full));
        } catch {
          // (gone meanwhile: the build still writing)
        }
        h.update("\0");
      }
    }
  };
  walk(dir, "");
  return h.digest("hex");
}

/** `dir` watched: `changed()` once, when a change to it has settled for `settle` ms and its code is no more `running`
 * -> a way to stop watching. A change that leaves the code as it was (a build of the same code) does nothing. */
export function watchCode(dir: string, running: string, changed: () => void, settle = SETTLE): () => void {
  let timer: ReturnType<typeof setTimeout> | null = null;
  let done = false;
  let watcher: FSWatcher | null = null;
  const stop = () => {
    done = true;
    if (timer) clearTimeout(timer);
    watcher?.close();
  };
  const look = () => {
    timer = null;
    if (done || codeOf(dir) === running) return;
    stop();
    changed();
  };
  try {
    watcher = watch(dir, { recursive: true }, () => {
      if (done) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(look, settle);
    });
  } catch {
    // no watching here: the app relaunched by hand
  }
  return stop;
}

/** The windows opened again after a relaunch: each onto a server (by its origin), each of a page's own (`of`: "" for
 * this home's page, else the machine of the server window whose page it is of; `spec`, what it opens with -- since
 * 29.3 its whole layout as it was, a "kept" spec; 29.2's kept an item's or a tab's, read the same way), where each was.
 * (`items`: the name 29.2 wrote, kept so a relaunch from it is read.) */
export type Reopen = {
  at: number;
  servers: { origin: string; bounds: Bounds }[];
  items: { of: string; spec: WindowSpec; bounds: Bounds }[];
};

/** `r` kept in `file` for the next start. */
export function keepReopen(file: string, r: Reopen): void {
  try {
    writeFileSync(file, JSON.stringify(r));
  } catch {
    // nowhere to keep it: the windows aren't opened again
  }
}

const isBounds = (b: unknown): b is Bounds =>
  !!b &&
  typeof b === "object" &&
  ["x", "y", "width", "height"].every((k) => Number.isFinite((b as Record<string, unknown>)[k]));

/** What `file` kept, taken (the file gone): none if there is none, it is not one, or it is older than REOPEN_FRESH. */
export function takeReopen(file: string, now = Date.now()): Reopen | null {
  let raw: unknown;
  try {
    raw = JSON.parse(readFileSync(file, "utf8"));
  } catch {
    return null;
  } finally {
    rmSync(file, { force: true });
  }
  const r = raw as Partial<Reopen> | null;
  if (!r || typeof r.at !== "number" || now - r.at > REOPEN_FRESH || now < r.at) return null;
  const servers = (Array.isArray(r.servers) ? r.servers : []).filter(
    (s) => s && typeof s.origin === "string" && isBounds(s.bounds),
  );
  const items = (Array.isArray(r.items) ? r.items : []).filter(
    (i) => i && typeof i.of === "string" && i.spec && typeof i.spec === "object" && isBounds(i.bounds),
  );
  return { at: r.at, servers, items };
}

/** ms a window counts as held with no held press or move of it seen: a release never seen (an HTML5 drag let go over
 * another app, its events AppKit's drag session's) holds no relaunch back for long */
export const STALE_HOLD = 60_000;

/** The windows whose page the user holds the mouse's main button in now -- a drag of the page's own, in any of its
 * frames -- as each window's mouse events say (`seen`: Electron's before-mouse-event, its type and its button alone --
 * no modifiers, drags.ts's MouseSeen): held from its press, or a move with it held, till its release or a move with it
 * up (drags.ts's letGoBy); a leave, an enter, the wheel, another button's say nothing. Let go where no window's page
 * hears it (over a Browser's native page: `letGo`), none is held: there is one pointer. A window with no held press or
 * move seen for STALE_HOLD no longer counts, till its next. */
export class Presses {
  private readonly held = new Map<number, number>(); // (each window's last held press or move: when)
  private readonly now: () => number;

  constructor(now: () => number = Date.now) {
    this.now = now;
  }

  /** Mouse event `m` of window `id`'s page. */
  seen(id: number, m: MouseSeen): void {
    if (letGoBy(m)) this.held.delete(id);
    else if ((m.type === "mouseDown" || m.type === "mouseMove") && m.button === "left") this.held.set(id, this.now());
  }

  /** The button let go where no window's page hears it: none held. */
  letGo(): void {
    this.held.clear();
  }

  /** Window `id` gone. */
  forget(id: number): void {
    this.held.delete(id);
  }

  /** Whether the button is held in any window's page (seen held within STALE_HOLD). */
  get any(): boolean {
    const now = this.now();
    for (const at of this.held.values()) if (now - at <= STALE_HOLD) return true;
    return false;
  }
}
