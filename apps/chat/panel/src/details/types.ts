// What the Details panel draws from (application_layer/server/DESIGN.md, A5): what ag recorded of an actor's calls
// (data.py's `agent`: agents.view's detail, followed by agent.ts), the context one of them sent (agents.context:
// data.py's `context`), and what the page hands it for the actor (DetailsFeed) -- the actor as the home has it, the
// history's other views. The shapes are the server's routes' still (core/api/types.ts), the same values.
import type { ExecutorAt, MachineSeen } from "@lighthouse/ui/home/executors";
import type * as api from "../core/api/types";
import type { Home } from "../core/api/types";

// What ag recorded of an actor's calls and the context one sent, as generated from the server's schema
// (core/api/types.ts).
export type { Build, Context, HistoryItem, Item, Llm, LlmRow, Usage, UsageEntry } from "../core/api/types";

/** A model call ag answered (a read) and its sizes -- with `counted_tokens`, ag's count of all it sent, made by the page
 * as it takes the actor (data.js's takeAgent). */
export type Read = api.Read & { counted_tokens?: number | null };

/** What ag recorded of an actor's calls (data.py's `agent`), its reads as the page has them. */
export type Agent = Omit<api.Agent, "reads"> & { reads: Read[] };

/** The actor as the home has it. */
export type ActorInfo = api.Actor;

/** A view of the history the panel offers (`more`: chat/views.js's). */
export interface ViewChoice {
  id: string;
  name: string;
  description?: string;
  icon?: string;
}

/** (step 25.4) An app given to the agent, as the page tells it (ui.pane's `own`): its instance and app, what it is
 * called (as the list says it), its app's label and mark, whether it opens in a panel. */
export interface GivenApp {
  id: string;
  app: string;
  title: string;
  label: string;
  mark: string | null;
  panel: boolean;
}
/** (step 25.4) What the agent is made of and given, as the page tells it with its pane (ui.pane's `own`, read off the
 * home): its executor by the executor rule (`via` "own": its own window), the machines it can be moved to (This Mac
 * first), the other apps given to it. */
export interface AgentOwn {
  executor: ExecutorAt;
  machines: MachineSeen[];
  apps: GivenApp[];
}

/** What the page hands the panel for the actor it is drawn for (`key`). */
export interface DetailsFeed {
  key: string;
  info: ActorInfo;
  /** (step 25.4) what the agent is made of and given (none: the page has not said, or there is none to tell) */
  own?: AgentOwn | null;
  /** what ag recorded of its calls, as the page has it (null: not loaded; {error}: there was none to give) */
  agent: Agent | api.Failed | null;
  /** its calls waited for now, none yet: said so, not that there are none */
  loading?: boolean;
  home: Home | null;
  snapshot: boolean;
  /** the history's other views, and the one shown */
  views: ViewChoice[];
  current: string;
  /** when the page draws it (seconds): a build still running lasts until then */
  now: number;
  /** what the agent made for the user to look at in all its turns, the latest said first (Chat's view's `artifacts`) */
  artifacts?: api.Artifact[];
}

/** What the panel calls of the page. */
export interface DetailsHost {
  /** a view picked: shown in place of the chat, the panel closed */
  showView(id: string): unknown;
  /** (step 25.4) the agent's own executor moved to `machine` (`local`: This Mac), at `folder` there (agents.executor):
   * rejected with why not */
  moveExecutor?(machine: string, folder: string): Promise<unknown>;
  switchHarness?(harness: string): Promise<unknown>;
  /** (step 25.4) an app given to the agent shown: instance `id` of `app`, in its panel */
  openApp?(app: string, id: string): void;
  /** (step 35) the agent put in group `to` ("self:": on its own), where it is filed still (tree.regroup): rejected with
   * why not */
  regroup?(to: string): Promise<unknown>;
}
