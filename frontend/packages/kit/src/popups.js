// The panel kit's popups (protocol 1.3: lighthouse.ui.popup): a panel's side -- each popup it has open, and the pointer on
// its anchor -- and a popup's own page's side -- opened by the page, its height told as it changes (lighthouse.js's
// "POPUPS").
import { raiseApart } from "@lighthouse/protocol";
import { call, post, POPUP } from "./page.js";

/** A port's messages to `fns`, each registered; those that came before the first was, held for it. */
function portEnd(port) {
  const fns = new Set(),
    early = [];
  port.onmessage = (ev) => {
    if (!fns.size) return early.push(ev.data);
    for (const fn of [...fns]) {
      try {
        fn(ev.data);
      } catch (e) {
        raiseApart(e);
      }
    }
  };
  return {
    post(m) {
      port.postMessage(m);
    },
    on(fn) {
      if (typeof fn !== "function") throw new TypeError("a function, please");
      fns.add(fn);
      for (const m of early.splice(0)) {
        try {
          fn(m);
        } catch (e) {
          raiseApart(e);
        }
      }
    },
  };
}

// THE PANEL'S SIDE: each popup it has open, by the page's id for it -- its anchor (for the pointer on it, a hover
// popup's), and what its handle is told
const popups = new Map();
const pointer = { x: -1, y: -1, in: false };
const inRect = (r, x, y) => !!r && x >= r.x && y >= r.y && x < r.x + r.w && y < r.y + r.h;
/** lighthouse.ui.popup: the page asked, its answer a handle (LighthousePopup) on the port it hands this panel. */
export async function openPopup(name, opts) {
  const o = opts || {};
  if (typeof name !== "string" || !name)
    throw new TypeError("lighthouse.ui.popup: its name, one of the manifest's [panel] popups");
  if (o.close !== undefined && o.close !== "hover" && o.close !== "press")
    throw new TypeError('lighthouse.ui.popup: close "press" (the default) or "hover"');
  const anchor = o.anchor
    ? { x: +o.anchor.x || 0, y: +o.anchor.y || 0, w: +o.anchor.w || 0, h: +o.anchor.h || 0 }
    : null;
  const args = { name, ...(anchor ? { anchor } : {}) };
  for (const k of ["place", "width", "height", "close"]) if (o[k] !== undefined) args[k] = o[k];
  const got = await call("ui.popup", args);
  const id = String(got.id);
  const end = portEnd(got.port);
  const placed = new Set(),
    closedFns = new Set();
  let side = got.side || "below",
    closed = false,
    settle;
  const done = new Promise((resolve) => {
    settle = resolve;
  });
  const handle = {
    get name() {
      return name;
    },
    get side() {
      return side;
    },
    get closed() {
      return closed;
    },
    get done() {
      return done;
    },
    post(m) {
      if (!closed) end.post(m);
    },
    onMessage(fn) {
      end.on(fn);
      return handle;
    },
    onPlace(fn) {
      if (typeof fn === "function") placed.add(fn);
      return handle;
    },
    onClose(fn) {
      if (typeof fn === "function") closedFns.add(fn);
      return handle;
    },
    close() {
      if (!closed) call("_popup_close", { id }).catch(() => {});
    },
  };
  const mine = {
    anchor: anchor,
    hover: o.close === "hover",
    on: null,
    place(v) {
      side = v.side || side;
      for (const fn of [...placed]) {
        try {
          fn(v);
        } catch (e) {
          raiseApart(e);
        }
      }
    },
    closed(why) {
      if (closed) return;
      closed = true;
      popups.delete(id);
      try {
        got.port.close();
      } catch {
        /* gone */
      }
      settle(why);
      for (const fn of [...closedFns]) {
        try {
          fn(why);
        } catch (e) {
          raiseApart(e);
        }
      }
    },
  };
  popups.set(id, mine);
  hoverSay(id, mine);
  return handle;
}
/** What the page tells of a popup of this panel's: placed (again), or closed and why. */
export function popupEvent(v) {
  const p = popups.get(String(v.id));
  if (!p) return;
  if (v.event === "placed") p.place(v);
  else if (v.event === "closed") p.closed(String(v.why || "closed"));
}
/** A hover popup's: whether the pointer is on its anchor, told the page as it changes (the page knows when it is on
 * the popup, and closes it a moment after it is on neither). */
function hoverSay(id, p) {
  if (!p.hover) return;
  const on = pointer.in && inRect(p.anchor || { x: 0, y: 0, w: innerWidth, h: innerHeight }, pointer.x, pointer.y);
  if (on === p.on) return;
  p.on = on;
  post({ op: "_popup_hover", args: { id, on } });
}
let onPopup = false;
export const pointerAt = (x, y, inside) => {
  pointer.x = x;
  pointer.y = y;
  pointer.in = inside;
  for (const [id, p] of popups) hoverSay(id, p);
  // a popup's own page: whether the pointer is on it, told the page as it changes (a hover popup stays while it is)
  if (POPUP && popupSelf && inside !== onPopup) {
    onPopup = inside;
    post({ op: "_popup_hover", args: { on: inside } });
  }
};
window.addEventListener("pointermove", (ev) => pointerAt(ev.clientX, ev.clientY, true), true);
window.addEventListener("mouseout", (ev) => {
  if (!ev.relatedTarget) pointerAt(-1, -1, false);
}); // (out of the frame)

// THE POPUP'S SIDE: opened by the page (its "opened" push, with the popup's end of the port), its height told as its
// page's changes
export let popupSelf = null;
let opened = null;
export const whenOpened = new Promise((resolve) => {
  opened = resolve;
});
export function popupOpened(v, port) {
  if (popupSelf) return;
  const end = portEnd(port);
  popupSelf = Object.freeze({
    name: String(v.name || ""),
    post(m) {
      end.post(m);
    },
    onMessage(fn) {
      end.on(fn);
      return popupSelf;
    },
    close() {
      call("_popup_close", {}).catch(() => {});
    },
  });
  opened(v);
}
/** Its page's height, as tall as its body is (its margins too): the page sizes the popup's frame to it -- told first
 * once its page has drawn what it opened with (a ResizeObserver's first look, at the next frame). */
export function popupSized() {
  let told = -1;
  const tell = () => {
    const b = document.body;
    if (!b) return;
    const cs = getComputedStyle(b);
    const h = Math.ceil(
      b.getBoundingClientRect().height + (parseFloat(cs.marginTop) || 0) + (parseFloat(cs.marginBottom) || 0),
    );
    if (h === told) return;
    told = h;
    post({ op: "_popup_size", args: { h } });
  };
  if (typeof ResizeObserver === "undefined") return tell();
  if (document.body) new ResizeObserver(tell).observe(document.body);
}
