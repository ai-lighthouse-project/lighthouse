// The page around the panel (lighthouse.js): who it is -- its origin, the only one listened to and posted to -- what the
// panel's frame is bound to, and the panel's calls of it, by postMessage (@lighthouse/protocol's page.ts).
import { MARK, PageCalls } from "@lighthouse/protocol";

const params = new URLSearchParams(location.search);
export const HOST = params.get("host") || ""; // the platform's origin: the only one listened to, and posted to
// a popup's frame (1.3: ui.popup), kept ready by the page: bound to its opener's instance once it is opened
export const POPUP = params.get("popup") === "1";
export const BOUND = { gatherer: params.get("gatherer") || "", instance: params.get("instance") || "" };
// what the page's buttons cover at the panel's top right (the compositor's features/apps/apps.css's .app-x: 28px, 6px
// in, and a 6px gap), the same × as an actor pane's -- with its minimize button before it, where the panel can be
// minimized, as the page says (its "corner")
document.documentElement.style.setProperty("--ag-corner", POPUP ? "0px" : "40px");

// ---------------------------------------------------------------- the page: postMessage

export const post = (m) => window.parent.postMessage({ ag: MARK, ...m }, HOST);
// A call of the page's (`op`: a `ui` call's name, or the kit's own, "_..."): its answer, or a failure after the page's
// wait (a page reloaded or gone between the call and its answer never answers it). (A call over the panel's connection
// fails as the connection closes.)
export const page = new PageCalls((m) => window.parent.postMessage(m, HOST));
export const call = (op, args) => page.call(op, args);
