// Chat's backend (DESIGN.md "Apps: plan" G.2): what only Chat keeps, moved into it from the server -- the History view's
// records (records.ts; extracts.py's), the reader's own chat views (views.ts; lighthouse_home.py's) and, step 11b, Chat's
// view of each agent it shows (@lighthouse/turns, Chat's view/ until step 15: made from the agent's events, kept from a
// cursor); and, step 19b, the History
// view's layout of a group's history (history/: of the agent layer's general reads, kept nowhere) -- kept in Chat's
// own data folder, <home>/apps/chat/data/ (records/, views/, chats/). `setup(lighthouse)` registers what it answers on the
// `lighthouse` object (connect()'s, in main.ts, or a test's FakeLighthouse's): its panel's requests, each a route, none
// needing an instance (`lighthouse.request(path)` from Chat's panel, any of its instances, or none):
//
//   GET    records?group=G       the group's records, newest first ([])          History's host: records.list
//   GET    records/<id>          one, or null                                     records.get
//   POST   records               {record}: one written whole -> it, as kept       records.save
//   DELETE records/<id>          one removed -> {id}                              records.delete
//   GET    views                 the reader's views, by name                      Chat's host: ownViews
//   GET    views/<name>          one's script (text/javascript), 404 for none     loadOwnView (lighthouse.url's, a
//                                                                                 <script src>)
//   GET    chat/<agent>?group=G[&from=a&to=b]   its view (@lighthouse/turns/chat): of its turns a to b, else the latest
//   GET    chat/<agent>/files?group=G[&turn=n][&cwd=D][&part=P]   a turn's files and commands, its paths read from
//                                               D: {turns, turn, files, commands, count, home, turns_from, ...}, each file
//                                               without its calls' lines (the agent layer's turn_files: @lighthouse/turns'
//                                               turn-files.ts) -- or the part P of them the panel draws or opens: head
//                                               (the turns -- &turns=0: how many alone, the pane has them from its
//                                               view's stream --, the latest 2 commands' lines and those before by
//                                               their kind alone, no files), lines (&first=F&last=L: those commands' lines), one
//                                               (&index=I: that command whole), files (the files alone)
//   GET    chat/<agent>/file?group=G&path=P[&turn=n][&cwd=D]   one file of a turn's files, whole: {path, turn,
//                                               sources} -- each call that touched it with its lines (`blocks`), which
//                                               the list (`files`) leaves out (the agent layer's turn_file)
//   GET    chat/<agent>/changes?group=G&path=P&since=S[&cwd=D]   its calls that changed the file P since S
//                                               (seconds): {path, changes, home} (the platform's docs.changes)
//   GET    chat/<agent>/watch?group=G[&again=R]  its view at once and each time it changes: frames (Response.stream,
//                                               its panel's lighthouse.stream), the first's head {view, seq}, each after
//                                               {patch}: what changed since (@lighthouse/turns' patch.ts); `again`: the
//                                               pane read it whole again, a patch it could not take, R (logged)
//   GET    history/outline?group=G[&channel=C][&after=A]   the History view's outline (history/history.ts): the
//                                               events after row A, light, with ag's tasks and each agent's build
//   GET    history/search?group=G[&channel=C]&q=Q          the events whose words hold Q: {hits: [{row_id, snippet}]}
//   POST   history/export   {rows, format, group}          picked rows as a file to save: {name, text}
//   POST   history/complete {rows, instruction, request, purpose, group}   the group's model run over the picked
//                                               rows' transcript, in the background: the job as it is given
//
// A refusal is the SDK's: 400 {"error": "invalid", message} (no such record id, a record not one, no group), 404 a view
// that is not one. The rest of the hot path -- send, Esc, its terminal, its files -- never comes here: Chat's panel
// calls the platform for those (the system tier's `chat`); the agent's view is read through it too (agents.events,
// agents.watch_events, agents.now: system.of(lighthouse), as Chat's panels are bound to no instance).
import { WINDOW } from "@lighthouse/turns/window";
import path from "node:path";
import { Invalid, NotFound, Response, type Lighthouse } from "@lighthouse/app";
import { system } from "@lighthouse/app/system";
import * as history from "./history/history.ts";
import { Records, type RecordsOptions } from "./records.ts";
import { Views } from "./views.ts";
import { Chats, type ChatsOptions } from "@lighthouse/turns/keep";
import { Patches } from "@lighthouse/turns/patch";
import { FILES_PARTS, type FilesPart } from "@lighthouse/turns/types";

/** The data folder's folders: the records', the views'. */
export const RECORDS = "records";
export const VIEWS = "views";

/** What a test changes: the records' owner, how a process is known to run, the clock (records.ts); how long an agent's
 * view is followed unasked, how soon what is kept is written (@lighthouse/turns/keep). */
export type ChatOptions = RecordsOptions & { chats?: ChatsOptions; warm?: boolean };

/** The agents' views kept by the backend set up last (a test's, to close). */
export let chats: Chats | null = null;

