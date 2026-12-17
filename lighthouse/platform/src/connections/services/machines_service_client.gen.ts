// machines 1.11's client and types: GENERATED from lighthouse/core/machines/machines.json by
// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is
// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).

import { type CallOptions, type ClientOptions, RpcClient, type RpcFeed } from "../../../../utils/rpc/client.ts";

export const INTERFACE = "machines";
export const VERSION = "1.11";

/** a machine, as machines.json lists it */
export interface Machine {
	/** its name: letters, digits, '.', '_', '-' (not 'local') */
	name: string;
	/** the command that runs a Python 3 on it, its program to follow: ["ssh", "vm", "python3"], ["ssh", "vm", "docker",
	 * "exec", "-i", "sbx-7", "python3"] (a trailing "-" dropped)
	 */
	reach: string[];
	/** its Lighthouse folder there (~ its user's home): the bundle, its supervisor's run/ and logs/ */
	home: string;
	/** (1.5) whether it is a client that dialed in -- reached the way back over its own link
	 * (lighthouse/core/link/back.py), as `lighthouse client connect` lists it -- not one this home reaches itself (as
	 * `list` says it)
	 */
	dialed: boolean | null;
	/** (1.6) whether it is a client of this home: one that joined it (`lighthouse client connect`: a Lighthouse of its own
	 * there, with its window and endpoints), where an agent's run can be placed (step 32.3d1) -- not a machine lent to it
	 * (step 27.3), nor one it reaches itself, though both may be dialed
	 */
	client: boolean | null;
	/** (1.7) whether this home uses it as a client of its own: places agents' commands and apps there. Absent: yes (a
	 * machine listed before 1.7, or one that joined or was lent); a machine added by kind or by `lighthouse machines add`
	 * is not until `use`
	 */
	used: boolean | null;
	/** (1.7) its Lighthouse folders, looked through for instances (`instances`); absent: ~/.lighthouse,
	 * ~/.lighthouse-clients, ~/.lighthouse-node*
	 */
	folders: string[] | null;
	/** (1.8) false: a client that joined with no window onto this home's page (`lighthouse client connect --no-window`),
	 * where an agent's run can't be placed; absent: one with a window, or no client
	 */
	window: boolean | null;
	/** (1.9) true: a Lighthouse instance of this server's on that machine, `home` its home there -- its link's far end
	 * serves the server's database, log and router in its data folder there; never a client (`used` false). Listed only in
	 * a server's folder
	 */
	instance: boolean | null;
}

/** how a machine is reached now */
export type Reach = "connecting" | "reachable" | "unreachable";

/** a machine as its link is now */
export interface State {
	name: string;
	state: Reach;
	/** since when (time.time()) */
	since: number;
	/** why it is unreachable: how its last link ended, or its last try failed */
	why: string | null;
	/** links tried since the service started */
	tries: number;
	/** its supervisor's pid there (its last link's) */
	pid: number | null;
	/** whether its last link started its supervisor */
	started: boolean | null;
	/** the bundle its far end runs */
	version: string | null;
	/** whether its last link sent the bundle (it had not that version) */
	sent: boolean | null;
	/** its Python's version */
	python: number[] | null;
	/** its Lighthouse folder's real path there */
	there: string | null;
	/** its host name, as it says */
	machine: string | null;
	/** (1.4) what its reach wrote during its last failed try, the lines worth showing (causes.py: at most 8, 600
	 * characters; what looks like a secret cut out); none while reachable
	 */
	said: string | null;
	/** (1.4) the cause of its last failed try in plain words, and what to do, where its words name one known (causes.py);
	 * none else
	 */
	hint: string | null;
	/** (1.4) when its link is tried next (time.time()), waiting out its backoff; none while a try is on, or it is reachable
	 */
	next: number | null;
	/** (1.7) told once its entry changed (`use`, `unuse`): the list read again */
	relisted: boolean | null;
}

/** a step of a job */
export interface Step {
	/** what it does, in words */
	text: string;
	/** doing, done or failed */
	state: string;
	/** what came of it, in words ('' for nothing yet) */
	said: string;
}

/** what a job asks, waiting for its answer (`answer`): `folder` is there already on `machine`, where `source` (a folder
 * of the home's machine) was to be copied
 */
export interface Asking {
	/** this question's own */
	id: string;
	/** folder_there */
	kind: string;
	/** the path there that is there already */
	folder: string;
	machine: string;
	/** the folder to be copied */
	source: string;
}

