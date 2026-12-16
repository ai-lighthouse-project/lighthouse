// THE TYPES OF THE START PIECES (starts.ts's): the form for a new actor under a folder's line (`Adding`), a start box
// the panel draws and runs (`StartBox`), and what a "+" button opens (`PopWhat`: a menu, or a box).
import type { StartBoxWire } from "../list/card-wire";
import type { MenuInfo } from "../list/host";

/** The form for a new actor under the line of the folder it starts in (state.adding; `folder` null: the list's top): its
 * group, the directory, the harness, where it runs and runs its commands (34b; none: this home), why not. */
export interface Adding {
  gatherer: string;
  folder: number | null;
  cwd?: string;
  harness?: string;
  /** (34b) where it runs, and where its commands run (StartWhere's) */
  machine?: string;
  commands?: string;
  error?: string;
}
/** A box a start asks first: what it draws, and what a harness chosen starts (thrown: why not, said in it). */
export interface StartBox {
  wire: StartBoxWire;
  go(harness: string, dir: string, machine?: string, folder?: string): Promise<unknown>;
}
/** What a start button opens: a menu, or a box. */
export type PopWhat = { menu: MenuInfo } | { box: StartBox };
