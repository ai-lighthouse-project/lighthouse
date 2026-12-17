// The app manager's data, as apps.catalog and apps.stage answer it (the system tier's `manage_apps`:
// application_layer/server/apps/manage_apps.py, app_catalog.py's `catalog`): an app installed, one of Lighthouse's index
// to install, one staged, one that couldn't load, and an agent's request.

/** What adding the app to an actor or a task does: put in the task, opened at the agent's folder, or not offered. */
export type OnTask = "join" | "folder" | "no";
/** (step 29.4) Where a link to something in an app opens, clicked in the page: a new window, a screen tab, here. */
export type LinksOpen = "window" | "tab" | "here";

/** One of an app's own settings, as its manifest declares it ([[settings]]), with its value now. */
export interface AppSetting {
  name: string;
  label: string;
  type: "string" | "path" | "boolean" | "choice";
  default: unknown;
  description: string;
  choices: string[];
  value: unknown;
}

/** An app as the app manager lists it: installed, of the index, staged, or as an agent's request names it. */
export interface CatalogApp {
  name: string;
  label: string;
  description?: string;
  /** where it is: "home" (installed), "path" (LIGHTHOUSE_APPS_PATH), "lighthouse" (comes with it), "index", "staged",
   * "connected" (step 28: a program Lighthouse did not start, which connected to it) */
  origin?: string;
  /** (step 28) a connected app's: whether it is connected now */
  running?: boolean;
  kind?: string;
  source?: string;
  version?: string;
  mark?: boolean;
  commit?: string;
  installed_at?: unknown;
  access?: string;
  with_agent?: boolean;
  opens_with_agent?: boolean;
  /** (step 29.4) where a link to something in it opens: the reader's choice, else its default */
  links_open?: LinksOpen;
  /** (an app with schedules) its work while none of its windows is open: not kept, kept and running, or kept and
   * stopped from the Dock until it is next opened */
  background?: "off" | "running" | "stopped";
  instances?: string;
  on_task?: OnTask;
  on_task_own?: OnTask;
  on_task_can?: OnTask[];
  tools?: string[];
  tokens?: number;
  can?: string[];
  /** (1.4) what it adds to the shared screen, in the user's words: its commands and where, its badges, its status */
  adds?: string[];
  own_process?: boolean;
  panel?: boolean;
  schedules?: string[];
  /** its windows open: {group: how many} */
  open?: Record<string, number>;
  data?: { path: string; bytes: number; there: boolean };
  failed?: string | null;
  needs?: string;
  settings?: AppSetting[];
  default?: boolean;
  /** of the index's: "" (to install), "waiting", "installing", "failed" */
  state?: string;
  error?: string;
}

/** A folder whose app couldn't load. */
export interface Broken {
  folder: string;
  name: string;
  error: string;
  origin: string;
}

/** An app copied aside and checked, to be installed or discarded -- and the one installed of its name, with what an
 * update changes. */
export interface Staged extends CatalogApp {
  id: string;
  installed?: CatalogApp;
  changes?: {
    version: string[];
    tools_added: string[];
    tools_gone: string[];
    can_added: string[];
    own_process: boolean;
  };
}

/** An agent's asking to install, update or uninstall an app, waiting for the user (app_requests.py): `who`, the agent
 * as the home names it. */
export interface AgentRequest {
  id: string;
  actor: string;
  gatherer: string | null;
  who?: string;
  op: "install" | "update" | "uninstall";
  args: Record<string, unknown>;
  about: CatalogApp;
  state: string;
  said: string;
  at: number;
}

/** apps.catalog's answer. */
export interface Catalog {
  installed: CatalogApp[];
  available: CatalogApp[];
  broken: Broken[];
  found?: { added: string[]; gone: string[]; changed: string[] };
  /** the agents' requests waiting for the user's answer */
  requests?: AgentRequest[];
}
