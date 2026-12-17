// A POPUP'S PAGE of the Sidebar's (`?popup=1`: the manifest's [panel] popups), loaded and waiting till the page opens
// it: the hover card ("card": popup/card.tsx), a menu of the list's ("menu": popup/menu.tsx) or a start box ("start":
// popup/start.tsx), drawn from what the
// panel that opened it hands it over their port. The list's own modules draw them, handed what is around them as the
// panel's are (frame/page.ts) -- what a press in it does goes back to the panel, which has the connection. Its own
// chunk (main.tsx loads it in a popup's page alone), the card's with it.
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import type { LighthousePopupSelf } from "@lighthouse/kit/lighthouse";
import { setAvatarOrigin } from "@lighthouse/ui/stage/model";
import { setLighthouse } from "../frame/features";
import { framePage } from "../frame/page";
import { setListPage } from "../list/link";
import { startCard } from "./card";
import { startMenu } from "./menu";
import { startBox } from "./start";

export async function bootPopup(connecting: Promise<unknown>): Promise<void> {
  document.documentElement.classList.add("popup");
  document.querySelector("body > .side")?.remove();
  const none = () => {};
  setListPage(framePage(none, none)); // (what draws with the page's marks and words: none of its calls)
  const g = (await connecting) as LighthouseFirstParty & { popup: LighthousePopupSelf | null };
  setLighthouse(g);
  setAvatarOrigin((g as unknown as { origin?: string }).origin || "");
  g.ui.theme((t) => {
    if (t) document.documentElement.dataset.theme = String((t as { mode?: string }).mode || "dark");
  });
  if (!g.popup) return;
  if (g.popup.name === "menu") startMenu(g.popup);
  else if (g.popup.name === "start") startBox(g.popup);
  else startCard(g.popup);
}
