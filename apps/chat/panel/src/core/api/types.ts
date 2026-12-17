// What the platform's routes answer, by the names the page gives it: the types generated from the server's schema
// (./types.gen.ts: the Python server's models, kept by hand since step 15.12a), so a change of the server's that breaks what the page
// reads fails `tsc` where it is read (application_layer/server/DESIGN.md, B2). Each type's fields, and what each is, are the
// model's: a field always there is required, one sometimes left out optional, one perhaps null `| null`.
import type { components } from "./types.gen";

type Schemas = components["schemas"];

/** A route's answer when it has none to give: its gatherer has no database yet, nothing is stored, or a read failed. */
export type Failed = Schemas["Failed"];

/** Whether an answer is {error}, not what was asked for. */
export const failed = <T extends object>(got: T | Failed): got is Failed => "error" in got;

// ---- the home: /api/home, and the stream's `home`

/** /api/home, and the stream's `home`: every gatherer and its actors, what the reader keeps of them, what each harness
 * is, and what a new session starts from here. */
export type Home = Schemas["Home"];
/** The stream's `home-patch`: the changes that make the home of its base's version the home of its own
 * (application_layer/server/sync; core/api/home-patch.ts makes it). */
export type HomePatch = Schemas["HomePatch"];
/** A record of the home changed, by its kind and id: some of its fields set or unset, put whole, or deleted. */
export type HomeChange = Schemas["HomeChange"];
/** A gatherer, or group, and its actors. */
export type Gatherer = Schemas["Gatherer"];
/** An actor, as the home has it (data.py's), with its session if the platform has one, and its avatar. */
export type Actor = Schemas["Actor"] & { initial_filing?: "pending" | "declined" };
/** A session the platform started or keeps (sessions.py's). */
export type Session = Schemas["Session"];
/** What an actor waits on the user for (data.py's `asking`). */
export type Ask = Schemas["AskView"];
export type AskQuestion = Schemas["AskQuestion"];
export type AskOption = Schemas["AskOption"];
/** The last answer sent from the page to what an actor asked (data.py's `answer`). */
export type Answered = Schemas["AnswerNow"];
/** An actor's model calls failing, retried (data.py's `failing`). */
export type Failing = Schemas["FailingNow"];
/** How a turn stopped short (data.py's `stopped`, files.py's). */
export type Stopped = Schemas["Stopped"];
/** The message a harness put back in its box, stopped before any of its answer came. */
export type TakenBack = Schemas["TakenBack"];
/** An app instance's open notifications (data.py's `app_notices`). */
export type AppNotices = Schemas["AppNotices"];
/** A folder of a gatherer's, or of the gatherers'. */
export type Folder = Schemas["Folder"];
/** A tree of folders: the folders, and where each item is filed. */
export type Folders = Schemas["Folders"];
/** A gatherer's tasks, and the task each item is in. */
export type Tasks = Schemas["Tasks"];
export type Task = Schemas["Task"];
/** What the platform knows of a harness (data.py's `harness_info`, from harness_kit). */
export type HarnessInfo = Schemas["HarnessInfo"];
/** A harness's words for a turn stopped short (harness_kit's `stopped_says`). */
export type StoppedSays = Schemas["StoppedSays"];
/** How a reader answers what a harness asks (harness_kit's `ask_says`). */
export type AskSays = Schemas["AskSays"];

// ---- one actor: /api/agent (the stream's `agent`), /api/context, /api/history, /api/transcript

/** One actor over time (/api/agent, the stream's `agent`): its calls and reads, what is pending, its tasks and builds. */
export type Agent = Schemas["AgentDetail"];
/** A model call ag answered (a read) and its sizes. */
export type Read = Schemas["ReadSizes"];
/** An item of a context, of an actor's history, or pending. */
export type Item = Schemas["Item"];
export type Usage = Schemas["Usage"];
export type UsageEntry = Schemas["UsageEntry"];
export type Build = Schemas["BuildRun"];
export type Llm = Schemas["Llm"];
export type LlmRow = Schemas["LlmRow"];
/** The context a call sent (/api/context). */
export type Context = Schemas["ReadItems"];
/** An actor's own events from a row (/api/history), and an event of it. */
export type History = Schemas["AgentHistory"];
export type HistoryItem = Schemas["HistoryItem"];
/** An actor's transcript (/api/transcript), and an event of it. */
export type Transcript = Schemas["Transcript"];
export type TranscriptItem = Schemas["TranscriptItem"];
/** A part of an event, as the transcript shows it. */
export type Part = Schemas["Part"];

