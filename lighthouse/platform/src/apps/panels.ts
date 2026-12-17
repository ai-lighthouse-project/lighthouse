// A panel's own connection, as apps/ follows it (application_layer/server/api/panel_socket.py's PanelSocket, its apps
// side: connections/dispatch/connection.ts speaks the protocol and serves its calls): what the instance's backend tells
// its panels, a tool its panel answers, its backend's stream of frames, a handler's call the page hands it.
//
//   begin(p)            the connection open (its hellos exchanged): kept among the open panels, by its id; following
//                       its instance as a panel does (the host's `subscribe`, with its messages) -- a tool its panel
//                       answers becomes a `panel_tool` call to it, what its backend tells its panels (`panels.tell`) an
//                       item of each of its `ui.on_message` streams, the host's own word on its agents left to the page
//                       -- and the instance's backend told a panel opened (`panelOpened`); an agent pane's (no instance)
//                       follows nothing
//   end(p)              it is over: forgotten, its following ended, its backend told the panel is gone
//   answerHere          the calls it answers itself (LOCAL): `ui.on_message` (a stream of what its backend tells its
//                       panels) and `requests.stream` {path, query}: its backend's Response.stream for the instance, its
//                       items {head, data} -- lighthouse.stream over the panel's connection, not an HTTP request of its
//                       own, so a panel's streams hold none of the six connections a browser keeps to its app's origin;
//                       the request named as this panel's (`_panel`), from this machine (`_here`) as the socket is
//   settingsChanged     the app's settings changed: each of its open panels told (its `settings_changed` handler)
//   opened(app, i, c)   whether `c` is the id of a panel of `app`'s instance `i` open now: what a request naming its
//                       panel (X-Lighthouse-Panel) is taken as coming from
//   deliver(...)        a handler's call the page asks of its panel -- an intent, a link to something in the app, one
//                       of its notices clicked; 1.4, something dropped on it: whether it took it, waited for -- on the
//                       panel's connection `conn`. AppError: no such panel
import { AppError, type PanelLink, type PanelSide } from "../interfaces/dispatch.ts";
import type { Instance } from "../interfaces/apps.ts";
import { full } from "./calls.ts";
import type { Apps, Sub } from "./apps.ts";
import { kindOfError } from "./words.ts";
import { EMPTY } from "./backends/queue.ts";

/** what the page asks of a panel (`deliver`) */
export const HANDLERS_FROM_PAGE = ["intent", "link", "notice_opened", "drop"];
/** seconds a panel has to say whether it took what was dropped on it (1.4) */
export const DROP_WAIT = 5;
export const TELL_WAIT = 1; // seconds a wait on the instance's messages lasts

interface Open {
  link: PanelLink;
  instance: Instance | null;
  /** its ui.on_message streams */
  messages: unknown[];
  sub: Sub | null;
  leave: (() => void) | null;
  closedThen: (() => void) | null;
  /** (1.23) its instance's placement as it opened, `<machine>@<moves>` (instance_moves.ts's viewOf) */
  view: string;
}

export class Panels implements PanelSide {
  private host: Apps;
  /** each open connection, by its id */
  readonly open = new Map<string, Open>();

  constructor(host: Apps) {
    this.host = host;
  }

  begin(p: PanelLink): void {
    const o: Open = { link: p, instance: null, messages: [], sub: null, leave: null, closedThen: null, view: "" };
    this.open.set(p.id, o);
    if (p.instance === null) return; // an agent pane's: no instance to follow, nor its backend's
    const inst = full(this.host, p.instance);
    o.instance = inst;
    o.view = `${inst.machine || "local"}@${this.host.places.moves?.(inst.id) ?? 0}`;
    const [sub, leave] = this.host.follow(p.app, inst, [], 0, true, null);
    o.sub = sub;
    o.leave = leave;
    o.closedThen = this.panelOpened(inst, p.id); // its backend told (panels.on_open)
    void this.following(o);
  }

  end(p: PanelLink): void {
    const o = this.open.get(p.id);
    this.open.delete(p.id);
    if (!o) return;
    o.leave?.();
    o.closedThen?.();
    o.sub?.queue.put(null);
  }

  async answerHere(p: PanelLink, rid: unknown, call: string, args: Record<string, unknown>): Promise<boolean> {
    if (call === "requests.stream") {
      await this.frames(p, rid, args);
      return true;
    }
    if (call !== "ui.on_message") return false;
    const o = this.open.get(p.id);
    if (o) o.messages.push(rid);
    p.stream(rid, () => {
      if (!o) return;
      const at = o.messages.indexOf(rid);
      if (at >= 0) o.messages.splice(at, 1);
    });
    await p.send({ reply: rid, stream: true });
    return true;
  }

