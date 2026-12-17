/* The panel kit: what an app's panel runs to talk to Lighthouse (DESIGN.md, "Apps: the platform"). Served to
every panel on its own origin at /_lighthouse/lighthouse.js, its types at /_lighthouse/lighthouse.d.ts. Built from this module and
the protocol's core it is built on (@lighthouse/protocol: the definition's calls, messages and their ids, requests and
replies both ways, streams, bytes, frames, errors by kind) into one plain script (build.mjs).

The panel is a page on the app's own origin -- http://127.0.0.1:<its port>, a port of the app's own, kept for it in the
home (lighthouse/platform/src/connections/http/app_ports.ts) -- in an iframe of the platform's page. It loads this file and
connects:

    <script src="/_lighthouse/lighthouse.js"></script>
    const lighthouse = await Lighthouse.connect();      // bound to the instance the panel shows: lighthouse.instance

THE OBJECT has the calls of the backend's `lighthouse.at(instance)`, with the same names, as lighthouse_interface's definition
gives them once (lighthouse/sdk/lighthouse_interface/definition.py: those whose `where` is "both" or "panel");
its types are lighthouse.d.ts. Its list of calls is generated from the definition (scripts/gen-kit.mjs: the protocol's
CALLS).

  - Names: the definition's, camelCase where it has snake_case -- `ui.native_place` is `lighthouse.ui.nativePlace`,
    `docs.clear_zone` is `lighthouse.docs.clearZone`, `links.on_open` is `lighthouse.links.onOpen`.
  - Arguments: a call's required parameters, in the definition's order; then its optional ones, by name, in one object:
    `lighthouse.agents.send(channel, text)`, `lighthouse.events.read(["notes.changed"], { after: 40 })`,
    `lighthouse.agents.start("Look at this", { harness: "codex", attach: false })`.
  - Answers: a promise of what the call answers, rejected with why it was refused (its error's `kind`: "refused",
    "not_found", "invalid", "gone"), or after a wait of the page's: 30 s.
  - Streams: a call the definition answers with a stream (`events.subscribe`, `agents.states`, `docs.open`,
    `ui.selection`, `ui.theme`, `ui.actors`, `ui.on_message`, `ui.native_stills`) returns a stream: `for await (const
    item of stream)`, or `stream.on(fn)` -- a function as the call's last argument is the same -- and `stream.close()`;
    `stream.done` settles once it has ended. `ui.selection`, `ui.theme` and `ui.actors` give what is now first, then
    each change.
  - Bytes: a "bytes" parameter or item (a Yjs update) is a Uint8Array.

    lighthouse.agents      attached, list, attach, detach, state, states, send, answer, interrupt, transcript, start
    lighthouse.events      read, subscribe, insert
    lighthouse.tools       call -- and handle(name, fn): a tool its manifest says the panel answers, fn(args, caller)
                        returning text, {content, isError}, or a promise of either
    lighthouse.notices     send, clear -- and onOpen(fn): fn(where, id), the user clicked one of this instance's
    lighthouse.docs        the files shared live (capability docs): listing, about, create, files, open, edit, aware, hold,
                        state, view, put, save, settle, clearZone, changes, writers -- and branches, approve, decide,
                        kept until the next major though agent branches were removed: [], and refused
    lighthouse.intents     on(kind, fn): fn(data), the page asks the panel for something (open-file, open-url, ...)
    lighthouse.links       onOpen(fn): fn(form, values, part), a link to something in this app (`ag://<app>/<path>#<part>`,
                        of a form its manifest's [[links]] lists) clicked: the panel shown first, then told
    lighthouse.ui          the page in front of the user, the panel's alone: selection, theme, actors (the group's, as
                        the platform's list shows them: capability actors), focus, show, onMessage (what the backend's
                        panels.tell sends), intent, link, nativePlace, nativeRelease, nativeStills, nativeDrawn (a
                        native page over the panel, in the desktop app: where it goes, its still picture while something
                        covers it), spellingCheck, spellingLearn, close, requestFocus (the keyboard: the page focuses
                        the panel's frame, which a frame's own script can't do in every browser) -- and (1.3) mode,
                        compactHeight, setMode (the panel minimized, as an actor's pane is: "Minimized" below) and
                        popup (the kit's own: "Popups" below)

A handler's call that comes before the panel has registered one for it is held, and given once it has (a link clicked
that opened the panel, say); a tool's call with no handler fails at once.

DRAGGING (1.4). `lighthouse.ui.drag(item, x, y)`, called while a press is held (on its pointerdown, or a pointermove after
it), starts a drag of `item` ({kind, label?, ...}) out of the panel: the kit keeps the pointer (its press's capture) and
hands the page each move and the press let go (Esc: given up), the page drawing the label under the pointer and giving
the item where it is let go -- a panel that takes drops, or the page -- and resolves with where it went: {dropped,
on}. `lighthouse.ui.onDrop(fn)` takes drops: fn(item, x, y) -> whether it took it (a promise of it too), x and y its own
coordinates -- what another panel drags there, or the page's own (an actor's row of the list).

FOLLOWING A PRESS (1.4). `lighthouse.ui.followPress(el, ev, {move, end})`: a press the panel's own handlers drag (a bar,
a row picked up), from `ev` -- its pointerdown, or a pointermove while it is held -- its pointer kept on `el` (its
capture), each move with the button held told to move(ev), and end(up) told once, however the press ends: its release
(`up`, the pointerup) or not (null) -- cancelled, the capture lost, the frame's window losing the keys, a move with no
button held, or let go where the frame never hears it (over a native page of the desktop app: the page tells the panel,
`released`). A drag waiting on its own pointerup would go on for good then. -> a way to end it now (end told null).
ui.drag follows its press so (src/press.js).

MINIMIZED (1.3). The page minimizes a panel by the rules it minimizes an actor's pane by (its button, the bar above or
below it dragged past its least, panels side by side together, never with nothing whole left above or below), and
tells it its mode: `lighthouse.ui.mode(fn)`, "whole" or "compact", what is now first. A panel whose manifest says
`[panel] compact = true` draws a small form of its own then, as tall as it asks (`lighthouse.ui.compactHeight(px)`, as
its content changes: the page clamps it); any other is kept as it is, out of sight, the page's own one-line bar in its
place, and whole again at once. `lighthouse.ui.setMode("whole" | "compact")` asks for either, as its button would.

POPUPS (1.3). `lighthouse.ui.popup(name, {anchor, place, width, height, close})` opens one of its manifest's `[panel]
popups`: its own page again -- the same entry, on its own origin -- in a second frame the page places outside the
panel, above or below `anchor` (a rect in the panel's own coordinates) where there is room, and closes on Esc, a press
away from it and its anchor, or (close "hover") once the pointer has left both a moment. It resolves to a handle:
post(message) and onMessage(fn), over a MessagePort the page hands both frames (it relays nothing); onPlace(fn),
onClose(fn(why)), close(), closed, done. The page keeps a frame of the app's popup page loaded and waiting, so one
opens at once: in it, `Lighthouse.connect()` resolves once it is opened, with `lighthouse.popup` -- its name, and post,
onMessage and close, the panel that opened it at the other end -- its `lighthouse.instance` its opener's, its height as
tall as its page within the range asked (its body measured). A popup has the page's `ui` calls that act on the page
(focus, show, intent, link, the theme) and its backend's requests (`lighthouse.request`, `stream`, `url`); it has no
connection of its own, so it is never one of the instance's panels: what else it needs, it asks its opener.

THE KIT'S OWN, over the definition's calls (1.2):

    lighthouse.request(path, body?, {method, query, keepalive})   its backend's /api/<path> for this instance, its JSON
                        answer (body: sent as JSON, POST unless `method` says -- a Blob, an ArrayBuffer or a typed
                        array sent as it is, its type the Blob's: a raw route's); a non-2xx answer rejects with an
                        Error whose `kind` and `message` are the backend's ({"error": kind, "message"}), and `status`
    lighthouse.stream(path, query?)    its backend's Response.stream: a stream of {head, data} (data a Uint8Array, or null),
                        over the panel's own connection (`requests.stream`, where its hello lists it: no HTTP
                        connection held for it), else over an HTTP request of its own; `for await`, .on(fn), .close()
    lighthouse.url(path, query?)       the URL of its backend's /api/<path> for this instance, as lighthouse.request asks it:
                        for what the page loads by itself -- an <img src>, a link to download, a video -- which no
                        request of the kit's can make (it names no panel: Request.panel is None)
    lighthouse.origin      the platform's own origin (its connection's hello says it): where what the page shows is
                        served -- /avatars/<name>.svg, /apps/mark/<app>.svg -- for an <img> of the panel's own
    lighthouse.has(name)   whether this platform serves the call here: the panel's connection's (its hello), and the
                        page's `ui` calls (the page's hello: the desktop app's native views and spelling where it is);
                        `name` as the object has it, "ui.nativePlace", or as the definition does, "ui.native_place"
    lighthouse.agents.tell(text, {channel, source, author, timestamp, id})   a context_stream to the agent `channel`, or
                        to each attached one: `source` (the app's label) its stream; `timestamp` its time (now), `id`
                        its id (one told again stored once)
    lighthouse.events.on(types, fn, {channel, after})   fn(event) for each event of `types`, those so far first, then each
                        as it is stored -- its place kept, subscribed again whenever the panel's connection opens again
                        -> {close(), position}

TWO WAYS OUT. The panel's own connection: one WebSocket to its own origin, /_lighthouse/ws?gatherer=..&instance=..
(application_layer/server/api/panel_socket.py), speaking lighthouse_interface's protocol as an app's backend does over its
stdin and stdout (protocol.py: JSON text frames, a message's bytes in the binary frame after it, ids both ways --
the panel's odd -- streams, cancel). Every call whose `where` is "both", `ui.on_message`, and every handler's call
(`panel_tool`, `intent`, `link`, `notice_opened`) go over it, checked and served as the backend's are. The rest of `ui`
acts on the page in front of the user, so it goes to the page around the panel, by postMessage to the platform's
origin only (frontend/compositor/src/features/apps/host.ts) -- and so does the system tier's whose `where` is "panel"
(an app of Lighthouse's own's: `lighthouse.system.layout.show`, `.layout.watch`, `.notify.system`, ...), its streams too,
each checked by the page as the platform checks every call.

Esc, and keys with Ctrl or ⌘ the panel leaves unhandled, go on to the page, as they would outside the frame. A press in
the panel is told to the page too, which closes what floats over it (a menu, Settings), as a press outside the frame
would. The page draws a × over the panel's top right corner (its panel closed, the app left open): a bar along the
panel's top keeps var(--ag-corner) clear at its right end, which this file sets on :root. */
import {
  apiPath,
  bindCall,
  bindParts,
  CALLS,
  camel,
  compatible,
  Connection,
  definitionName,
  failed,
  failure,
  follow,
  FrameReader,
  HANDLERS,
  makeStream,
  MARK,
  PROTOCOL,
  SYSTEM,
  tell,
} from "@lighthouse/protocol";
import { handle, register } from "./handlers.js";
import { BOUND, call, HOST, page, post, POPUP } from "./page.js";
import { openPopup, pointerAt, popupEvent, popupOpened, popupSelf, popupSized, whenOpened } from "./popups.js";
import { endPresses, followPointer, followPress, holding } from "./press.js";