/** an add or a remove, as it goes */
export interface Job {
	id: string;
	/** add or remove */
	what: string;
	/** the machine's name */
	machine: string;
	/** what it does, in words: "Adding vm" */
	title: string;
	/** running, done or failed */
	state: string;
	/** why it failed ('' for none) */
	error: string;
	steps: Step[];
	/** when (time.time()) */
	started: number;
	ended: number | null;
	/** an add's: {machine, folder} -- the folder copied in, else the home folder there */
	result: Record<string, unknown>;
	/** what it asks now, waiting */
	asking: Asking | null;
}

/** what is known of a machine: each one listed, and each added by kind and not listed (an add cut off, or listed no
 * more)
 */
export interface Details {
	name: string;
	/** whether machines.json lists it */
	listed: boolean;
	/** whether it was added by kind (`create`): `delete` removes it, and what adding it made */
	made: boolean;
	/** ssh, gcloud, container or command (one added by kind) */
	kind: string | null;
	/** its Python's version: "3.11.2" */
	python: string | null;
	/** its host name, as it says */
	hostname: string | null;
	/** its user's home folder there */
	home_dir: string | null;
	/** whether adding it made Lighthouse's folder there (removing it deletes that folder only then) */
	made_home: boolean | null;
	/** when it was added by kind */
	added: number | null;
	/** the container started for it: {name, host, image} */
	container: Record<string, unknown> | null;
	/** the folder copied in: {from, to, how, files, bytes} */
	copied: Record<string, unknown> | null;
}

/** a Lighthouse home started on a machine (1.2; servers.py), as <home>/servers.json keeps it */
export interface Server {
	machine: string;
	/** running (its platform answers), stopped (it does not) or unreachable (the machine is not, or could not be asked) */
	state: string;
	/** where Lighthouse was copied there */
	code: string | null;
	/** its home there, as said (~/.lighthouse) */
	home: string | null;
	/** its platform's port there */
	port: number | null;
	/** its platform's address there, as its run/address.json said it: http://127.0.0.1:<port> */
	address: string | null;
	/** when it was started */
	started: number | null;
	/** the commit of the checkout copied there */
	commit: string | null;
	/** (1.3) the name this machine is listed by in that home while it is lent to it; null: not lent */
	lent: string | null;
	/** (1.5) whether this machine joined that home (one already running there), not started it: never stopped from here */
	joined: boolean | null;
	/** (1.8) false: lent with no window onto that home's page (`lend`'s `window`) */
	window: boolean | null;
}

/** (1.11, step 35) a folder's folders on a machine, as listdir.py lists them */
export interface Listing {
	/** the folder listed, a full path there */
	dir: string;
	/** its user's home folder there */
	home: string;
	/** its folders' names, in order; hidden ones (".name") left out */
	folders: string[];
	/** whether there were more folders than one listing gives */
	more: boolean;
}

/** (1.7) a machine's Lighthouse folders looked through (probe.py, reading only): the instances in them, and each folder
 * it could not read or found nothing in, and why
 */
export interface Found {
	/** the machine: `local` for this home's own */
	machine: string;
	/** the folders looked through */
	folders: string[];
	/** its host's name, as it says it */
	host: string | null;
	/** the user it was read as */
	user: string | null;
	/** each instance: {kind: server | client | node, path, running, ...} (probe.py's); a server this home: `this`; a node
	 * this home's: `mine`
	 */
	found: Record<string, unknown>[];
	/** each folder it could not read or found nothing in: {folder, why} */
	said: Record<string, unknown>[];
	/** why the machine could not be looked at now (unreachable, no python3 there, no answer in time): found and said empty
	 */
	error: string | null;
}

/** add's arguments. */
export interface AddArgs {
	name: string;
	reach: string[];
	home?: string;
	/** (1.6) listed as a client of this home (Machine's `client`): as a client's join lists it */
	client?: boolean;
	/** (1.7) whether this home uses it as a client of its own (Machine's `used`); null: not said -- a client, as before 1.7
	 */
	used?: boolean | null;
	/** (1.7) its Lighthouse folders (Machine's `folders`) */
	folders?: string[] | null;
	/** (1.8) false: a client with no window onto this home's page (Machine's `window`) */
	window?: boolean | null;
	/** (1.9) a Lighthouse instance of this server's (Machine's `instance`): refused unless this home is a server's folder,
	 * or with `client`
	 */
	instance?: boolean;
}

