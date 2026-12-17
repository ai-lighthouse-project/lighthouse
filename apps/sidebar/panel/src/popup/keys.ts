// The keys asked of the page for a popup's page (a frame's own script can't take the focus from the page in every
// browser), then `el` given them -- again once the frame has them, and a few times more while its body has them instead
// (WebKit gives a frame the keys a moment after the page asks, its body in focus then, whatever was focused before).
// The frame has them already (a press in it): `el` given them at once, the page asked nothing -- the page focuses a
// frame as a whole, which takes the focus from what has it in here (a name box just opened, blurred: left).
import { lighthouse } from "../frame/features";

let asking = 0;
/** Whether the keys are being asked of the page now: a blur meanwhile is the page focusing this frame, not the
 * reader leaving what had the focus. */
export const askingKeys = (): boolean => asking > 0;

export function takeKeys(el: () => HTMLElement | null | undefined, tries = 12): void {
  const give = () => {
    const n = el();
    if (n && n.isConnected && !n.contains(document.activeElement)) n.focus();
  };
  if (document.hasFocus()) return give();
  window.addEventListener("focus", give, { once: true });
  asking++;
  void lighthouse.ui
    .requestFocus()
    .catch(() => {})
    .then(() => {
      asking--;
      give();
      let n = 0;
      const again = () => {
        if (++n > tries || (document.hasFocus() && document.activeElement !== document.body)) return;
        give();
        setTimeout(again, 50);
      };
      setTimeout(again, 50);
    });
}
