// THE FOLDER BROWSER: a start box's "Browse…" (the Sidebar's start boxes: a new agent's working directory, an app's
// folder for its agent; its in-list form; the Launcher's Directory) -- the folders in a folder of the machine the box
// starts on, a click going into one, ↑ to the one above. The folder gone into is the box's (`onPick`), so the harness
// pressed next starts there; opening it picks nothing. It opens at the folder the box says (`from`), else the nearest
// one above it there is, else the home folder. What lists a folder is the one that draws it's to give (`list`): the
// platform's docs.listing (`listVia`), asked by the Sidebar's panel for its popup (a popup has no connection of its
// own) or by the Launcher itself. Hidden folders (".name") are left out. Each one that draws it styles it (`.browse`).
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { tildePath } from "./highlight/command";

/** A folder's folders, as `list` answers: the folder (a full path), its folders' names in order, whether there were
 * more entries than one listing gives. */
export interface Listed {
  dir: string;
  folders: string[];
  more: boolean;
}
/** What lists a folder (a full path) -> its folders; thrown: why not, in words. */
export type ListFolders = (dir: string) => Promise<Listed>;

/** `typed` as a full path: ~ the home folder, a relative path under it; trailing slashes off. */
export function fullPath(typed: string, home: string): string {
  const h = home.replace(/\/+$/, "") || "/";
  const t = typed.trim();
  let p = !t || t === "~" ? h : t.startsWith("~/") ? `${h}/${t.slice(2)}` : t.startsWith("/") ? t : `${h}/${t}`;
  p = p.replace(/\/{2,}/g, "/");
  return p.length > 1 ? p.replace(/\/+$/, "") : p;
}
/** The folder above `dir` ("/": itself). */
export const parentOf = (dir: string): string => dir.replace(/\/[^/]*$/, "") || "/";
const joined = (dir: string, name: string): string => (dir === "/" ? `/${name}` : `${dir}/${name}`);

/** A ListFolders by the platform's machines.listing (step 35: another machine's folders, folders only, put in
 * `{dir, home, folders, more}` as the machine says them): `listing` asks it for one folder. */
export const listingVia =
  (listing: (dir: string) => Promise<unknown>): ListFolders =>
  async (dir) => {
    const got = (await listing(dir)) as { dir?: unknown; folders?: unknown; more?: unknown } | null;
    if (!got || !Array.isArray(got.folders)) throw new Error(`${dir}: no listing`);
    return {
      dir: typeof got.dir === "string" ? got.dir : dir,
      folders: got.folders.map((f) => String(f)),
      more: !!got.more,
    };
  };

/** A ListFolders by the platform's docs.listing (`listing`: lighthouse.docs.listing, or what asks it): the folders of
 * `dir`, every entry read under "/" -- folders alone, hidden ones left out. */
export const listVia =
  (listing: (dir: string, root: string) => Promise<unknown>): ListFolders =>
  async (dir) => {
    const got = (await listing(dir, "/")) as { entries?: { name?: unknown; dir?: unknown }[]; more?: unknown } | null;
    if (!got || !Array.isArray(got.entries)) throw new Error(`${dir}: no listing`);
    const folders = got.entries
      .filter((e) => e.dir === true && typeof e.name === "string" && !e.name.startsWith("."))
      .map((e) => e.name as string)
      .sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base", numeric: true }));
    return { dir, folders, more: !!got.more };
  };

const said = (e: unknown): string => String((e as Error)?.message || e);
const FOLDER = "M1.75 4a1 1 0 0 1 1-1h3.4l1.5 1.6h5.6a1 1 0 0 1 1 1v6.65a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z";
const UP = "M8 12.5v-9M4 7.5l4-4 4 4";
const Mark = ({ d }: { d: string }) => (
  <svg
    viewBox="0 0 16 16"
    width={14}
    height={14}
    aria-hidden="true"
    fill="none"
    stroke="currentColor"
    strokeWidth={1.4}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    <path d={d} />
  </svg>
);