/** remove's arguments. */
export interface RemoveArgs {
	name: string;
}

/** list's arguments. */
export interface ListArgs {
}

/** state's arguments. */
export interface StateArgs {
	name?: string | null;
}

/** watch's arguments. */
export interface WatchArgs {
}

/** create's arguments. */
export interface CreateArgs {
	name: string;
	kind: string;
	fields?: Record<string, unknown>;
	folder?: string | null;
	to?: string | null;
	home?: string;
	/** (1.7) its Lighthouse folders (Machine's `folders`); it is added as no client of this home (`used` false: the user's,
	 * 2026-12-07)
	 */
	folders?: string[] | null;
}

/** delete's arguments. */
export interface DeleteArgs {
	name: string;
}

/** jobs's arguments. */
export interface JobsArgs {
}

/** answer's arguments. */
export interface AnswerArgs {
	job: string;
	choice: string;
	folder?: string | null;
}

/** details's arguments. */
export interface DetailsArgs {
}

/** serve's arguments. */
export interface ServeArgs {
	name: string;
	home?: string | null;
	port?: number | null;
	to?: string | null;
}

/** unserve's arguments. */
export interface UnserveArgs {
	name: string;
}

/** servers's arguments. */
export interface ServersArgs {
}

/** lend's arguments. */
export interface LendArgs {
	name: string;
	named?: string | null;
	/** (1.8) false: this machine has no window onto that home's page (`lighthouse client connect --no-window`), and that
	 * home lists it so where its lighthouse knows how
	 */
	window?: boolean | null;
}

/** join's arguments. */
export interface JoinArgs {
	name: string;
	home?: string | null;
	code?: string | null;
}

/** retry's arguments. */
export interface RetryArgs {
	name: string;
}

/** instances's arguments. */
export interface InstancesArgs {
}

/** use's arguments. */
export interface UseArgs {
	name: string;
}

/** unuse's arguments. */
export interface UnuseArgs {
	name: string;
}

/** folders's arguments. */
export interface FoldersArgs {
	name: string;
	folders?: string[] | null;
}

/** listing's arguments. */
export interface ListingArgs {
	name: string;
	dir?: string | null;
}

/** starting's arguments. */
export interface StartingArgs {
	what: string;
	machine: string;
	path?: string | null;
	folder?: string | null;
	port?: number | null;
	client?: Record<string, unknown> | null;
}

/** start's arguments. */
export interface StartArgs {
	what: string;
	machine: string;
	path?: string | null;
	folder?: string | null;
	port?: number | null;
	client?: Record<string, unknown> | null;
}

/** unlend's arguments. */
export interface UnlendArgs {
	name: string;
}

/** machines's ops, typed, over client.ts's RpcClient: `MachinesClient.connect(path)`, connected on its first call. A
 * call resolves with its answer, or rejects with an RpcError of the kind it is answered with.
 */
export class MachinesClient {
	readonly rpc: RpcClient;

	constructor(rpc: RpcClient) {
		this.rpc = rpc;
	}

	static connect(path: string, options: ClientOptions = {}): MachinesClient {
		return new MachinesClient(new RpcClient(path, { ...options, interface: INTERFACE, version: VERSION }));
	}

	/** A machine listed and a link kept up to it from now on. Refused: a name not one, or taken, or a reach not a command.
	 */
	add(args: AddArgs, options: CallOptions = {}): Promise<Machine> {
		return this.rpc.call("add", args, options) as Promise<Machine>;
	}

	/** A machine no longer listed: its link closed, its socket on the home removed. What runs in its supervisor there runs
	 * on. Whether there was one.
	 */
	remove(args: RemoveArgs, options: CallOptions = {}): Promise<boolean> {
		return this.rpc.call("remove", args, options) as Promise<boolean>;
	}

	/** The machines listed, as machines.json says. */
	list(args: ListArgs = {}, options: CallOptions = {}): Promise<Machine[]> {
		return this.rpc.call("list", args, options) as Promise<Machine[]>;
	}

	/** Each machine's link as it is now (`name`: that one's alone; not_found where it is not listed). */
	state(args: StateArgs = {}, options: CallOptions = {}): Promise<State[]> {
		return this.rpc.call("state", args, options) as Promise<State[]>;
	}

