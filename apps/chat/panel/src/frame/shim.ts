// THE PAGE SHIM: what Chat still asks of the page around it that no call of Lighthouse's interface gives yet, a stand-in
// until the step that brings it (DESIGN.md, "The end"), over the page's own messages to the panel (the kit's
// postMessage, MARK; the page answers it for an agent pane alone -- the compositor's features/apps/host.ts):
//
//   appWords(text)   a message an app wrote, drawn with its app's mark and where in the app it came from (a Notes
//                    line's): the installed apps' [asked], their labels and marks, pushed by the page ("apps_said")
//                                                                  -> what the app contributes (step 5)
//   appNotice(sender)  an app's own message (a Sender of `from` "app", protocol 1.10): its notice, by the kinds its
//                    manifest declares ([[messages]], pushed with the rest: chat/notice.ts)
//
// And `say`, a short note in the page (what went wrong: an image not attached, an Esc not taken): the system tier's
// notify.say now, kept here for the code that says it.
import { MARK } from "@lighthouse/protocol";
import { el } from "../core/page/dom";
import { lighthouse } from "../core/features";
import { appMessageOf, noticeOf, type AppMessage, type AppSender, type MessageDef, type Notice } from "../chat/notice";

const params = new URLSearchParams(location.search);
/** The platform's origin: the page around the panel (the kit's HOST). */
export const HOST = params.get("host") || "";

interface SaidApp {
  name: string;
  label: string;
  /** its mark's URL (the platform's), if it has one */
  mark: string | null;
  asked: { when?: string; pattern?: string; otherwise?: string } | null;
  /** (1.10) its [[messages]]: the messages of its own it sends its agents, as Chat draws them */
  messages?: MessageDef[] | null;
}
let apps: SaidApp[] = [];

/** A short note in the page, for a moment (the system tier's notify.say). */
export function say(text: string): void {
  void lighthouse.system.notify.say(String(text)).catch(() => {});
}

/** The app of the installed apps that wrote a message (one holding its [asked] `when`), and its pattern's match. */
function wrote(text: unknown): { app: SaidApp; m: RegExpMatchArray | null } | null {
  if (typeof text !== "string") return null;
  for (const app of apps) {
    const a = app.asked;
    if (!a || !a.when || !text.includes(a.when)) continue;
    let m: RegExpMatchArray | null;
    try {
      m = a.pattern ? text.match(new RegExp(a.pattern)) : null;
    } catch {
      continue;
    }
    return { app, m };
  }
  return null;
}
/** Such a message shown by the user's words alone: the first group of its `pattern` -- under where in the app it came
 * from, with the app's mark, when the pattern has a second group; null, any other message. */
export function appWords(text: unknown): HTMLSpanElement | null {
  const got = wrote(text),
    m = got && got.m;
  if (!got || !m || !m[1]) return null;
  if (!m[2]) return el("span", { class: "tx" }, m[1]);
  const app = got.app;
  return el(
    "span",
    { class: "tx app-said" },
    el(
      "span",
      { class: "app-from" },
      app.mark ? el("img", { src: app.mark, alt: "", draggable: "false" }) : null,
      `From ${app.label} · ${m[2].replace(/\\(.)/g, "$1")}`,
    ),
    el("span", { class: "app-words" }, m[1]),
  );
}
/** (1.10) An app's own message (who it is from, as the view says it) as its notice: its kind's line, from the app's
 * [[messages]] as the page said them. */
export const appNotice = (sender: AppSender): Notice => noticeOf(apps, sender);
/** (1.11) An app's message, by the shape its kind declares (chat/notice.ts's appMessageOf). */
export const appMessage = (sender: AppSender): AppMessage => appMessageOf(apps, sender);
/** The app an actor's role names, as the page said it (its mark on the actor's avatar). */
export const saidApp = (name: string): SaidApp | null => apps.find((a) => a.name === name) || null;

/** What the page pushes the shim: the apps' [asked]. */
export function start(onApps: () => void): void {
  window.addEventListener("message", (ev) => {
    if (ev.source !== window.parent || ev.origin !== HOST) return;
    const m = ev.data as {
      ag?: unknown;
      push?: string;
      value?: unknown;
    } | null;
    if (!m || m.ag !== MARK) return;
    if (m.push === "apps_said") {
      apps = Array.isArray(m.value) ? (m.value as SaidApp[]) : [];
      onApps();
    }
  });
}