// what comes on its own, kept: the theme, the agent in focus and the group's actors (the page's), the backend's
// messages (over the panel's connection, one stream for all, opened again with it), a native page's still pictures
// (the page's, from the desktop app), the panel's mode (the page's, 1.3)
const local = {
  "ui.theme": new Set(),
  "ui.selection": new Set(),
  "ui.actors": new Set(),
  "ui.on_message": new Set(),
  "ui.native_stills": new Set(),
  "ui.mode": new Set(),
  // the system tier's, an agent pane's (a panel of the agent slot: Chat's): its agent and view, every group's actors
  "ui.pane": new Set(),
  "ui.all_actors": new Set(),
};
const now = {
  "ui.theme": null,
  "ui.selection": null,
  "ui.actors": null,
  "ui.mode": "whole",
  "ui.pane": null,
  "ui.all_actors": null,
};
const localStream = (op) =>
  makeStream((item, end) => {
    if (op === "ui.actors" && !kit.actorsAllowed) {
      // (the page tells only an app asking `actors`)
      queueMicrotask(() => end(failure("refused", `${info ? info.label : "this app"} may not see the group's actors`)));
      return null;
    }
    if ((op === "ui.pane" || op === "ui.all_actors") && !kit.pane) {
      // (the page tells only an agent pane: its app's manifest's [panel] slot "agent", Lighthouse's own)
      queueMicrotask(() => end(failure("refused", `${info ? info.label : "this app"} draws no agent's pane`)));
      return null;
    }
    if (op in now) queueMicrotask(() => item(now[op])); // what is now, first
    local[op].add(item);
    return () => local[op].delete(item);
  });
