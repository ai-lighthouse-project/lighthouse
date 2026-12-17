// An actor's state and face as Chat words and draws them -- the same as the page's list (its features/list/status.ts,
// seen.ts, faces.ts), less what only the list knows: whether the reader has looked at an actor since its turn ended
// (its "Finished"), which Chat says as at rest. (Who a message between actors is from is the view's: its `sender`.)
import { avatarSrc } from "@lighthouse/ui/stage/model";
import { sessionStatus } from "../core/model/session";
import { el } from "../core/page/dom";
import { ICONS, strokeIcon } from "../core/page/icons";
import type { PageActor } from "../core/page/types";
import { opened } from "../chat/files-view";

/** An actor's state as the list words it: [its class, its word]. */
export type Status = readonly [string, string];

type Actor = PageActor & { building?: boolean; running?: boolean };

/** The actor's status, as the list says it (its statusOf). */
export const statusOf = (a: Actor): Status =>
  sessionStatus(a.session) ||
  (opened(a as never)
    ? ["running", "Running"]
    : a.status === "asking"
      ? ["asking", "Waiting for you"]
      : a.status === "error"
        ? ["error", "Error"]
        : a.building
          ? ["building", "Building"]
          : (a.status ? a.status === "running" : a.running)
            ? ["running", "Running"]
            : a.status === "background"
              ? ["background", "Background"]
              : a.status === "closed"
                ? ["closed", "Closed"]
                : ["idle", "Idle"]);

/** Its status as its conversation shows it: statusOf's, but a build of its context that runs once its turn is over is
 * ag's work, not its turn's: the status under it. */
export const turnStatus = (a: Actor): Status => {
  const st = statusOf(a);
  return st[0] === "building" &&
    a.building &&
    a.status !== "running" &&
    !sessionStatus(a.session) &&
    !opened(a as never)
    ? statusOf({ ...a, building: false })
    : st;
};

/** An actor's avatar, small, less its harness's mark (the list's crewFace), in its frame (a coordinator agent's in a
 * hexagon); none, the coordinator agents' icon. */
export function crewFace(a: PageActor | null | undefined): HTMLElement {
  const src = avatarSrc(a);
  return src
    ? el("img", {
        class: "crew-face",
        src,
        alt: "",
        draggable: "false",
      })
    : el("span", { class: "crew-face none", "aria-hidden": "true" }, strokeIcon(ICONS.crew, 12));
}
