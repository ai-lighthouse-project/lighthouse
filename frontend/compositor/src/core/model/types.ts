// What the platform's routes answer, by the names the page gives it: the types generated from the server's schema
// (./types.gen.ts: the Python server's models, kept by hand since step 15.12a), so a change of the server's that breaks what the page
// reads fails `tsc` where it is read (application_layer/server/DESIGN.md, B2). Each type's fields, and what each is, are the
// model's: a field always there is required, one sometimes left out optional, one perhaps null `| null`. Only what the
// page reads is named here: the home and the apps (an actor's own views are Chat's: apps/chat).
import type { components } from "./schema.gen";

type Schemas = components["schemas"];

/** A route's answer when it has none to give: its gatherer has no database yet, nothing is stored, or a read failed. */
export type Failed = Schemas["Failed"];

// ---- the home: /api/home, and the stream's `home`

/** /api/home, and the stream's `home`: every gatherer and its actors, what the reader keeps of them, what each harness
 * is, and what a new session starts from here. */
export type Home = Schemas["Home"];
/** The stream's `home-patch`: the changes that make the home of its base's version the home of its own
 * (application_layer/server/sync; @lighthouse/protocol's home-patch.ts makes it). */
export type HomePatch = Schemas["HomePatch"];
/** A record of the home changed, by its kind and id: some of its fields set or unset, put whole, or deleted. */
export type HomeChange = Schemas["HomeChange"];
/** A gatherer, or group, and its actors. */
export type Gatherer = Schemas["Gatherer"];
/** An actor, as the home has it (data.py's), with its session if the platform has one, and its avatar. */
export type Actor = Schemas["Actor"];
/** A session the platform started or keeps (sessions.py's). */
export type Session = Schemas["Session"];
/** What an actor waits on the user for (data.py's `asking`). */
export type Ask = Schemas["AskView"];
/** An app instance's open notifications (data.py's `app_notices`). */
export type AppNotices = Schemas["AppNotices"];
/** A folder of a gatherer's, or of the gatherers'. */
export type Folder = Schemas["Folder"];
/** A gatherer's tasks, and the task each item is in. */
export type Tasks = Schemas["Tasks"];
/** What the platform knows of a harness (data.py's `harness_info`, from harness_kit). */
export type HarnessInfo = Schemas["HarnessInfo"];

// ---- one actor: what ag recorded of its calls (a snapshot's `agents`)

/** One actor over time (agents.view's detail): its calls and reads, what is pending, its tasks and builds. */
export type Agent = Schemas["AgentDetail"];
/** An item of a context, of an actor's history, or pending. */
export type Item = Schemas["Item"];

// ---- the apps: /api/apps

/** The apps found, and a gatherer's open instances, the agents attached to each, its tasks (/api/apps). */
export type Apps = Schemas["Apps"];
/** An app found, as the host lists it. */
export type AppListed = Schemas["AppListed"];
/** An app's open instance. */
export type Instance = Schemas["Instance"];