/** The group's actors, from the platform's whole list as the page pushes it: ui.actors' items -- {agents, harnesses,
 * start_cwd, home_dir, cwd}. */
function groupActors(all) {
  if (!all) return null;
  const g = (all.gatherers || []).find((x) => x.name === (info && info.group)) || {};
  return {
    agents: g.agents || [],
    harnesses: all.harnesses || [],
    start_cwd: g.start_cwd || null,
    home_dir: all.home_dir || "",
    cwd: all.cwd || "",
  };
}
/** Every group's actors, from the same push: ui.all_actors' items (an agent pane's) -- {gatherers, harnesses, home_dir,
 * cwd}. */
const allActors = (all) =>
  all
    ? {
        gatherers: (all.gatherers || []).map((g) => ({ name: g.name, agents: g.agents || [] })),
        harnesses: all.harnesses || [],
        home_dir: all.home_dir || "",
        cwd: all.cwd || "",
      }
    : null;
const tellLocal = (op, v) => {
  if (op in now) now[op] = v;
  for (const fn of [...local[op]]) fn(v);
};

// ---------------------------------------------------------------- the panel's own connection: a WebSocket

let panelId = ""; // the panel's connection's id, as the platform names it (panels.on_open's `panel`)
let pageCalls = null; // the `ui` calls the page serves, as its hello says
const sockOpened = new Set(); // each told once the connection opens (again): events.on's
// the protocol over it (@lighthouse/protocol's Connection: the hellos, a message's bytes in the binary frame after it,
// opened again as it goes), the panel's ids odd; a handler's call answered (`handle`). A new one once the page refuses
// the panel's hello (connect: that one closed), for a later connect to open.
const newLink = () =>
  new Connection({
    socket: () =>
      new WebSocket(`${location.origin.replace(/^http/, "ws")}/_lighthouse/ws?${new URLSearchParams(BOUND)}`),
    library: "lighthouse-panel-kit",
    what: "the panel's connection",
    refused: "the panel's connection to the platform was refused",
    serve: (name, args) => handle(name, args),
    opened: (conn) => onOpen_(conn),
    failed: (e) => console.warn(`${info ? info.label : "the panel"}: ${e.message}: tried again`),
    gone: () => {
      panelId = "";
    },
  });
