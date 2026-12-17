// Chat's panel: the agent pane, in a frame of its own on the app's origin (apps/chat; DESIGN.md, "The end", step 4c).
// Connected first (the panel kit's `lighthouse`, /_lighthouse/lighthouse.js: bound to no instance -- the agent slot's), then its
// parts filled (core/features/: what each does for the others) and its hosts linked (frame/link.ts: what Chat and its
// views take of what is around them), each part started as the page started them, its one React root drawn, and what
// the page tells it followed (frame/ui.ts: ui.pane -- the agent it shows -- the theme, its mode, the actors).
import "@lighthouse/ui/old-keys"; // first: the keys this browser kept under the old name moved, before any is read
import "./styles";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import type { LighthouseGlobal } from "@lighthouse/kit/lighthouse";
import { startClocks } from "@lighthouse/ui/clocks";
import { setAvatarOrigin } from "@lighthouse/ui/stage/model";
import { markdown, replyBlocksFrom, setMarkOrigin } from "@lighthouse/ui/md";
import { lighthouse, provide, type PanelLighthouse } from "./core/features";
import { Mounts } from "./core/ui/mounts";
import { provideChat } from "./chat/provide";
import { harnessFacts } from "./chat/harnesses";
import { provideDetails } from "./details/provide";
import { provideTranscript } from "./transcript/provide";
import { provideTerminal } from "./terminal/provide";
import { start as startChatViews } from "./chat/views";
import { start as startTerminal } from "./terminal/terminal";
import { start as startFilesView } from "./chat/files-view";
import { start as startHistory } from "./history/history";
import { start as startOwnViews, loadOwnViews } from "./chat/own-views";
import { chatView } from "./chat/views";
import { provideShell, start as startFrame } from "./frame/frame";
import { linkChat, linkViews } from "./frame/link";
import { startFiles } from "./frame/links";
import { forChat } from "./frame/pane";
import { HOST } from "./frame/shim";
import { startPopup } from "./chat/mini/popup";

declare global {
  interface Window {
    Lighthouse?: LighthouseGlobal;
  }
}

/** A popup's page (`?popup=1`: the card of a minimized pane's lines, chat/mini/card.ts): opened by the page, drawn from
 * what the panel that opened it hands it. */
async function bootPopup(): Promise<void> {
  setAvatarOrigin(HOST);
  setMarkOrigin(HOST);
  document.body.classList.add("chat-popup");
  document.getElementById("pane-here")?.remove();
  const node = document.createElement("div");
  node.className = "mh-card popup";
  node.setAttribute("role", "dialog");
  node.setAttribute("aria-label", "The conversation");
  document.body.prepend(node);
  const g = (await window.Lighthouse!.connect()) as PanelLighthouse;
  provide(lighthouse, g);
  linkChat(); // (what the card draws with: the icons, the words)
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  if (g.popup) startPopup(g.popup, createRoot(node), node);
  startClocks(); // (its lines' "3m ago", counting)
}

/** What the browser tests, and a reader at the console, reach of the panel: its markdown (as the page's agPage). */
const agChat = Object.freeze({ ui: Object.freeze({ markdown }) });
declare global {
  interface Window {
    agChat: typeof agChat;
  }
}

async function boot(): Promise<void> {
  setAvatarOrigin(HOST); // (the avatars and the apps' marks are the platform's)
  setMarkOrigin(HOST);
  window.agChat = agChat;
  const root = createRoot(document.getElementById("app")!);
  flushSync(() => root.render(<Mounts />));
  const g = (await window.Lighthouse!.connect()) as PanelLighthouse;
  provide(lighthouse, g);
  provideShell();
  provideChat();
  provideDetails();
  provideTranscript();
  provideTerminal();
  linkChat();
  replyBlocksFrom(() => harnessFacts()?.harness_info || {});
  startFiles(); // (a message's pictures of files and its paths, read from its agent's machine)
  const p = startFrame();
  linkViews(() => chatView(forChat(p)).id === "history");
  startChatViews();
  startTerminal();
  startFilesView();
  startHistory();
  startOwnViews();
  startClocks(); // (the times that count -- "last activity 3s ago · 2m 05s so far" -- set every second, nothing redrawn)
  void loadOwnViews();
}

void (new URLSearchParams(location.search).get("popup") === "1" ? bootPopup() : boot()).catch((e: unknown) => {
  const main = document.getElementById("main");
  if (main) main.textContent = `Chat could not start: ${(e as Error).message || e}`;
  console.error(e);
});