	/** Each machine's State, then each again as it changes (a machine removed: its last State, `unreachable`, its `why`
	 * saying so), until the watcher hangs up.
	 */
	watch(args: WatchArgs = {}, options: CallOptions = {}): Promise<RpcFeed<State>> {
		return this.rpc.feed("watch", args, options) as Promise<RpcFeed<State>>;
	}

	/** A machine added by kind, as a job: a container started first (kind container, on `fields.on`: local or a machine
	 * listed), Python tested there (3.9 or newer), the folder `folder` of the home's machine copied in (to `to`, else <its
	 * home folder there>/<its name>; something there already: the job asks first -- `answer`), then the machine listed and
	 * its link watched coming up. `fields`, each kind's: ssh {host, user?, key?, port?}, gcloud {zone, instance, project},
	 * container {image?, on?}, command {command}. Invalid: a name taken or not one, a kind or field not one, a folder not
	 * there.
	 */
	create(args: CreateArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("create", args, options) as Promise<Job>;
	}

	/** A machine added by kind removed, as a job: taken off the list, its container deleted (only one started for it, still
	 * carrying its label) -- or, where adding it made Lighthouse's folder there, Lighthouse stopped there and that folder
	 * deleted; a folder copied onto a server stays. Refused: one not added by kind (`remove` takes it off the list);
	 * not_found: no such machine.
	 */
	delete(args: DeleteArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("delete", args, options) as Promise<Job>;
	}

	/** Each job running, and each ended in the last ten minutes, oldest first. */
	jobs(args: JobsArgs = {}, options: CallOptions = {}): Promise<Job[]> {
		return this.rpc.call("jobs", args, options) as Promise<Job[]>;
	}

	/** The answer to what job `job` asks now: `choice` into (copy into the folder there), other (into `folder`, a full path
	 * there: asked again if that is there too) or skip (no copy) -> the job. not_found: it asks nothing now.
	 */
	answer(args: AnswerArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("answer", args, options) as Promise<Job>;
	}

	/** What is known of each machine listed, and of each added by kind and not listed. */
	details(args: DetailsArgs = {}, options: CallOptions = {}): Promise<Details[]> {
		return this.rpc.call("details", args, options) as Promise<Details[]>;
	}

	/** A Lighthouse home started on machine `name` (1.2; DESIGN.md, "Step 27", 1), as a job: Node (22.13 or newer) and
	 * Python (3.11 or newer) checked there, this machine's Lighthouse checkout copied in (to `to`, else <its home folder
	 * there>/lighthouse; something there already: the job asks first, as an add's copy does -- `answer`), installed and
	 * built there, and its home `home` started (`lighthouse --home <home> start --port <port>`); kept in
	 * <home>/servers.json. Invalid: a home, port or folder not one, or Lighthouse here not a checkout. not_found: no such
	 * machine.
	 */
	serve(args: ServeArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("serve", args, options) as Promise<Job>;
	}

	/** The Lighthouse home started on machine `name` stopped (`lighthouse --home <home> stop --all` there), as a job; its
	 * record dropped, its folders left there. not_found: none was started there.
	 */
	unserve(args: UnserveArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("unserve", args, options) as Promise<Job>;
	}

	/** Each Lighthouse home started on a machine, with whether its platform answers now (asked there, the answer kept 20
	 * s).
	 */
	servers(args: ServersArgs = {}, options: CallOptions = {}): Promise<Server[]> {
		return this.rpc.call("servers", args, options) as Promise<Server[]>;
	}

	/** (1.3) This machine lent to the Lighthouse home started on machine `name`, as a job: from now on the way back over
	 * that machine's link is answered (each a command run here, as this machine's user), and that home lists this machine
	 * as `named` (default: what this home calls its machine, else its host name), its Lighthouse folder here
	 * <home>/windows/<name>/node; done once that home reaches it. Invalid: the machine not reachable now, or `named` not a
	 * name, or that home lists another machine by it. not_found: no home was started there.
	 */
	lend(args: LendArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("lend", args, options) as Promise<Job>;
	}

	/** (1.5) The Lighthouse home already running on machine `name` (its folder there `home`, ~/.lighthouse by default)
	 * joined, as a job, for this machine to be its client (`lighthouse client connect`): its address read there, its code
	 * folder found (`code`, else what its own agents/bin/lighthouse runs, else ~/lighthouse), and kept as joined --
	 * lending then works as for a home started from here; a joined home is never stopped from here. Invalid: this machine,
	 * a path not full, or a home started from here kept there already. not_found: no such machine.
	 */
	join(args: JoinArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("join", args, options) as Promise<Job>;
	}

