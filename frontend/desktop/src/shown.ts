// What the app's window shows (main.ts's `show`): its own note, "Starting the platform…", while the platform is found or
// started, then the platform's page -- or, if it can't be shown, a note of why, with "Try again". Plain Node, no
// Electron, so it is tested on its own (test/shown.test.ts).
//
// One load at a time: the platform's starts once the note's is over. Electron's loadURL is settled by the window's
// next load finishing or failing, whichever load that is, so a load cut off by another (ERR_ABORTED, -3) settles the
// other's too: the platform found at once, its page loaded while the note still loaded, took the note's cut-off load
// for its own failing ("(-3) loading 'data:…'") and the error note went in its place -- or took the note's finishing
// for its own, the note left there. A load cut off by a newer one is never an error: the window is the newer one's.

/** ms the platform's page waits for the note's load before it loads all the same (a load always ends; never hang). */
export const NOTE_WAIT = 2000;

/** Whether `err` is a load cut off by another (Electron's ERR_ABORTED). */
export const aborted = (err: unknown): boolean =>
  !!err && typeof err === "object" && (err as { errno?: unknown }).errno === -3;

/** The note's page: `text`, and a link to `retry` ("Try again"), if given -- as a data: URL. */
export function notePage(text: string, dark: boolean, retry?: string): string {
  const esc = text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c] as string);
  const html = `<!doctype html><meta charset="utf-8"><title>Lighthouse</title><style>
    body{margin:0;height:100vh;display:grid;place-items:center;font:14px -apple-system,system-ui,sans-serif;
      background:${dark ? "#1b1b1d" : "#fafafa"};color:${dark ? "#d4d4d8" : "#3f3f46"}}
    main{max-width:640px;padding:24px} pre{white-space:pre-wrap;font:12px ui-monospace,monospace;opacity:.8}
    a{color:${dark ? "#93c5fd" : "#2563eb"}}</style>
    <main><pre>${esc}</pre>${retry ? `<p><a href="${retry}">Try again</a></p>` : ""}</main>`;
  return `data:text/html;charset=utf-8,${encodeURIComponent(html)}`;
}

/** What showing the platform takes: the window's loads, and finding the platform. */
export interface Showing {
  /** The app's own note in the window (`retry`: with "Try again") -> once its load is over, however it ended. */
  note(text: string, retry?: boolean): Promise<void>;
  /** The platform to show: its address (rejected: why it can't be). */
  find(): Promise<string>;
  /** The window loads `url` -> once it has (rejected: it didn't). */
  load(url: string): Promise<void>;
}

/** The note, then the platform's page once it is found and the note's load is over; why not, if it can't be shown. */
export async function show(s: Showing, home: string): Promise<void> {
  const noted = s.note("Starting the platform…");
  try {
    const url = await s.find();
    let wait: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([noted, new Promise((r) => (wait = setTimeout(r, NOTE_WAIT)))]);
    clearTimeout(wait);
    await s.load(url);
  } catch (err) {
    if (aborted(err)) return; // (cut off by a newer load: the window is that one's)
    void s.note(`${err instanceof Error ? err.message : String(err)}\n\nHome: ${home}`, true);
  }
}
