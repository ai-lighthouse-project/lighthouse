// The platform's small router (DESIGN.md, step 15, choice 1: node:http and a router of our own): routes by method and
// path, the path's pieces named in it -- "/apps/mark/{name}.svg", "/assets/{name:path}" (a piece that may hold "/") --
// the query read as the page's routes read it (`firstValues`), and a query's numbers held as the Python server's
// routes held them (`whole`, `decimal`: not one, the route not found, as FastAPI's validation was answered "not
// found"). A part registers its routes (`add`); a request no route takes is answered 404 "not found" (`notFound`).
import { notFound } from "../../shared/http_answers.ts";

export type { Handler, Req, Res } from "../../interfaces/http.ts";
import type { Handler, Req, Res } from "../../interfaces/http.ts";

interface Route {
  methods: readonly string[];
  pattern: RegExp;
  names: string[];
  handler: Handler;
  /** the route's owner: the part that answers it */
  owner: string;
}

/** The query as the page's routes read it (application_layer/server/app.py's `first_values`, as http.server's handler
 * did with parse_qs): `+` a space, %-escapes decoded (latin-1's, as the query's bytes are read), a value left blank
 * no value, a name given twice its first. */
export function firstValues(query: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const piece of query.split("&")) {
    if (!piece) continue;
    const eq = piece.indexOf("=");
    if (eq < 0) continue; // (parse_qsl drops a name with no "=" unless strict: blank, so not kept)
    const name = decode(piece.slice(0, eq));
    const value = decode(piece.slice(eq + 1));
    if (!value) continue;
    if (!(name in out)) out[name] = value;
  }
  return out;
}

function decode(s: string): string {
  const plus = s.replace(/\+/g, " ");
  try {
    return decodeURIComponent(plus);
  } catch {
    return plus.replace(/%([0-9a-fA-F]{2})/g, (_, h: string) => String.fromCharCode(parseInt(h, 16)));
  }
}

/** Digits only: no sign, no space, no "1_000" (common.py's Whole). */
export const whole = (v: string | undefined): boolean => v === undefined || /^[0-9]+$/.test(v);
/** Digits, with one point at most (common.py's Decimal). */
export const decimal = (v: string | undefined): boolean =>
  v === undefined || (/^[0-9]*\.?[0-9]*$/.test(v) && /[0-9]/.test(v));

export class Router {
  private routes: Route[] = [];

  /** A route: `path` with its named pieces ({name}, {name:path}), for `methods`, answered by `handler`, `owner`'s. */
  add(methods: string | readonly string[], path: string, handler: Handler, owner = "http"): void {
    const names: string[] = [];
    const source = path
      .split(/(\{[a-z_]+(?::path)?\})/)
      .map((piece) => {
        const m = /^\{([a-z_]+)(:path)?\}$/.exec(piece);
        if (!m) return piece.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
        names.push(m[1]);
        return m[2] ? "(.+)" : "([^/]+)";
      })
      .join("");
    this.routes.push({
      methods: typeof methods === "string" ? [methods] : methods,
      pattern: new RegExp(`^${source}$`),
      names,
      handler,
      owner,
    });
  }

  /** The route a request takes, and its pieces; null: none (for its path and method). */
  find(
    method: string,
    path: string,
  ): {
    handler: Handler;
    params: Record<string, string>;
    owner: string;
  } | null {
    for (const r of this.routes) {
      if (!r.methods.includes(method)) continue;
      const m = r.pattern.exec(path);
      if (!m) continue;
      const params: Record<string, string> = {};
      r.names.forEach((n, i) => {
        params[n] = m[i + 1];
      });
      return { handler: r.handler, params, owner: r.owner };
    }
    return null;
  }

  /** Whether any route takes `path` (whatever its method). */
  hasPath(path: string): boolean {
    return this.routes.some((r) => r.pattern.test(path));
  }

  /** The request answered by its route, or 404 "not found" (no route for its path, or not for its method). */
  async handle(req: Req): Promise<Res> {
    const got = this.find(req.method, req.path);
    if (!got) return notFound();
    return got.handler({ ...req, params: got.params });
  }

  /** Every route: [methods, path pattern, owner]. */
  list(): [string, string, string][] {
    return this.routes.map((r) => [r.methods.join(", "), r.pattern.source, r.owner]);
  }
}