let link = newLink();
/** A popup has no connection of its own: what it would ask over one is its opener's to ask. */
const noneInPopup = (name) => () =>
  POPUP ? failure("refused", `${name}: a popup has no connection of its own -- ask the panel that opened it`) : null;
/** A call over the connection: its answer; or, `stream`, its items to `stream` once it is one. */
const sockAsk = (name, args, stream) => link.peer.ask(name, args, stream, noneInPopup(name));
const sockStream = (name, args) => link.peer.stream(name, args, noneInPopup(name));

/** The connection's own uses of it, each time it opens: the page told its id (to hand the panel what it asks of
 * it) -- not waited for: the page takes it after the panel's hello, as posted, and holds what it has for the panel
 * till then -- and the backend's messages followed, for every ui.on_message stream. */
function onOpen_(conn) {
  panelId = conn;
  call("_ready", { conn }).catch(() => {});
  sockAsk("ui.on_message", {}, { item: (v) => tellLocal("ui.on_message", v), end: () => {} }).promise.catch(() => {});
  for (const fn of [...sockOpened]) fn();
}

// ---------------------------------------------------------------- the object

let info = null;
const kit = { actors: null, actorsAllowed: false, native: false, spelling: false, pane: false };

/** A call of the definition's as the object's member: over the panel's connection where it is "both" (and
 * ui.on_message); to the page where it is the page's (the rest of `ui`, a stream of those the kit's own; and the system
 * tier's of the page -- layout.*, notify.say ... -- a stream of those the page's: @lighthouse/protocol's PageCalls.stream). */
function bound(name, def, on = "lighthouse") {
  const js = `${on}.${name.split(".")[0]}.${camel(name.split(".")[1])}`;
  const socket = def.where === "both";
  const pages = def.where === "panel" && on === "lighthouse.system"; // (its streams the page's own)
  return bindCall(
    js,
    def,
    (args) => (socket ? sockAsk(name, args).promise : call(name, args)),
    (args) => (name in local ? localStream(name) : pages ? page.stream(name, args) : sockStream(name, args)),
  );
}

