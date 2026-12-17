// What Settings' Machines reads (store.ts): the machines the home reaches (machines.list, the public call), what is
// known of each (machines.details) and the adds and removes under way (machines.jobs) -- the system tier's, the
// machines service's own work (lighthouse/core/machines/jobs.py), passed through by the platform.

/** The home's own machine: never listed by the machines service. */
export const LOCAL = "local";

/** A machine as machines.list says it: the home first -- its `label` what the home calls it (the name it was started as
 * on another machine, "This Mac", or its host's name: step 27); another's, its name. */
export interface Listed {
  name: string;
  label?: string;
  reach: string[];
  home: string;
  state: string;
  since: number | null;
  why: string | null;
  there: string | null;
  /** (step 32.1) a client that dialed in (`lighthouse client connect` there), reached back over its own link; absent
   * for a machine this home reaches itself */
  dialed?: boolean;
  /** (machines 1.6) a full client of this home: one that joined it, a Lighthouse of its own there (step 32.3d1) */
  client?: boolean;
  /** (machines 1.7, step 34) false: added, and not used by this home as a client -- nothing placed there until the
   * user starts a client there; absent: used (every one listed before 1.7, one that joined, one lent) */
  used?: boolean;
  /** (machines 1.7) its Lighthouse folders, looked through for instances (none said: FOLDERS) */
  folders?: string[];
  /** (machines 1.8, step 34c) false: a full client with no window onto this home's page (it joined with --no-window):
   * no agent runs there; absent: one with a window */
  window?: boolean;
}

/** What is known of a machine (machines.details): each one listed, and each added by kind and listed no more. */
export interface Details {
  name: string;
  listed: boolean;
  /** added by kind: Remove takes it away, with what adding it made */
  made: boolean;
  kind: string | null;
  python: string | null;
  hostname: string | null;
  home_dir: string | null;
  made_home: boolean | null;
  added: number | null;
  container: { name: string; host: string; image: string } | null;
  copied: { from: string; to: string; how: string; files: number; bytes: number } | null;
  /** (Step 25's "Trouble") what its reach wrote during its last failed try, the lines worth showing (none: up, or an
   * older platform) */
  said?: string | null;
  /** its last failed try's cause in plain words, where one is known */
  hint?: string | null;
  /** when its link is tried next (seconds since the epoch); null while a try is on, or it is up */
  next?: number | null;
  /** the links tried since the machines service started */
  tries?: number | null;
}

export interface Step {
  text: string;
  state: "doing" | "done" | "failed";
  said: string;
}

/** What a job asks: `folder` is there already on `machine`, where `source` (a folder of this Mac) was to be copied. */
export interface Asking {
  id: string;
  kind: string;
  folder: string;
  machine: string;
  source: string;
}

/** An add or a remove -- or (step 27) a Lighthouse home started or stopped on a machine -- as it goes. */
export interface Job {
  id: string;
  what:
    | "add"
    | "remove"
    | "serve"
    | "unserve"
    | "start"
    | "lend"
    | "unlend"
    | "join"
    | "prepare-move"
    | "prepare-client"
    | "switch-move"
    | "abort-move"
    | "stage-replicas"
    | "client-connect"
    | "client-direct"
    | "client-copy"
    | "client-copy-direct"
    | "client-add-groups"
    | "client-upgrade"
    | "client-disconnect"
    | "client-unlist";
  machine: string;
  title: string;
  state: "running" | "done" | "failed";
  error: string;
  steps: Step[];
  started: number;
  ended: number | null;
  result: Record<string, unknown>;
  asking: Asking | null;
}

/** A machine as the page shows it: listed (or added by kind and listed no more), with what is known of it. */
export interface Machine extends Listed {
  local: boolean;
  listed: boolean;
  made: boolean;
  kind: string | null;
  python: string | null;
  hostname: string | null;
  container: Details["container"];
  copied: Details["copied"];
  /** (step 25.3) the agents whose own executor runs there, each as named (none known: []) */
  agents: string[];
  /** (Step 25's "Trouble") its link's, as machines.details says (Details') -- null where it says none */
  said: string | null;
  hint: string | null;
  next: number | null;
  tries: number | null;
}

/** (step 27) A Lighthouse home started on a machine (machines.servers): whether it answers now, where it is there. */
export interface Server {
  machine: string;
  state: "running" | "stopped" | "unreachable";
  code: string | null;
  home: string | null;
  port: number | null;
  address: string | null;
  started: number | null;
  commit: string | null;
  /** (step 27.3) the name this machine is listed by in that home while it is lent to it; absent or null: not lent */
  lent?: string | null;
}

/** (step 34) The folders looked through on a machine for instances where none are said (the machines service's). */
export const FOLDERS = [
  "~/.lighthouse",
  "~/.lighthouse",
  "~/.lighthouse-clients",
  "~/.lighthouse-clients",
  "~/.lighthouse-node*",
];

export interface RegisteredClient {
  id: string;
  name: string;
  machine: string;
  path: string;
  data: string;
  standby: boolean;
  /** null means this copy holds every group. */
  groups: string[] | null;
}

/** (step 34) An instance found in a machine's Lighthouse folders (machines.instances; probe.py's, reading only). */
export interface FoundOne {
  kind: "server" | "client" | "node";
  path: string;
  running: boolean;
  /** a server's id (its id.json), where it has one */
  id?: string | null;
  /** a server's address there, while it runs, and the port it last ran on */
  address?: string | null;
  port?: number | null;
  /** (a server's, step 42) the folder a split home's data is in, as its data.json says: its server's; none: whole */
  data?: string | null;
  /** the remote data server's folder, when this home reads a local replica */
  window?: boolean | null;
  client_folder?: string;
  replica_of?: string;
  /** The upstream machine's configured name, when kept by the former server. */
  replica_machine?: string;
  /** a client's server, as the client names it, the name it is listed by there, its page here while it runs, and its
   * server's id and home there where its join said them */
  server?: string | null;
  as?: string | null;
  started?: number | null;
  page?: string | null;
  server_id?: string | null;
  server_home?: string | null;
  /** (a client's) the port its server ran on as it joined -- a server with no id told by it */
  server_port?: number | null;
  /** (a server's) found only by looking at the home folder a client found names for its server (the user's) */
  followed?: boolean;
  /** a node's node.json, as its server wrote it: whose it is and whether it is a client; null: one from before node.json,
   * its server not known */
  mark?: { server?: { id?: string; home?: string }; as?: string; client?: boolean } | null;
  /** this home itself (a server found here at its folder); this home's own folder on a machine (a node) */
  this?: boolean;
  mine?: boolean;
  registered_clients?: RegisteredClient[];
}

/** (step 34) A machine's Lighthouse folders looked through: what was found, what couldn't be read or held nothing, or why it
 * couldn't be looked at now. */
export interface Found {
  machine: string;
  folders: string[];
  host: string | null;
  user: string | null;
  found: FoundOne[];
  said: { folder: string; why: string }[];
  error: string | null;
  /** (the user's) the home folders found clients name for their servers, looked through here too */
  followed?: string[];
}