	/** (1.4) Machine `name`'s link tried again at once, where it is down and waits out its backoff -- its backoff from its
	 * first again; one being tried, or up: nothing done. Its State as it was asked; not_found where it is not listed.
	 */
	retry(args: RetryArgs, options: CallOptions = {}): Promise<State> {
		return this.rpc.call("retry", args, options) as Promise<State>;
	}

	/** (1.7) The Lighthouse instances on each machine: its Lighthouse folders looked through, reading only -- this home's
	 * own machine here, each other one reachable over its link, a program its supervisor there runs once (python3 there);
	 * this home's own folders, and its clients' folder, looked through here too. One that can't be looked at now says why
	 * (Found's `error`).
	 */
	instances(args: InstancesArgs = {}, options: CallOptions = {}): Promise<Found[]> {
		return this.rpc.call("instances", args, options) as Promise<Found[]>;
	}

	/** (1.7) Machine `name` used by this home as a client of its own from now on (Machine's `used`): the user's 'Start a
	 * client here'; its folder there marked so (node.json). not_found: it is not listed.
	 */
	use(args: UseArgs, options: CallOptions = {}): Promise<Machine> {
		return this.rpc.call("use", args, options) as Promise<Machine>;
	}

	/** (1.7) Machine `name` no longer used by this home as a client (what runs there runs on; nothing new is placed there);
	 * its folder there marked so. not_found: it is not listed.
	 */
	unuse(args: UnuseArgs, options: CallOptions = {}): Promise<Machine> {
		return this.rpc.call("unuse", args, options) as Promise<Machine>;
	}

	/** (1.7) Machine `name`'s Lighthouse folders (`local`: this home's own machine's): as they are (`folders` null), or
	 * said ([]: the defaults again) -> them. not_found: it is not listed.
	 */
	folders(args: FoldersArgs, options: CallOptions = {}): Promise<string[]> {
		return this.rpc.call("folders", args, options) as Promise<string[]>;
	}

	/** (1.11, step 35) Machine `name`'s folders in `dir` (none: its home folder), folders only, for a start box's Browse…
	 * -- listed there as listdir.py says them, by a program run once on it through its supervisor (`local`: in this
	 * process); nothing placed there, nothing kept. -> {dir, home, folders, more}. not_found: it is not listed;
	 * unavailable: its link is down, or it does not answer; invalid: `dir` is not a folder there.
	 */
	listing(args: ListingArgs, options: CallOptions = {}): Promise<Listing> {
		return this.rpc.call("listing", args, options) as Promise<Listing>;
	}

	/** (1.7, DESIGN.md "Step 34") What starting it would run, running nothing -- for the user's confirmation: {what,
	 * machine, folder, port, command}. `what`: server (a new server on `machine` -- here, a home at `folder` started from
	 * this checkout; another, step 27's serve, its home `folder`), found (the server found stopped at `path` on `machine`,
	 * started by its own lighthouse), client (this machine a client of the server found running at `path` on `machine`, in
	 * `folder`: `lighthouse client connect --folder`). Invalid: why it can't (a folder holding another Lighthouse, a port
	 * in use here). not_found: no such machine.
	 */
	starting(args: StartingArgs, options: CallOptions = {}): Promise<Record<string, unknown>> {
		return this.rpc.call("starting", args, options) as Promise<Record<string, unknown>>;
	}

	/** (1.7) It started (`starting`'s), as a job -- only ever the user's click, once confirmed; never from a look
	 * (`instances`). (1.10) Also runs the reviewed client lifecycle jobs.
	 */
	start(args: StartArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("start", args, options) as Promise<Job>;
	}

	/** (1.3) This machine taken back from the Lighthouse home on machine `name`: at once, each command the way back runs
	 * here for it ended and new ones refused; then, as a job, the machine it lists removed there (where lending listed it)
	 * and the supervisor of its folder here stopped, with what it ran. not_found: this machine is not lent to it.
	 */
	unlend(args: UnlendArgs, options: CallOptions = {}): Promise<Job> {
		return this.rpc.call("unlend", args, options) as Promise<Job>;
	}
}

/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */
export const ERRORS = [] as const;
