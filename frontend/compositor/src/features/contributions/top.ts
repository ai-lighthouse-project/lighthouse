// THE TOP BAR'S STATUS (protocol 1.4): each item an app's [[status]] shows once it sets its text (status.set), at the
// bar's right end -- its icon, its text, its tip and its app's name on a pointer -- pressed, the command it names run
// ({point: "status", item}); and the command palette's button, where some app lists a command there -- not for the
// page's own "Open <app>" of the overlay's apps alone, each of which has a way in of its own (the Monitor's, the top
// bar's button), so that the button is not on every page. Nothing drawn while none is: the bar as it was.
import { contributionIcon } from "@lighthouse/ui/contribution-icons";
import { KEY_SAID, openPalette } from "./palette";
import { paletteCommands, run } from "./points";
import { contributed } from "./store";

/** The bar's status drawn again in `slot` (#top-status), as what is contributed is now. */
export function drawStatus(slot: HTMLElement | null = document.getElementById("top-status")): void {
  if (!slot) return;
  const items = contributed().status;
  const nodes: HTMLElement[] = items.map((x) => {
    const b = document.createElement(x.command ? "button" : "span");
    b.className = "top-item";
    if (b instanceof HTMLButtonElement) {
      b.type = "button";
      b.addEventListener("click", () => void run(x.app, x.command, { point: "status", item: x.item }));
    }
    b.dataset.app = x.app;
    b.dataset.item = x.item;
    b.title = `${x.label} · ${x.title}${x.tip ? `\n${x.tip}` : ""}`;
    const icon = contributionIcon(x.icon, 13);
    if (icon) b.append(icon);
    const t = document.createElement("span");
    t.className = "top-item-text";
    t.textContent = x.text;
    b.append(t);
    return b;
  });
  if (paletteCommands().some((c) => c.command)) {
    const p = document.createElement("button");
    p.type = "button";
    p.className = "top-palette";
    p.title = `Commands (${KEY_SAID})`;
    p.ariaLabel = "Commands";
    p.append(contributionIcon("search", 14)!);
    p.addEventListener("click", () => openPalette());
    nodes.push(p);
  }
  slot.replaceChildren(...nodes);
}