// ---- a turn's files and commands (/api/files), and Chat's view (the stream's `chat`)

/** An actor's turns, and the one shown with its files and commands (/api/files). */
export type Files = Schemas["Files"];
/** A turn: the user's message, what the agent said and did, how it ended. */
export type Turn = Schemas["Turn"];
export type Reply = Schemas["Reply"];
/** What an agent made for the user to look at (@lighthouse/turns' artifacts.ts): a turn's, and the view's whole. */
export type Artifact = Schemas["Artifact"];
/** What the agent does now: a call, or thinking. */
export type Doing = Schemas["Doing"];
/** What an actor's turn is doing, from its calls (Chat's backend's work.ts `summary`). */
export type Work = Schemas["Work"];
/** A turn's latest call, while nothing readable followed it. */
export type CallRun = Schemas["CallRun"];
export type UserMessage = Schemas["UserMessage"];
/** Who a message is from, another actor's or a watch's news (the agent layer's record of its delivery, model/sender.py;
 * one of before, read from its envelope there): a turn's, a message written while it ran, an opening's, what waits. */
export type Sender = Schemas["Sender"];
export type SentMessage = Schemas["SentMessage"];
/** A file a turn touched, and a call of a turn as its commands list it. */
export type TurnFile = Schemas["TurnFile"];
export type Command = Schemas["Command"] & { id?: string };
/** What Chat shows of an actor's conversation (the stream's `chat`: chat_view.py's). */
export type ChatView = Schemas["ChatView"] & { source?: string; history_revision?: string };
export type Opening = Schemas["Opening"];
export type Current = Schemas["Current"];
export type Waits = Schemas["Waits"];

// ---- the History view: what Chat's backend answers (apps/chat/backend/src/history/: history/outline, history/search),
// and one event in parts (agents.event_parts, /api/event)

/** An event of the outline: light, its text cut short. */
export interface OutlineEvent {
  row_id: number;
  channel: string;
  type: string;
  tokens: number;
  at: number | null;
  text: string;
}
/** A task ag found (its build's), from its first row. */
export interface OutlineTask {
  channel: string;
  index: number;
  name: string;
  description: string | null;
  first_row: number;
  last_row: number;
  tokens: number | null;
}
/** How a channel's latest build of its own history stands, and the user messages since. */
export interface BuildState {
  since: number;
  build_id?: number | null;
  status?: string | null;
  started?: number | null;
  finished?: number | null;
  error?: string | null;
  reason?: string | null;
}
/** A gatherer's events after a row, the tasks ag made of them, each channel's latest build. */
export interface Outline {
  events: OutlineEvent[];
  tasks: OutlineTask[];
  builds: Record<string, BuildState>;
  more: boolean;
}
/** What a search of a history found: each matching row's snippet, and whether there were more. */
export interface Search {
  hits: { row_id: number; snippet: string }[];
  more: boolean;
}
export type Event = Schemas["EventInParts"];

// ---- the apps: /api/apps, the Apps page's /api/apps/catalog

/** The apps found, and a gatherer's open instances, the agents attached to each, its tasks (/api/apps). */
export type Apps = Schemas["Apps"];
/** An app found, as the host lists it. */
export type AppListed = Schemas["AppListed"];
/** An app's open instance. */
export type Instance = Schemas["Instance"];
/** The Apps page (/api/apps/catalog), and an app as it lists it. */
export type Catalog = Schemas["Catalog"];
export type CatalogApp = Schemas["CatalogApp"];
/** One of an app's own settings (its manifest's [[settings]]), with its value now. */
export type AppSetting = Schemas["AppSetting"];
export type InstalledApp = Schemas["InstalledApp"];
export type Broken = Schemas["Broken"];
/** An app copied aside and checked by the server (/api/apps/stage), to be installed or discarded. */
export type Staged = Schemas["Staged"];
/** An agent's asking to install, update or uninstall an app, as the home lists them. */
export type AppRequest = Schemas["AppRequest"];
/** What "+" on an actor or a task does with an app (app_policy.py). */
export type OnTask = NonNullable<CatalogApp["on_task"]>;