  /** Its backend's stream of frames for the instance (module doc). */
  private async frames(p: PanelLink, rid: unknown, args: Record<string, unknown>): Promise<void> {
    const path = args.path,
      query = args.query ?? {};
    if (typeof path !== "string" || !query || typeof query !== "object" || Array.isArray(query)) {
      await p.send({ reply: rid, error: "invalid", message: "requests.stream: {path, query}" });
      return;
    }
    const bound = p.instance ? full(this.host, p.instance) : null; // (an agent pane's: none)
    const q: Record<string, string> = {};
    for (const [k, v] of Object.entries(query as Record<string, unknown>))
      if (v !== null && v !== undefined) q[String(k)] = typeof v === "string" ? v : JSON.stringify(v);
    Object.assign(q, {
      gatherer: bound ? bound.gatherer : "",
      instance: bound ? bound.id : "",
      _here: p.here ? "1" : "0",
      _panel: p.id,
    });
    let r;
    try {
      r = await this.host.request(p.app, bound, "GET", path.replace(/^\/+/, ""), q, Buffer.alloc(0));
    } catch (err) {
      if (!(err instanceof AppError)) throw err;
      await p.send({ reply: rid, error: kindOfError(err), message: err.message });
      return;
    }
    if (r.status >= 400 || !r.stream || r.stream.kind !== "frames") {
      r.stream?.close();
      const why = r.status >= 400 ? r.body.toString("utf8").slice(0, 200) : "its answer is no stream of frames";
      await p.send({
        reply: rid,
        error: kindOfError(new AppError("", r.status >= 400 ? r.status : 400)),
        message: `${path}: ${why}`,
      });
      return;
    }
    const s = r.stream;
    let over = false;
    p.stream(rid, () => {
      over = true;
      s.close();
    });
    await p.send({ reply: rid, stream: true });
    try {
      for await (const f of s.items) {
        if (over || !p.wants(rid) || p.over) return;
        await p.send({ stream: rid, item: f });
      }
      if (p.wants(rid)) await p.send({ stream: rid, end: true });
    } catch (err) {
      if (p.wants(rid))
        await p.send(
          err instanceof AppError
            ? { stream: rid, error: kindOfError(err), message: err.message }
            : { stream: rid, error: "error", message: `requests.stream failed: ${(err as Error)?.name ?? "Error"}` },
        );
    } finally {
      s.close();
      p.done(rid);
    }
  }

  /** The instance's messages (module doc). */
  private async following(o: Open): Promise<void> {
    const sub = o.sub as Sub;
    while (!o.link.over) {
      const got = await sub.queue.take(TELL_WAIT * 1000);
      if (got === EMPTY) continue;
      if (got === null) return;
      const [name, value] = got;
      if (name !== "message") continue;
      const v = value as Record<string, unknown> | null;
      if (v && typeof v === "object" && v.ag === "call") void this.tool(o, v);
      else if (v && typeof v === "object" && v.ag === "instance") continue;
      else for (const rid of [...o.messages]) void o.link.send({ stream: rid, item: value });
    }
  }

  /** A tool its panel answers, asked of the panel: its answer the host's (`answerPanel`), the first of its panels' to
   * come. */
  private async tool(o: Open, value: Record<string, unknown>): Promise<void> {
    const args = { tool: value.tool, args: value.args || {}, caller: value.caller || {} };
    let got: Record<string, unknown>;
    try {
      got = await o.link.ask("panel_tool", args);
    } catch {
      return; // the panel went
    }
    let result: unknown =
      "value" in got
        ? got.value
        : { content: [{ type: "text", text: String(got.message || "failed") }], isError: true };
    const r = result as Record<string, unknown> | null;
    if (!(r && typeof r === "object" && Array.isArray(r.content)))
      result = {
        content: [{ type: "text", text: `${String(args.tool)}: its panel answered no tool result` }],
        isError: true,
      };
    try {
      this.host.answerPanel(o.instance as Instance, String(value.id), result);
    } catch {
      // answered by another of its panels first
    }
  }

  /** A panel of the instance connected: its backend told -- and of the panel gone, after, once the returned function
   * is called. */
  private panelOpened(instance: Instance, panel: string): () => void {
    if (!this.host.hasInstanceBackend(instance)) return () => {};
    let gone: () => void = () => {};
    const over = new Promise<void>((resolve) => (gone = resolve));
    void (async () => {
      try {
        (await this.host.backend(instance.app, instance)).panelOpened(instance, panel);
      } catch (err) {
        this.host.say(`platform: ${instance.app} not told of its panel ${panel}: ${(err as Error).message}`);
      }
      await over;
      await this.host.backend(instance.app, instance).then(
        (b) => b.panelClosed(instance, panel),
        () => {}, // its backend gone meanwhile
      );
    })();
    return gone;
  }

  /** App `app`'s settings changed: each of its open panels told (its `settings_changed` handler). */
  settingsChanged(app: string, settings: Record<string, unknown>): void {
    for (const o of this.open.values())
      if (o.link.app === app) o.link.ask("settings_changed", { settings: { ...settings } }).catch(() => {});
  }

  /** (1.23) The placement panel `conn`'s instance had as the panel's connection opened (remote_files.ts's `stale`). */
  viewOn(conn: string): string {
    return this.open.get(conn)?.view || "";
  }

  opened(app: string, instance: string, conn: string): boolean {
    const o = this.open.get(conn);
    return !!o && o.link.app === app && o.link.instance !== null && o.link.instance.id === instance;
  }

  async deliver(
    conn: string,
    app: string,
    instance: string,
    handler: string,
    args: Record<string, unknown>,
  ): Promise<unknown> {
    if (!HANDLERS_FROM_PAGE.includes(handler)) throw new AppError(`${handler}: not a handler the page calls`, 403);
    const o = this.open.get(conn);
    if (!o || o.link.app !== app || (o.link.instance ? o.link.instance.id : "") !== instance)
      throw new AppError(`${conn}: no such panel open`, 404);
    if (handler === "drop") {
      let timer: NodeJS.Timeout | undefined;
      try {
        const got = await Promise.race([
          o.link.ask(handler, args),
          new Promise<never>((_, reject) => {
            timer = setTimeout(() => reject(new Error("")), DROP_WAIT * 1000);
          }),
        ]);
        if (!got || typeof got !== "object" || got.error)
          throw new AppError(`${handler}: ${String((got || {}).message || "refused")}`, 409);
        return got.value ?? null;
      } catch (err) {
        throw new AppError(`${app}'s panel did not take the drop: ${(err as Error).message}`, 502);
      } finally {
        clearTimeout(timer);
      }
    }
    o.link.ask(handler, args).catch(() => {}); // asked, its answer not waited for
    return null;
  }
}
