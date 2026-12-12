import { isApp, isTask, parse } from "../../core/model/keys";
import { frames } from "../../core/page/frames";
import { state } from "../../core/page/state";
import { useHome } from "../../core/store/home";
import { layout as savedLayout } from "../../core/store/layout";
import { agentApp, framedPane } from "./chat-frames";
import { workPlacer } from "./work-area";

function target() {
  const saved = savedLayout();
  const tab = saved.tabs.find((t) => t.id === saved.current);
  // A multi-pane layout restores which actor belongs in the main pane along with its geometry.
  if (tab?.tasks.length !== 1 || tab.page || saved.panes?.others.length) return null;
  const task = tab.tasks[0];
  const { group, id } = parse(task);
  const left = saved.tasks[task]?.left;
  if (!group || left?.focusApp || (left?.shut && !left.actors.length)) return null;
  const actor = left?.focus || left?.actors[0] || id;
  if (!actor || isTask(actor) || isApp(actor)) return null;
  return { group, actor, view: left?.views?.[actor] };
}

/** The saved layout can place the pane immediately. Chat loads its history and
 * actor metadata independently, using the saved group and actor as their scope. */
export function restoreChatWhileLoading(): void {
  if (state.home || state.selected || workPlacer?.tabs.showsExplicitBlank() || !agentApp()) return;
  const picked = target();
  if (!picked || (picked.view ?? frames.here.view) !== "files") return;
  const selection: [string, string] = [picked.group, picked.actor];
  state.selected = selection;
  if (picked.view) frames.here.view = picked.view;
  framedPane(frames.here);
  const stop = useHome.subscribe(({ home }) => {
    if (!home) return;
    stop();
    if (state.selected !== selection) return;
    const group = home.gatherers.find((g) => g.name === picked.group);
    if (!group?.agents.some((actor) => actor.channel === picked.actor)) state.selected = null;
  });
}
