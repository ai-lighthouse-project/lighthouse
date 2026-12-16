// (1.29, instances.retitle) What an instance shows now, said by its own app as it changes (a Browser's page): its
// title, which the Dock's menu and the list name it by (under the user's name for it, where they gave one). Kept while
// it runs here, never recorded: a record each time a page changes would grow its group's records with what is worth
// nothing once it closes, and the title its `open` gives is the one it has again as it opens.
import type { Instance } from "../interfaces/relationships.ts";
import { cut, oneLine } from "../shared/text.ts";

export const TITLE_CHARS = 120; // the longest title an app says an instance shows
export const DETAIL_CHARS = 200; // and the longest line more (a page's address)

/** What retitles the instances `held` (Instances' `retitle`): instance `id` titled `title` -- one line, TITLE_CHARS at
 * most; "": none, its app's label shown -- with `detail` its line more (DETAIL_CHARS at most; none, "": its folder
 * shown there), and its group's home told again (`told`) -> it, retitled; null: none open here. */
export function retitler(held: Map<string, Instance>, told: (group: string) => void) {
  return (id: string, title: unknown, detail?: unknown): Instance | null => {
    const i = held.get(id);
    if (!i) return null;
    const line = (v: unknown, most: number) => cut(oneLine(typeof v === "string" ? v : ""), most).trim();
    const text = line(title, TITLE_CHARS),
      more = line(detail, DETAIL_CHARS);
    if (text === i.title && more === (i.detail ?? "")) return i;
    const now: Instance = { ...i, title: text, detail: more || undefined };
    held.set(id, now);
    try {
      told(now.gatherer);
    } catch {
      // the home has it as it is next read all the same
    }
    return now;
  };
}

/** Its line more, as the page lists an instance (the home's `instances`): none where its app said none. */
export const saidMore = (i: Instance): { detail?: string } => (i.detail ? { detail: i.detail } : {});
