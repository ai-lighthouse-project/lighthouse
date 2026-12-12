// A CLOSE PUT BACK (features/layout/close-back.ts): a screen tab, or a task taken out of one, closed at once as its
// Close was pressed -- its sessions' stops and its apps' closes answered later -- and put back where it was for what
// did not close after all. Pure, as the rest of the layout model (layout.ts).
import { holds, newTabId, type Layout, type Tab } from "./layout";

/** Tab `was`, as it was closed, put back with `tasks` -- what of it did not close, by its tasks' keys now -- those open in
 * no tab since; the tab shown stays the tab shown. Into tab `was.id` where it is still there and holds nothing (the only
 * tab, emptied by the close); or, `into`, beside what it holds now (a task closed out of it); else a tab of its own at
 * place `at` (from 0), `id` its id where `was.id` is taken. Its arrangement (`screen`) and its map are kept only where it
 * all comes back as it was -- the same tasks by the same keys, none of its panels closed (`gone`, those that did) --
 * else its tasks are arranged as they come, and its map is drawn again once it is shown. */
export function putBack(
  l: Layout,
  was: Tab,
  tasks: string[],
  at: number,
  gone: string[] = [],
  into = false,
  id = newTabId(),
): Layout {
  const open = new Set(l.tabs.flatMap((t) => t.tasks));
  const back = tasks.filter((k, i) => !open.has(k) && tasks.indexOf(k) === i);
  if (!back.length) return l;
  const there = l.tabs.find((t) => t.id === was.id);
  if (there && into && holds(there))
    return { ...l, tabs: l.tabs.map((t) => (t === there ? { ...t, tasks: [...t.tasks, ...back] } : t)) };
  const whole = !gone.length && back.length === new Set(was.tasks).size && was.tasks.every((k) => back.includes(k));
  const tab: Tab = {
    ...was,
    id: there && holds(there) ? id : was.id,
    tasks: back,
    screen: whole ? was.screen : null,
    map: whole ? was.map : undefined,
    focus: was.focus && back.includes(was.focus) ? was.focus : back[0],
  };
  if (!whole) delete tab.map;
  if (there && !holds(there)) return { ...l, tabs: l.tabs.map((t) => (t === there ? tab : t)) };
  const tabs = [...l.tabs];
  tabs.splice(Math.max(0, Math.min(at, tabs.length)), 0, tab);
  return { ...l, tabs };
}

/** Actor `c` back in task `key` as it was left (forgetActor undone): opened with it again. */
export function keepActor(l: Layout, key: string, c: string): Layout {
  const was = l.tasks[key]?.left;
  if (!was || was.actors.includes(c)) return l;
  return { ...l, tasks: { ...l.tasks, [key]: { ...l.tasks[key], left: { ...was, actors: [...was.actors, c] } } } };
}