export function setup(lighthouse: Lighthouse, o: ChatOptions = {}): void {
  let kept: Promise<{ records: Records; views: Views }> | null = null;
  /** The records and the views, in the data folder: opened as either is first read. */
  const open = () =>
    (kept ||= (async () => {
      const data = await lighthouse.data.folder();
      return { records: new Records(path.join(data, RECORDS), o), views: new Views(path.join(data, VIEWS)) };
    })().catch((e) => {
      kept = null; // (asked again by the next request)
      throw e;
    }));

  lighthouse.requests.get("records", async (_here, query) => {
    const group = String(query.group || ""); // (not `gatherer`: the platform's word, the instance's group)
    if (!group) throw new Invalid("records: whose? (?group=<group>)");
    return (await open()).records.list(group);
  });
  lighthouse.requests.get("records/<id>", async (_here, _query, { id }) => (await open()).records.get(id));
  lighthouse.requests.post("records", async (_here, body: { record?: unknown }) =>
    (await open()).records.put(body.record),
  );
  lighthouse.requests.route("DELETE", "records/<id>", async (_here, _body, { id }) =>
    (await open()).records.delete(id),
  );

  const folder = lighthouse.data.folder();
  folder.catch(() => {}); // (asked again by each read of it)
  const views = (chats = new Chats(system.of(lighthouse).agents, folder, { scoped: true, ...o.chats }));
  if (o.warm !== false) void views.warm(); // the latest views kept read back as it starts (step 11b: a restart's)
  const groupOf = (here: { instance?: { gatherer?: string } } | null, query: Record<string, unknown>) => {
    const group = String(query.group || here?.instance?.gatherer || "");
    if (!group) throw new Invalid("chat: whose group? (?group=<group>)");
    return group;
  };
  const turn = (x: unknown) => (x === undefined || x === null || x === "" ? null : Math.trunc(Number(x)));
  lighthouse.requests.get("chat/<agent>", async (here, query, { agent }) =>
    views.view(agent, groupOf(here as never, query), turn(query.from), turn(query.to), query.summaries === "1"),
  );
  lighthouse.requests.get("chat/<agent>/files", async (here, query, { agent }) => {
    const part = query.part === undefined || query.part === "" ? "all" : String(query.part);
    if (!(FILES_PARTS as readonly string[]).includes(part))
      throw new Invalid(`chat/<agent>/files: part is one of ${FILES_PARTS.join(", ")}, not ${part}`);
    const n = (x: unknown) => (x === undefined || x === null || x === "" ? undefined : Math.trunc(Number(x)));
    return views.files(agent, groupOf(here as never, query), turn(query.turn), String(query.cwd ?? ""), {
      part: part as FilesPart,
      turns: !(query.turns === "0" || query.turns === "false"),
      first: n(query.first),
      last: n(query.last),
      index: n(query.index),
    });
  });
  lighthouse.requests.get("chat/<agent>/file", async (here, query, { agent }) =>
    views.fileLines(
      agent,
      groupOf(here as never, query),
      turn(query.turn),
      String(query.cwd ?? ""),
      String(query.path ?? ""),
    ),
  );
  lighthouse.requests.get("chat/<agent>/changes", async (here, query, { agent }) =>
    views.changes(
      agent,
      groupOf(here as never, query),
      String(query.path ?? ""),
      Number(query.since ?? 0),
      String(query.cwd ?? ""),
    ),
  );
  lighthouse.requests.get("chat/<agent>/watch", async (here, query, { agent }) => {
    const visible = Number(query.visible);
    const items = views.watch(
      agent,
      groupOf(here as never, query),
      Number.isInteger(visible) && visible > 0 ? Math.min(visible, WINDOW) : WINDOW,
    );
    // a pane that could not take a patch reads its view whole again: said here, where the app's log keeps it
    if (query.again)
      console.error(
        `chat: ${agent}'s view sent whole again: its pane could not take a patch (${String(query.again).slice(0, 200)})`,
      );
    // (frames, each {view, seq} -- the first -- or {patch}: what changed since, @lighthouse/turns' patch.ts; its panel's
    // lighthouse.stream, over the panel's own connection)
    const patches = new Patches();
    return Response.stream(
      (async function* () {
        for await (const [, v] of items) {
          const frame = patches.next(v as Record<string, unknown>);
          if (frame) yield [frame, null] as [Record<string, unknown>, null];
        }
      })(),
    );
  });

  // the History view's layout of a group's history, of the system tier's general reads (history/history.ts)
  const tier = system.of(lighthouse);
  const channelOf = (query: Record<string, unknown>) =>
    query.channel === undefined || query.channel === null ? null : String(query.channel);
  const rowsOf = (body: { rows?: unknown }) => (Array.isArray(body.rows) ? body.rows : []);
  lighthouse.requests.get("history/outline", async (here, query) =>
    history.outline(tier.agents, groupOf(here as never, query), channelOf(query), Math.trunc(Number(query.after || 0))),
  );
  lighthouse.requests.get("history/search", async (here, query) =>
    history.search(tier.agents, groupOf(here as never, query), channelOf(query), String(query.q ?? "")),
  );
  type Picking = { rows?: unknown; format?: unknown; instruction?: unknown; request?: unknown; purpose?: unknown };
  lighthouse.requests.post("history/export", async (here, body: Picking & Record<string, unknown>) =>
    history.exported(tier.agents, groupOf(here as never, body), rowsOf(body), String(body.format || "md")),
  );
  lighthouse.requests.post("history/complete", async (here, body: Picking & Record<string, unknown>) =>
    history.complete(
      tier.agents,
      tier.history,
      groupOf(here as never, body),
      rowsOf(body),
      String(body.instruction ?? ""),
      String(body.request || ""),
      String(body.purpose || "complete"),
    ),
  );

  lighthouse.requests.get("views", async () => (await open()).views.names());
  lighthouse.requests.get("views/<name>", async (_here, _query, { name }) => {
    const script = (await open()).views.script(name);
    if (script === null) throw new NotFound(`${name}: no such view`);
    return new Response(200, script, { "Content-Type": "text/javascript; charset=utf-8" });
  });
}