/** The object: each call bound as `bound` binds it; its handlers' registrations; and the kit's own. */
function build() {
  const o = {
    get protocol() {
      return PROTOCOL;
    },
    get instance() {
      return info;
    },
    /** The platform's own origin, as its connection's hello says it (else the page's, as the frame was given it):
     * where what the page shows is served -- an actor's avatar, an app's mark. */
    get origin() {
      return link.origin || HOST;
    },
    request,
    stream: frames,
    has,
    url: apiUrl,
    get popup() {
      return popupSelf;
    },
  };
  bindParts(o, CALLS, (name, def) => bound(name, def));
  for (const [name, { as, key }] of Object.entries(HANDLERS)) {
    const [part, what] = as.split(".");
    if (!o[part]) o[part] = {};
    o[part][camel(what)] = key
      ? (k, fn) => register(name, String(k), fn, false)
      : (fn) => register(name, "", fn, false);
  }
  // the system tier's: Lighthouse's own apps' alone (lighthouse-system.d.ts), refused to any other -- `lighthouse.system.<part>`
  o.system = bindParts({}, SYSTEM, (name, def) => bound(name, def, "lighthouse.system"));
  for (const part of Object.keys(o.system)) Object.freeze(o.system[part]);
  Object.freeze(o.system);
  o.agents.tell = (text, opts) => tell(o, text, opts, (info && info.label) || (info && info.app) || "app");
  o.events.on = (types, fn, opts) => follow(o, types, fn, opts, reopening);
  o.ui.popup = (name, opts) => openPopup(name, opts);
  o.ui.drag = (item, x, y) => startDrag(item, x, y);
  o.ui.followPress = (el, ev, on) => followPress(el, ev, on);
  const onDrop = o.ui.onDrop;
  o.ui.onDrop = (fn) => {
    onDrop(fn);
    post({ op: "_drops", args: { on: true } }); // (the page: a place to drop, now)
    return fn;
  };
  for (const part of Object.keys(o)) if (typeof o[part] === "object" && o[part]) Object.freeze(o[part]);
  return Object.freeze(o);
}

// ---------------------------------------------------------------- dragging (1.4)

let lastPress = null; // the press a drag starts from: its element and pointer, to keep the pointer's events here
let dragging = null;
/** A drag out of the panel (DRAGGING above): the page told it starts, then each move and its end -- its press followed
 * (press.js: its release told however it goes; one the panel follows itself, on the element it keeps the pointer on);
 * -> where it went. */
function startDrag(item, x, y) {
  if (!item || typeof item !== "object" || typeof item.kind !== "string")
    return Promise.reject(failure("invalid", "ui.drag: an item, {kind, ...}"));
  if (dragging) dragging.stop("cancel");
  return new Promise((resolve, reject) => {
    const at = { x: Number(x) || 0, y: Number(y) || 0 };
    const key = (ev) => {
      if (ev.key !== "Escape") return;
      ev.preventDefault();
      ev.stopPropagation();
      stop("cancel");
    };
    let unfollow = () => {};
    const stop = (how, ev) => {
      if (dragging !== self) return;
      dragging = null;
      window.removeEventListener("keydown", key, true);
      unfollow();
      if (ev) {
        at.x = ev.clientX;
        at.y = ev.clientY;
      }
      call("_drag_end", { ...at, ...(how === "drop" ? {} : { cancel: true }) }).then(resolve, reject);
    };
    const self = { stop };
    dragging = self;
    const press = lastPress;
    const el = press ? holding(press.id) || (press.el.isConnected ? press.el : document.documentElement) : null;
    unfollow = followPointer(el || document.documentElement, press ? press.id : null, {
      move: (ev) => {
        at.x = ev.clientX;
        at.y = ev.clientY;
        post({ op: "_drag", args: { ...at } });
      },
      end: (up) => stop(up ? "drop" : "cancel", up),
    });
    window.addEventListener("keydown", key, true);
    call("ui.drag", { item, x: at.x, y: at.y }).catch((e) => {
      if (dragging === self) stop("cancel");
      reject(e);
    });
  });
}

// ---------------------------------------------------------------- the kit's own: requests, frames, url, has, tell, on

/** Its backend's /api/<path>, for this panel's instance: its query, then the instance (`gatherer`, `instance`: the
 * platform's own keys) -- lighthouse.url, and what lighthouse.request and lighthouse.stream ask (with the panel's connection
 * named in a header, X-Lighthouse-Panel: its id, as panels.on_open gave it). */
const apiUrl = (path, query) =>
  apiPath(path, query, (info && info.group) || BOUND.gatherer, (info && info.id) || BOUND.instance);
