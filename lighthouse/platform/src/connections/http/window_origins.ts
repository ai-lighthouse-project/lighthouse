// A window's origins (DESIGN.md, "Step 27", 2): the main's page and each of its apps on a port of its own on the main's
// machine; the window's on ports of its own here. Every place one of the main's is named on its way to the page --
// headers, text bodies, server-sent events, WebSocket text frames -- names the window's instead, and the page's on its
// way to the main the main's, so neither the page nor the main knows a window is between them.
//
// Only the main's own ports are rewritten -- the page's and each app's, as `set` is told them -- never another port a
// text names (an agent's message naming 127.0.0.1:8000 stays as it is), and never in a body that is not text.
//
//     WindowOrigins          the ports, both ways: set(app, main, window), mainOf(window), windowOf(main)
//       out(text) / in(text) a text with each of the main's ports named made the window's / back
//       unknownIn(text)      the ports of 127.0.0.1 a main's text names that are not known: an app installed since
//     rewritable(type)       whether a body of that media type is text to rewrite
//     appsIn(json)           the apps a main's answer names, each {name, port (its origin's), connected}
//     Lines                  a stream's whole lines as they come (server-sent events, a chunked text)

/** the names the main's origins are written with: the platform's HOST, and localhost */
const NETLOC = /\b(127\.0\.0\.1|localhost):(\d{1,5})(?!\d)/g;

export class WindowOrigins {
  /** the main's port -> the window's */
  private toWindow = new Map<number, number>();
  /** the window's port -> the main's */
  private toMain = new Map<number, number>();
  /** each app's (and "" the page's) ports: {main, window} */
  private byName = new Map<string, { main: number; window: number }>();

  /** `name`'s ports ("" the page's): the main's `main`, the window's `window` -- one set before for it replaced. */
  set(name: string, main: number, window: number): void {
    const had = this.byName.get(name);
    if (had) {
      this.toWindow.delete(had.main);
      this.toMain.delete(had.window);
    }
    this.byName.set(name, { main, window });
    this.toWindow.set(main, window);
    this.toMain.set(window, main);
  }

  mainOf(window: number): number | null {
    return this.toMain.get(window) ?? null;
  }

  windowOf(main: number): number | null {
    return this.toWindow.get(main) ?? null;
  }

  names(): string[] {
    return [...this.byName.keys()];
  }

  /** A main's text, each of its ports named made the window's. */
  out(text: string): string {
    return text.replace(NETLOC, (all, host: string, port: string) => {
      const w = this.toWindow.get(Number(port));
      return w === undefined ? all : `${host}:${w}`;
    });
  }

  /** The page's text, each of the window's ports named made the main's. */
  in(text: string): string {
    return text.replace(NETLOC, (all, host: string, port: string) => {
      const m = this.toMain.get(Number(port));
      return m === undefined ? all : `${host}:${m}`;
    });
  }

  /** The ports a main's text names that are not known (none: []). */
  unknownIn(text: string): number[] {
    const out = new Set<number>();
    for (const m of text.matchAll(NETLOC)) {
      const p = Number(m[2]);
      if (!this.toWindow.has(p)) out.add(p);
    }
    return [...out];
  }
}

/** Whether a body of media type `type` (a Content-Type) is text a window rewrites. */
export function rewritable(type: string | undefined): boolean {
  const t = (type || "").split(";")[0].trim().toLowerCase();
  return (
    t.startsWith("text/") ||
    t === "application/json" ||
    t.endsWith("+json") ||
    t === "application/javascript" ||
    t === "application/x-javascript" ||
    t === "application/xml" ||
    t === "image/svg+xml"
  );
}

/** An app a main's answer names: its name, its port there, and whether it is a connected app (step 28: one Lighthouse
 * did not install -- listed with a `folder` that is none). */
export interface AppNamed {
  name: string;
  port: number;
  connected: boolean;
}

/** The apps a main's answer names (GET /api/apps, the home's `apps`): each object with a `name` and an `origin` of
 * 127.0.0.1 or localhost, at any depth -> {name, port, connected}. */
export function appsIn(value: unknown, out: AppNamed[] = []): AppNamed[] {
  if (Array.isArray(value)) {
    for (const v of value) appsIn(v, out);
  } else if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    if (typeof o.name === "string" && typeof o.origin === "string") {
      const m = /^http:\/\/(?:127\.0\.0\.1|localhost):(\d{1,5})\/?$/.exec(o.origin);
      if (m) out.push({ name: o.name, port: Number(m[1]), connected: "folder" in o && !o.folder });
    }
    for (const v of Object.values(o)) appsIn(v, out);
  }
  return out;
}

/** Lines of a stream as they come: each push -> its whole lines (to rewrite), what is after the last newline held
 * until its newline comes, or past HELD bytes, or the end. */
export class Lines {
  static readonly HELD = 65536;
  private held = "";

  push(chunk: string): string {
    const text = this.held + chunk;
    const nl = text.lastIndexOf("\n");
    if (nl < 0 && text.length < Lines.HELD) {
      this.held = text;
      return "";
    }
    const cut = nl < 0 ? text.length : nl + 1;
    this.held = text.slice(cut);
    return text.slice(0, cut);
  }

  end(): string {
    const rest = this.held;
    this.held = "";
    return rest;
  }
}
