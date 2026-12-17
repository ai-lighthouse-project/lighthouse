// ITS ACTOR'S TURN OPENED before ag stored it -- the harness has the message (Chat's view of the conversation: its
// `opening` seen) -- told the page as it comes and goes (ui.set_opened), whose list shows the actor running meanwhile, as
// it did from the page's own pane. Looked at as the pane is drawn.
import { opened } from "../chat/actors";
import { lighthouse } from "../core/features";
import type { Pane } from "../core/page/types";
import { paneKey } from "./pane";

let told: string | null = null; // the actor told opened, if one

/** Pane `p`'s actor's opened turn, told the page if that changed. */
export function tellOpened(p: Pane): void {
  const k = paneKey(p);
  const now = k && opened(k) ? k : null;
  if (now === told) return;
  told = now;
  void lighthouse.system.ui.setOpened(!!now).catch(() => {});
}
