// Details, and the Messages view's feed (features/details/): what the page's shell asks of them.
import type { PageActor, PageHome } from "../page/types";
import type { ChatViewDef } from "./chat";

/** What the Details panel is drawn for: a pane's actor. */
export interface DetailsFeed {
  key: string | null;
  info: PageActor | Record<string, never>;
  /** (step 25.4) what the agent is made of and given (ui.pane's `own`) */
  own?: unknown;
  agent: unknown;
  home: PageHome | null;
  snapshot: boolean;
  views: Pick<ChatViewDef, "id" | "name" | "description" | "icon">[];
  current: string;
  now: number;
}

export interface Details {
  /** ag's count of all each call sent */
  counted(reads: unknown[]): void;
  /** the actors whose Details are shown (a read picked on another's let go of) */
  detailsShown(keys: string[]): void;
  /** the read Details shows of an actor's calls: the one picked, else the latest */
  shownRead(agent: { reads?: unknown[] } | null, actor: string): number | null;
  /** that read's context, fetched */
  loadContext(gatherer: string, readId: number | null): Promise<void>;
  /** the panel, for a pane's actor: the same node from draw to draw */
  drawDetails(
    feed: DetailsFeed,
    host: {
      showView(id: string): void;
      moveExecutor?(machine: string, folder: string): Promise<unknown>;
      openApp?(app: string, id: string): void;
    },
  ): HTMLElement;
  /** the history's feed (the Messages view's) as it is now */
  events(): { key?: unknown; last_row?: unknown; pending?: unknown } | null;
  /** the actors the panes show (their keys): each one's detail -- what ag recorded of its calls -- followed through the
   * page's `lighthouse`, handed to `took` as it comes (and as the agent changes); those no longer shown let go of */
  followAgents(actors: readonly string[], took: (actor: string, agent: unknown) => void): void;
  /** an actor's detail: the newest come, else the first once it comes (null: none came in time) */
  agentOf(actor: string): Promise<unknown>;
}

export const details = {} as Details;