/** The browser (module doc): `from`, the folder the box says now (~ allowed); `home`, the home folder there. */
export function FolderBrowser({
  from,
  home,
  list,
  onPick,
}: {
  from: string;
  home: string;
  list: ListFolders;
  onPick: (dir: string) => void;
}) {
  const [shown, setShown] = useState<Listed | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(true);
  const asked = useRef(0);
  const box = useRef<HTMLDivElement>(null);
  const tilde = (p: string) => tildePath(p, home);
  // gone (closed, or its box's machine switched): what is still on its way picks nothing, shows nothing
  useEffect(
    () => () => {
      asked.current += 1;
    },
    [],
  );

  // opened: the folder the box says, else the nearest above it there is, else the home folder -- picking none
  useEffect(() => {
    const n = ++asked.current;
    const tries: string[] = [];
    for (let p = fullPath(from, home); ; p = parentOf(p)) {
      tries.push(p);
      if (p === "/" || tries.length > 24) break;
    }
    const h = fullPath("~", home);
    if (!tries.includes(h)) tries.push(h);
    void (async () => {
      let why = "";
      for (const p of tries) {
        try {
          const got = await list(p);
          if (n !== asked.current) return;
          setShown(got);
          setErr("");
          setBusy(false);
          return;
        } catch (e) {
          why ||= said(e);
        }
      }
      if (n !== asked.current) return;
      setErr(why);
      setBusy(false);
    })();
    // (opened once: what the box says later is its own)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Into `dir` (its listing shown, it picked), its first folder given the keys where the keys were in the list. */
  const go = (dir: string, keys = false) => {
    const n = ++asked.current;
    setBusy(true);
    list(dir).then(
      (got) => {
        if (n !== asked.current) return;
        setShown(got);
        setErr("");
        setBusy(false);
        onPick(tilde(got.dir));
        if (keys)
          requestAnimationFrame(() =>
            (box.current?.querySelector<HTMLButtonElement>(".b-dir") ?? box.current?.querySelector(".b-up"))?.focus(),
          );
      },
      (e: unknown) => {
        if (n !== asked.current) return;
        setErr(said(e));
        setBusy(false);
      },
    );
  };
  const at = shown?.dir ?? "";
  const up = at && at !== "/" ? parentOf(at) : "";

  // ↑ ↓ between the folders, ← (or Backspace) up a folder, → into the one in focus
  const keys = (ev: KeyboardEvent<HTMLDivElement>) => {
    const dirs = [...(box.current?.querySelectorAll<HTMLButtonElement>(".b-dir") ?? [])];
    const i = dirs.indexOf(document.activeElement as HTMLButtonElement);
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      if (!dirs.length) return;
      ev.preventDefault();
      const next = i < 0 ? 0 : (i + (ev.key === "ArrowDown" ? 1 : dirs.length - 1)) % dirs.length;
      dirs[next].focus(); // (scrolled to, in the list, as it takes the focus)
    } else if ((ev.key === "ArrowLeft" || ev.key === "Backspace") && up) {
      ev.preventDefault();
      go(up, true);
    } else if (ev.key === "ArrowRight" && i >= 0) {
      ev.preventDefault();
      dirs[i].click();
    }
  };

  return (
    <div className="browse" role="group" aria-label="Browse folders" aria-busy={busy} ref={box}>
      <div className="b-bar">
        <button
          type="button"
          className="b-up"
          aria-label="Up a folder"
          title={up ? `Up to ${tilde(up)}` : undefined}
          disabled={!up}
          onClick={() => go(up)}
        >
          <Mark d={UP} />
        </button>
        <span className="b-at" title={at}>
          {at ? tilde(at) : "…"}
        </span>
      </div>
      <div className="b-list" role="list" aria-label={at ? `Folders in ${tilde(at)}` : "Folders"} onKeyDown={keys}>
        {shown?.folders.map((name) => (
          <button
            key={name}
            type="button"
            role="listitem"
            className="b-dir"
            title={tilde(joined(at, name))}
            onClick={(ev) => go(joined(at, name), ev.detail === 0)}
          >
            <Mark d={FOLDER} />
            <span className="nm">{name}</span>
          </button>
        ))}
        {shown && !shown.folders.length ? <div className="b-none">No folders in it</div> : null}
        {shown?.more ? <div className="b-none">Some not listed: type the rest</div> : null}
        {!shown && busy ? <div className="b-none">Reading…</div> : null}
      </div>
      {err ? (
        <div className="err" role="alert">
          {err}
        </div>
      ) : null}
    </div>
  );
}