const panelHeaders = () => (panelId ? { "X-Lighthouse-Panel": panelId } : {});
async function request(path, body, opts) {
  const o = opts || {};
  const hasBody = body !== undefined && body !== null;
  const method = String(o.method || (hasBody ? "POST" : "GET")).toUpperCase();
  const init = { method, headers: { ...panelHeaders(), ...(o.headers || {}) }, cache: "no-store" };
  const bytes = hasBody && (body instanceof Blob || body instanceof ArrayBuffer || ArrayBuffer.isView(body));
  if (bytes) {
    // a picture, a file: sent as it is (a raw route's)
    init.body = body;
    if (!Object.keys(init.headers).some((k) => k.toLowerCase() === "content-type"))
      init.headers["Content-Type"] = (body instanceof Blob && body.type) || "application/octet-stream";
    if (o.keepalive && (body instanceof Blob ? body.size : body.byteLength) < 60000) init.keepalive = true;
  } else if (hasBody) {
    init.body = JSON.stringify(body);
    init.headers["Content-Type"] = "application/json";
    if (o.keepalive && init.body.length < 60000) init.keepalive = true; // (the browser lets 64 KiB outlive a page)
  } else if (o.keepalive) init.keepalive = true;
  const r = await fetch(apiUrl(path, o.query), init);
  const text = await r.text();
  const json = /json/.test(r.headers.get("content-type") || "");
  let got = text;
  if (json) {
    try {
      got = text ? JSON.parse(text) : null;
    } catch {
      got = text;
    }
  }
  if (!r.ok) throw failed(r.status, json ? got : null, text);
  return r.status === 204 || text === "" ? null : got;
}
/** Its backend's Response.stream: its frames as they come -- over the panel's own connection, where its hello lists
 * `requests.stream` (each frame an item {head, data}: no HTTP connection held for it, of the six a browser keeps to the
 * app's origin), else over a request of its own (the protocol's FrameReader). */
function frames(path, query) {
  if (link.isOpen && link.calls && link.calls.includes("requests.stream")) {
    const q = Object.fromEntries(Object.entries(query || {}).filter(([, v]) => v !== undefined && v !== null));
    return sockStream("requests.stream", { path: String(path).replace(/^\/+/, ""), query: q });
  }
  return makeStream((item, end) => {
    const ctl = new AbortController();
    (async () => {
      const r = await fetch(apiUrl(path, query), { headers: panelHeaders(), cache: "no-store", signal: ctl.signal });
      if (!r.ok) {
        const text = await r.text();
        let got = null;
        try {
          got = JSON.parse(text);
        } catch {
          /* not JSON */
        }
        throw failed(r.status, got, text);
      }
      const reader = r.body.getReader();
      const frames = new FrameReader();
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        for (const f of frames.push(value)) item(f);
      }
      if (!frames.whole) throw failure("invalid", `${path}: its frames were cut off`);
    })().then(
      () => end(null),
      (e) => end(e && e.name === "AbortError" ? null : e),
    );
    return () => ctl.abort();
  });
}
/** Whether this platform serves `name` here -- named as the object has it (camelCase, "ui.nativePlace") or as the
 * definition does ("ui.native_place") -- the panel's connection's calls (its hello), and the page's `ui` calls (the
 * page's hello) -- or, a page from before it said, each `ui` call but the desktop app's where it is not. A system
 * call, "system.<part>.<what>": its connection's hello lists it (the page's hello, one of the page's: layout.*), to an
 * app of Lighthouse's own alone. */
function has(name) {
  const n = definitionName(name);
  const socketCalls = link.calls;
  if (n.startsWith("system.")) {
    const s = SYSTEM[n.slice(7)]; // the page's own (where "panel") in the page's hello; the rest, the connection's
    if (!s) return false;
    return s.where === "panel"
      ? !!pageCalls && pageCalls.includes(n.slice(7))
      : !!socketCalls && socketCalls.includes(n.slice(7));
  }
  if (n.startsWith("ui.")) {
    if (pageCalls) return pageCalls.includes(n) || (n === "ui.on_message" && !!socketCalls && socketCalls.includes(n));
    if (!(n in CALLS)) return false;
    if (n.startsWith("ui.native_")) return kit.native;
    if (n.startsWith("ui.spelling_")) return kit.spelling;
    return true;
  }
  return socketCalls ? socketCalls.includes(n) : false;
}
/** What events.on follows the connection by: open now, and told once it opens again. */
const reopening = {
  get isOpen() {
    return link.isOpen;
  },
  whenOpen(fn) {
    const again = () => {
      sockOpened.delete(again);
      fn();
    };
    sockOpened.add(again);
    return () => sockOpened.delete(again);
  },
};
const lighthouse = build();

// -- what the page tells the panel

function applyTheme(t) {
  const root = document.documentElement;
  root.style.colorScheme = t.mode;
  root.dataset.agTheme = t.mode;
  for (const [k, v] of Object.entries(t.vars || {})) root.style.setProperty(k, v);
}

