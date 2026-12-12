import { galaxia } from "../../core/features";
import { isApp, isTask, parse } from "../../core/model/keys";
import { frames } from "../../core/page/frames";
import { state } from "../../core/page/state";
import { layout as savedLayout } from "../../core/store/layout";
import { framedPane } from "./chat-frames";
import { workPlacer } from "./work-area";

function target() {
  const saved = savedLayout();
  const tab = saved.tabs.find((t) => t.id === saved.current);
  if (!tab?.tasks.length || tab.page) return null;
  const task = tab.focus && tab.tasks.includes(tab.focus) ? tab.focus : tab.tasks[0];
  const { group, id } = parse(task);
  const left = saved.tasks[task]?.left;
  if (!group || left?.focusApp || (left?.shut && !left.actors.length)) return null;
  const actor = left?.focus || left?.actors[0] || id;
  if (!actor || isTask(actor) || isApp(actor)) return null;
  return { tab: tab.id, group, actor, view: left?.views?.[actor] };
}

/** A stored layout identifies the pane. Confirm the actor on its normal scoped
 * stream before displaying it. An intervening tab selection supersedes the read. */
export function restoreChatWhileLoading(): void {
  const picked = target();
  if (!picked || state.home || state.selected) return;
  const stream = galaxia.system.agents.view(picked.actor, { group: picked.group, actor: true });
  stream.on((item) => {
    if (!("actor" in item)) return;
    stream.close();
    const now = target();
    if (
      state.home ||
      state.selected ||
      workPlacer?.tabs.showsExplicitBlank() ||
      picked.tab !== now?.tab ||
      picked.group !== now.group ||
      picked.actor !== now.actor
    )
      return;
    if ((item.actor as { channel?: string } | null)?.channel !== picked.actor) return;
    state.selected = [picked.group, picked.actor];
    if (picked.view) frames.here.view = picked.view;
    framedPane(frames.here);
  });
  void stream.done.catch(() => {});
}