// WHAT SHOWS OF THE PANEL while a bar beside it is dragged (the page's features/layout/stretch.ts): its frame held larger
// than its pane, so the page needn't wait for it at each move, and its pane showing part of it -- the panel laid out to
// that part, at its place in the frame: the page's root that large, there (against the frame's end where its pane
// grows and shrinks at its start, `endX`/`endY`), what is placed within the page placed within it. Its place in the
// frame is the frame's own size less the part's (100vw, 100vh), so it stays right as the frame takes its pane's size.
// None: as the panel lays itself out.
const VISIBLE = ["position", "width", "height", "margin-left", "margin-top", "contain"];
let visibleWas = null; // (the root's own style of each, given back)
function showVisible(v) {
  const s = document.documentElement.style;
  if (!v) {
    if (visibleWas)
      for (const k of VISIBLE) {
        if (visibleWas[k]) s.setProperty(k, ...visibleWas[k]);
        else s.removeProperty(k);
      }
    visibleWas = null;
    return;
  }
  if (!visibleWas)
    visibleWas = Object.fromEntries(
      VISIBLE.map((k) => [k, s.getPropertyValue(k) ? [s.getPropertyValue(k), s.getPropertyPriority(k)] : null]),
    );
  const w = Math.round(Number(v.w) || 0),
    h = Math.round(Number(v.h) || 0);
  s.setProperty("position", "relative", "important");
  s.setProperty("contain", "layout", "important");
  s.setProperty("width", `${w}px`, "important");
  s.setProperty("height", `${h}px`, "important");
  s.setProperty("margin-left", v.endX ? `calc(100vw - ${w}px)` : "0px", "important");
  s.setProperty("margin-top", v.endY ? `calc(100vh - ${h}px)` : "0px", "important");
}

window.addEventListener("message", (ev) => {
  if (ev.source !== window.parent || ev.origin !== HOST) return;
  const m = ev.data;
  if (!m || m.ag !== MARK) return;
  if (m.re !== undefined) {
    page.answered(m, ev.ports && ev.ports.length ? ev.ports[0] : undefined); // (a popup's port)
    return;
  }
  switch (m.push) {
    case "theme":
      applyTheme(m.value);
      tellLocal("ui.theme", m.value);
      break;
    case "selection":
      tellLocal("ui.selection", m.value);
      break;
    case "actors":
      kit.actors = m.value || null;
      if (kit.actorsAllowed && kit.actors) tellLocal("ui.actors", groupActors(kit.actors));
      if (kit.pane && kit.actors) tellLocal("ui.all_actors", allActors(kit.actors));
      break;
    case "pane":
      if (kit.pane) tellLocal("ui.pane", m.value || null);
      break;
    case "still":
      tellLocal("ui.native_stills", m.value || {});
      break;
    case "mode":
      tellLocal("ui.mode", m.value);
      break;
    case "corner":
      document.documentElement.style.setProperty("--ag-corner", `${Number(m.value) || 0}px`);
      break;
    case "popup":
      popupEvent(m.value || {});
      break;
    case "opened":
      if (POPUP && ev.ports && ev.ports.length) popupOpened(m.value || {}, ev.ports[0]);
      break;
    case "released": // (1.4) the button let go where the frame never heard it: every press followed ended
      endPresses();
      break;
    case "visible":
      showVisible(m.value || null);
      post({ op: "_visible", args: { n: m.n } }); // (shown so: the page may hold the frame larger now)
      break;
  }
});

window.addEventListener("keydown", (ev) => {
  if (ev.defaultPrevented || !(ev.key === "Escape" || ev.metaKey || ev.ctrlKey)) return;
  if (ev.key === "Meta" || ev.key === "Control") return;
  post({
    op: "_key",
    args: { key: ev.key, code: ev.code, meta: ev.metaKey, ctrl: ev.ctrlKey, shift: ev.shiftKey, alt: ev.altKey },
  });
});

// a press anywhere in the panel -- also one the panel's own code stops -- told to the page, which never hears it, with
// where (a press on a popup's anchor leaves it open)
window.addEventListener(
  "pointerdown",
  (ev) => {
    lastPress = ev.target instanceof Element ? { el: ev.target, id: ev.pointerId } : null;
    pointerAt(ev.clientX, ev.clientY, true);
    if (HOST && window.parent !== window) post({ op: "_pressed", args: { x: ev.clientX, y: ev.clientY } });
  },
  true,
);

let connecting = null;
let drawnTold = false;
/** The page told, once, that the panel's page is drawn: two frames after it first connected -- the page's theme on it,
 * what the panel drew as it connected painted -- the page keeping its frame out of sight till then, so none of it is
 * seen in its own colours first (the platform's features/apps/host.ts: at most a while). A frame never drawn (its
 * page out of sight): told a little later anyway. */
function drawnOnce() {
  if (drawnTold) return;
  drawnTold = true;
  let done = false;
  const tell = () => {
    if (done) return;
    done = true;
    post({ op: "_drawn", args: {} }); // (told, not asked: nothing to answer)
  };
  requestAnimationFrame(() => requestAnimationFrame(tell));
  setTimeout(tell, DRAWN_LATER);
}
/** ms after it connected that the page is told the panel is drawn, its frames not drawn by then */
const DRAWN_LATER = 150;
/** Connected: to the page around the panel (the instance it shows, the theme, the selection, its agents), and over
 * the panel's own connection -- whose id the page is told, to hand the panel what it asks of it. The two at once: the
 * connection opened as the page is said hello to (each a wait of its own, on a main thread the page and other panels
 * may share), and connected once both have answered -- the page told the connection's id, not waited for. The page's
 * hello refused, or never answered: the connection closed. */
function connect() {
  if (connecting) return connecting;
  if (!HOST || window.parent === window)
    return Promise.reject(new Error("not in the platform: an app's panel is opened there"));
  if (POPUP) return (connecting = connectPopup());
  const opening = link.start();
  connecting = call("_hello", { protocol: PROTOCOL })
    .then(async (got) => {
      if (!compatible(got.protocol, PROTOCOL)) {
        throw new Error(
          `the platform speaks protocol ${got.protocol}, this panel's kit ${PROTOCOL}: reload the platform`,
        );
      }
      info = Object.freeze({ ...got.instance });
      kit.native = !!got.native;
      kit.spelling = !!got.spelling;
      pageCalls = Array.isArray(got.calls) ? got.calls.map(String) : null;
      if (got.mode) now["ui.mode"] = got.mode;
      if (got.corner !== undefined)
        document.documentElement.style.setProperty("--ag-corner", `${Number(got.corner) || 0}px`);
      kit.actors = got.actors || null;
      kit.actorsAllowed = !!got.actors && !got.pane; // (the page's hello has them for an app asking `actors`)
      now["ui.actors"] = groupActors(kit.actors);
      // an agent pane's (the page's hello says which it shows): its agent and view, and every group's actors
      kit.pane = !!got.pane;
      now["ui.pane"] = got.pane || null;
      now["ui.all_actors"] = kit.pane ? allActors(kit.actors) : null;
      now["ui.selection"] = got.selection || null;
      if (got.theme) {
        now["ui.theme"] = got.theme;
        applyTheme(got.theme);
      }
      // its own connection: once it is open, ready; refused (an instance the platform doesn't know, a server without
      // WebSockets), the page's calls answered still, and the connection tried again till it opens
      await opening;
      drawnOnce(); // (what the panel draws as it connects, after this, drawn by then too)
      return lighthouse;
    })
    .catch((e) => {
      connecting = null;
      // no panel the page vouches for: its connection closed (one under way closed as its hello comes), and another
      // made for a later connect
      link.close();
      link = newLink();
      throw e;
    });
  return connecting;
}
/** A popup's frame connected: to the page (the theme, the calls it serves), then -- once the page opens it -- bound
 * to its opener's instance, `lighthouse.popup` its own. No connection of its own (it is no panel of the instance). */
function connectPopup() {
  return call("_hello", { protocol: PROTOCOL, popup: true })
    .then(async (got) => {
      if (!compatible(got.protocol, PROTOCOL)) {
        throw new Error(
          `the platform speaks protocol ${got.protocol}, this panel's kit ${PROTOCOL}: reload the platform`,
        );
      }
      kit.spelling = !!got.spelling;
      pageCalls = Array.isArray(got.calls) ? got.calls.map(String) : null;
      if (got.theme) {
        now["ui.theme"] = got.theme;
        applyTheme(got.theme);
      }
      const v = await whenOpened;
      info = Object.freeze({ ...(v.instance || {}) });
      BOUND.gatherer = info.group || "";
      BOUND.instance = info.id || "";
      now["ui.selection"] = v.selection || null;
      if (v.theme) {
        now["ui.theme"] = v.theme;
        applyTheme(v.theme);
      }
      queueMicrotask(popupSized);
      return lighthouse;
    })
    .catch((e) => {
      connecting = null;
      throw e;
    });
}
window.Lighthouse = Object.freeze({ connect });
