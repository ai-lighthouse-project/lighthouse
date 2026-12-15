// The calls of an agent's pane, the system tier's (the definition's SYSTEM; DESIGN.md, "Apps: plan" G and "Apps: the
// contract"): what the page's own pane -- Chat, and its other views: Terminal, History, Messages, Transcript, Details
// -- reads and does, for a first party app asking `chat` (the gate's one check refuses it to any other app), each
// answered by the same AgentAPI call the page's route made, or the same function of agent_pane.ts where the route did
// more (the Python server's application_layer/server/apps/pane.py, rule by rule). Chat reaches any agent of the home,
// not only those attached to its instance: an agent's group is the call's `group`, else the group of the agent's
// session (started from the platform), else the instance's.
//
//     agents.view           the agent's detail (agent_pane's detailOf, signature), woken by overview/'s hub as the page's
//                           stream is; and (`actor`) the agent as the home lists it, with the harnesses' facts
//                           (`listed`: overview/'s shared read) -- what Chat shows of its conversation is Chat's backend's
//                           (of agents.events and agents.now)
//     agents.detail         AgentAPI's detail
//     agents.send           Chat's own: the user's message, its `cid`: AgentAPI's send -- calls.ts's agents.send hands
//                           an app asking `chat` here; the agent marked touched (step 26: relationships/' marks), as
//                           agents.rename marks it
//     agents.upload         uploads.ts's saveUpload (Chat's alone)
//     agents.terminal       `open`: AgentAPI's open_terminal; else one open resized, as the page sizes one opened
//                           elsewhere -- then agent_pane's terminalOutput
//     agents.type, resize   AgentAPI's type, resize
//     agents.events         a page of its events: AgentAPI's events (what Chat's backend makes its view of)
//     agents.watch_events   its events as they are stored: AgentAPI's events from a cursor, woken by the hub
//     agents.event_body     one body of an event, whole: AgentAPI's event_body
//     agents.turn_counts    what each of a run of turns did: AgentAPI's turn_counts (Chat's turns held by their messages)
//     agents.turn_files     a turn's files, without their lines, and its commands, or a part of them: AgentAPI's turn_files (Chat's
//                           files panel); agents.turn_file, one file of them with its lines: AgentAPI's turn_file
//     agents.now            what is its own now and not an event, as the home lists it: its record in overview/'s read
//                           (home.watch's, the Sidebar's) as AgentAPI's AgentNow says it (`recordNow`); AgentAPI's
//                           agent_now without one
//     agents.image          AgentAPI's image
//     agents.history        (the Messages view) AgentAPI's agent_history
//     agents.context        (Details) AgentAPI's read
//     agents.rename         AgentAPI's rename
//     agents.close          (the list's x: its process closed) AgentAPI's stop; then the commands it started that still
//                           run in its executor stopped (closed_commands.ts)
//     agents.reopen         (the Terminal view's "Open again") AgentAPI's open_terminal
//     agents.discard        AgentAPI's discard
//     agents.group_events,  a group's history, as the History view reads it -- Chat's backend lays it out, and makes
//     tasks, find,          what its model is given (apps/chat/backend/src/history/): AgentAPI's group_events, tasks,
//     picked_events,        find, picked_events, stored_events, event_parts
//     stored_events,
//     event_parts
//     history.build         AgentAPI's build
//     history.complete,     the group's model run over a prompt Chat's backend made of picked history (what the
//     job, stop             History view's records are made with, kept by Chat's backend): AgentAPI's complete and
//                           job, job, stop_job
//     history.save          what the model made, saved where a harness reads it: AgentAPI's save_for_harness
//
// Each is `fn(c, args)`, c the gate's CallContext (its caller, its instance; a stream's cancel its signal). Every
// call's AgentAPI refusal answered by its kind (errors.ts's `refusals`, as calls.py's `serve`).
import { AppError, type Answer, type Bound, type CallContext, Streamed } from "../../interfaces/dispatch.ts";
import type { AgentsParts } from "../../interfaces/agents.ts";
import { printedBy, terminalOutput } from "./details.ts";
import { agentError, notFound, refusals } from "../errors.ts";
import { guessType, saveUpload } from "../uploads.ts";
import { chatUploadPrefix, draftUploadPrefix, stageDraftImages } from "../draft_images.ts";
import { stageChatImages } from "../chat_images.ts";
import { Views } from "./views.ts";
import {
  bytesOf,
  decimal,
  listOf,
  numberOr,
  objectOf,
  optional,
  textOrNone,
  truthy,
  whole,
  wholeOr,
  wholeOrNone,
} from "../../shared/arguments.ts";
import { asText } from "../../shared/text.ts";
import { messageClass } from "../../shared/message_class.ts";

type Row = Record<string, unknown>;

/** the longest history.job waits for a job's end (seconds) */
export const JOB_WAIT = 60.0;
/** a page's events, unless asked otherwise (AgentAPI's default) */
export const EVENTS_LIMIT = 2000;
/** a body's characters sent, unless asked otherwise (0: none cut) */
export const PREVIEW = 4000;

/** Whether the app making the call (or the compositor) asks `chat` and is first party: the pane's, reaching any agent
 * as the page does. */
export function isChat(c: CallContext): boolean {
  const caps = c.who.manifest.capabilities as Record<string, unknown> | undefined;
  return truthy(caps?.chat) && c.who.firstParty;
}

const channelOf = (a: Row): string => asText(a.channel);

export class Pane {
  readonly parts: AgentsParts;
  /** its streams: agents.view, watch_events, now (views.ts) */
  readonly views: Views;

  private readonly sentAt = new Map<string, number>();

  constructor(parts: AgentsParts) {
    this.parts = parts;
    this.views = new Views(parts, this);
  }

  private get agents() {
    return this.parts.agents;
  }

  /** The group of the agent (or the read) a call names: its `group`; else its session's (one started from the
   * platform); else the instance's -- with none (the compositor's call), refused (400): name its group. */
  async groupOf(c: { instance: Bound | null }, a: Row): Promise<string> {
    if (truthy(a.group)) return asText(a.group);
    const channel = a.channel;
    if (truthy(channel)) {
      try {
        const got = ((await this.agents.call("session", { agent: asText(channel) })) as Row).gatherer;
        if (truthy(got)) return asText(got);
      } catch (err) {
        if (!agentError(err)) throw err;
      }
    }
    if (c.instance === null)
      throw new AppError(
        `${truthy(channel) ? asText(channel) : "its group"}: no session of the platform's, and no group named`,
        400,
      );
    return c.instance.gatherer;
  }

  /** The agent's session, started from the platform (or taken in), as its table has it; null: none. */
  async session(channel: string): Promise<Row | null> {
    try {
      return (await this.agents.call("session", { agent: channel })) as Row;
    } catch (err) {
      if (notFound(err)) return null;
      throw err;
    }
  }

  /** The id of the agent's terminal the platform runs (its session's); 404: none. */
  private async terminalOf(channel: string): Promise<string> {
    const row = await this.session(channel);
    if (row === null) throw new AppError(`${channel}: no terminal of the platform's`, 404);
    return asText(row.session_id);
  }

  // ---------------------------------------------------------------- Chat

  /** The user's message to the agent, as Chat sends it: typed into its terminal, or one opened for it (cols x rows,
   * fullscreen), or given to its agent; one not started here taken in by its group first; `cid` the send's id, which
   * the view tells the message it became by -> {channel, queued, terminal}. Refused while its message box can't take
   * it (busy: try again). */
  async send(c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const own = saidOf(c, a); // (the calling app's own message: from it, as the platform says, never as its args do)
    const session = await this.session(channel);
    const group = session !== null ? null : await this.groupOf(c, a);
    const given = asText(a.text);
    const staged = !own.sender
      ? await stageChatImages(this.parts, session ?? { session_id: channel, gatherer: group }, channel, given)
      : { text: given };
    const text = staged.text;
    let sent: Row;
    try {
      sent = (await this.agents.call("send", {
        agent: channel,
        text,
        ...own,
        cid: textOrNone(a, "cid"),
        group,
        cols: wholeOr(a, "cols", 120),
        rows: wholeOr(a, "rows", 32),
        fullscreen: truthy(a.fullscreen),
      })) as Row;
    } catch (err) {
      const e = agentError(err);
      if (e && ("box" in e.details || e.kind === "invalid" || e.kind === "not_found" || e.kind === "gone"))
        await staged.discard?.();
      if (e && "box" in e.details) throw new AppError(e.message, 409, "busy"); // its message box can't take it now
      throw err;
    }
    this.sentAt.set(channel, this.parts.now()); // (taken: Esc's word of a turn it opens, `sentLast`)
    const row = (await this.session(channel)) ?? {};
    try {
      this.parts.touched?.(channel, group ?? (truthy(row.gatherer) ? asText(row.gatherer) : null)); // (the reader's)
    } catch (err) {
      // The service already answered the send. A reader mark failure must not turn that answer into a failed send.
      this.parts.say?.(`Could not record the reader's touch of ${channel} after agents.send: ${String(err)}`);
    }
    return { channel, queued: truthy(sent?.queued), terminal: truthy(row.terminal) };
  }

  /** When this platform last sent the agent a message the agent layer took (`send`); undefined: none since it started.
   * (2026-12-15) What Esc reads a turn opening by for an agent another Lighthouse instance runs, whose sends the
   * runtime here does not list (calls.ts's `atWork`). */
  sentLast(channel: string): number | undefined {
    return this.sentAt.get(channel);
  }

  /** Store the draft images on the selected peer before the Launcher starts its agent. */
  stageImages(_c: CallContext, a: Row): Promise<{ text: string }> {
    const stage = this.parts.stageImagesThere;
    if (!stage) throw new AppError("Image delivery to another Lighthouse is unavailable.", 503);
    return stageDraftImages(this.parts.uploads, asText(a.draft), asText(a.text), (images) =>
      stage({ machine: a.machine, gatherer: a.group, alone: a.alone === true, images }),
    );
  }

  /** Keep a pasted image in this home, scoped to its Chat session or Launcher draft when named. */
  async upload(_c: CallContext, a: Row): Promise<Row> {
    const kind = (truthy(a.type) ? asText(a.type) : "") || guessType(truthy(a.name) ? asText(a.name) : "") || "";
    const data = bytesOf(a.data);
    try {
      if (a.draft !== undefined && a.channel !== undefined)
        throw new AppError("Choose either a Launcher draft or an agent for the attachment.", 400);
      const channel = asText(a.channel ?? "").trim();
      const session = channel ? await this.session(channel) : null;
      const scope = asText(session?.session_id ?? channel);
      const prefix = scope ? chatUploadPrefix(scope) : typeof a.draft === "string" ? draftUploadPrefix(a.draft) : "";
      return saveUpload(this.parts.uploads, kind, data, prefix);
    } catch (err) {
      if ((err as Error).name === "ValueError") throw new AppError((err as Error).message, 400);
      throw err;
    }
  }

  // ---------------------------------------------------------------- the terminal

  /** The agent's terminal, its harness's own screen, cols x rows: opened (`open`; started if it has none, `fullscreen`
   * as asked), else the one open now resized to it (0 x 0: left as it is -- a view not drawn yet) -- then what it
   * prints, from all that is kept (agent_pane's terminalOutput): items {data (bytes), at, reset}, then {exit: its
   * code} once its process ends ({exit: null, none: true}: it had none). */
  async terminal(c: CallContext, a: Row): Promise<Streamed> {
    const channel = channelOf(a);
    const cols = whole(a.cols);
    const rows = whole(a.rows);
    let sid: string;
    if (truthy(a.open)) {
      const group = (await this.session(channel)) !== null ? null : await this.groupOf(c, a);
      sid = asText(
        await this.agents.call("open_terminal", {
          agent: channel,
          cols,
          rows,
          fullscreen: truthy(a.fullscreen),
          group,
        }),
      );
    } else {
      const row = await this.session(channel);
      sid = row !== null ? asText(row.session_id) : channel;
      if (row !== null && truthy(row.terminal) && cols > 0 && rows > 0)
        // one opened elsewhere: at the size drawn here -- a resize refused (another instance's agent, its instance
        // slow to answer) leaves its size as it is, and what it prints is shown all the same
        await this.agents.call("resize", { terminal: sid, cols, rows }).catch(() => null);
    }
    const output = terminalOutput(printedBy(this.agents), sid);
    const cancelled = () => c.signal.aborted;
    async function* items(): AsyncGenerator<Row> {
      try {
        for await (const got of output) {
          if (cancelled()) return;
          if (got === null) continue;
          const [name, value] = got;
          if (name === "out") yield { data: value.data, at: value.at, reset: value.reset };
          else yield { exit: value.code, ...(name === "none" ? { none: true } : {}) };
        }
      } finally {
        await output.return(undefined);
      }
    }
    return new Streamed(items());
  }

  /** What was typed in the agent's terminal, as typed (AgentAPI's type). */
  async type(_c: CallContext, a: Row): Promise<null> {
    const terminal = await this.terminalOf(channelOf(a));
    await this.agents.call("type", { terminal, data: bytesOf(a.data).toString("base64") });
    return null;
  }

  async resize(_c: CallContext, a: Row): Promise<null> {
    const terminal = await this.terminalOf(channelOf(a));
    await this.agents.call("resize", { terminal, cols: whole(a.cols), rows: whole(a.rows) });
    return null;
  }

  // ---------------------------------------------------------------- what it did: the image viewer

  /** The image call `call`'s result holds, as stored in event `row`: {type, data}. */
  async image(c: CallContext, a: Row): Promise<Row> {
    const row = whole(a.row);
    const call = asText(a.call);
    const group = await this.groupOf(c, a);
    const [mediaType, body] = (await this.agents.call("image", { row, call_id: call, group })) as [string, string];
    return { type: mediaType, data: Buffer.from(body ?? "", "base64") };
  }

  // ---------------------------------------------------------------- the agent itself

  /** A closed agent started again with no message: its terminal opened, cols x rows (the Terminal view's Open again:
   * AgentAPI's open_terminal), one not started here taken in by its group first. */
  async reopen(c: CallContext, a: Row): Promise<null> {
    const channel = channelOf(a);
    const group = (await this.session(channel)) !== null ? null : await this.groupOf(c, a);
    await this.agents.call("open_terminal", {
      agent: channel,
      cols: wholeOr(a, "cols", 120),
      rows: wholeOr(a, "rows", 32),
      fullscreen: truthy(a.fullscreen),
      group,
    });
    return null;
  }

  /** The reader's name for the agent ("": none) (AgentAPI's rename) -> {name, store, error, terminal}. */
  async rename(c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const name = asText(a.name);
    const group = await this.groupOf(c, a);
    const got = (await this.agents.call("rename", {
      agent: channel,
      name,
      group,
      harness: textOrNone(a, "harness"),
      cwd: textOrNone(a, "cwd"),
    })) as Row;
    try {
      this.parts.touched?.(channel, group); // (the reader's: the list's or Chat's rename)
    } catch (err) {
      // The agent is renamed already. A reader mark failure must not turn that into a failed rename.
      this.parts.say?.(`Could not record the reader's touch of ${channel} after agents.rename: ${String(err)}`);
    }
    return { name: got.name, store: got.store ?? null, error: got.error ?? null, terminal: got.terminal ?? false };
  }

  // ---------------------------------------------------------------- the group's history

  /** The group's model run over the prompt, in the background (AgentAPI's complete): the job as it is given. */
  async complete(c: CallContext, a: Row): Promise<unknown> {
    const group = await this.groupOf(c, a);
    const job = await this.agents.call("complete", {
      group,
      prompt: asText(a.prompt),
      instruction: asText(a.instruction),
      purpose: truthy(a.purpose) ? asText(a.purpose) : "complete",
      agent: optional(a, "channel"),
    });
    return this.agents.call("job", { job_id: job, wait: 0 });
  }

  async job(_c: CallContext, a: Row): Promise<unknown> {
    const job = asText(a.job);
    const wait = Math.max(0.0, Math.min(decimal(truthy(a.wait) ? a.wait : 0), JOB_WAIT));
    return this.agents.call("job", { job_id: job, wait }, { timeoutMs: (wait + 30) * 1000 });
  }

  async save(_c: CallContext, a: Row): Promise<unknown> {
    const named = truthy(a.harness) ? { harness: asText(a.harness) } : {}; // (none named: AgentAPI's default)
    return this.agents.call("save_for_harness", {
      kind: asText(a.kind),
      made: objectOf(a.made),
      target: asText(a.target),
      directory: truthy(a.directory) ? asText(a.directory) : "",
      version: truthy(a.version) ? asText(a.version) : "",
      ...named,
    });
  }

  // ---------------------------------------------------------------- its events, and what is its own beside them

  /** AgentAPI's events of the agent, as the call `a` asks them (agents.events'), from `after` on -> its page, JSON. */
  async eventsPage(
    a: Row,
    channel: string,
    group: string,
    after: number,
    readsAfter: number | null,
    before: number | null = null,
    scoped = false,
  ): Promise<Row> {
    const preview = a.preview;
    return (await this.agents.call("events", {
      agent: channel,
      group,
      after,
      before,
      types: a.types !== null && a.types !== undefined ? listOf(a.types).map(asText) : null,
      skip: a.skip !== null && a.skip !== undefined ? listOf(a.skip).map(asText) : null,
      limit: wholeOr(a, "limit", EVENTS_LIMIT),
      preview: preview === null || preview === undefined ? PREVIEW : Math.max(0, whole(preview)) || null,
      stored: truthy(a.stored),
      reads_after: readsAfter,
      // of each type named, its newest n alone; each text sent once (step 36's 2b: Chat's backend's first read)
      newest:
        a.newest !== null && a.newest !== undefined
          ? Object.fromEntries(Object.entries(objectOf(a.newest)).map(([t, n]) => [t, whole(n)]))
          : null,
      spans: truthy(a.spans),
      // some types never cut (step 36's 2c)
      uncut: a.uncut !== null && a.uncut !== undefined ? listOf(a.uncut).map(asText) : null,
      // the latest turn as Chat draws it, the rest outlined; each turn's start (step 36: Chat reads what it shows)
      tail: wholeOrNone(a, "tail"),
      openings: truthy(a.openings),
      digests: truthy(a.digests),
      ...(scoped ? { scoped: true } : {}),
    })) as Row;
  }

  /** A page of the agent's events (AgentAPI's `events`): its EventPage, as JSON. */
  async events(c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const group = await this.groupOf(c, a);
    return this.eventsPage(
      a,
      channel,
      group,
      wholeOr(a, "after", 0),
      wholeOrNone(a, "reads_after"),
      wholeOrNone(a, "before"),
      c.who.firstParty && c.who.name === "chat",
    );
  }

  /** One body of an event, whole (AgentAPI's `event_body`): {value}. */
  async eventBody(c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const row = whole(a.row);
    const path = listOf(a.path);
    const group = await this.groupOf(c, a);
    return { value: await this.agents.call("event_body", { agent: channel, row, path, group }) };
  }

  /** What each of a run of turns did (AgentAPI's `turn_counts`): by the rows they begin at, the last to `end`. */
  async turnCounts(c: CallContext, a: Row): Promise<unknown> {
    const group = await this.groupOf(c, a);
    return this.agents.call("turn_counts", {
      agent: channelOf(a),
      group,
      starts: listOf(a.starts).map((r) => whole(r)),
      end: wholeOrNone(a, "end"),
      left_out: a.left_out === null || a.left_out === undefined ? null : listOf(a.left_out).map((r) => whole(r)),
    });
  }

  /** A turn's files and commands (AgentAPI's `turn_files`), or one file of them with its lines (`turn_file`): the turn
   * by its rows (start, next, floor, late, the rows the context leaves out), its paths read from `cwd`. */
  async turnFiles(c: CallContext, a: Row, file: boolean): Promise<unknown> {
    const group = await this.groupOf(c, a);
    const span = {
      agent: channelOf(a),
      group,
      start: whole(a.start),
      next: wholeOrNone(a, "next"),
      floor: wholeOr(a, "floor", 0),
      late: wholeOrNone(a, "late"),
      cwd: textOrNone(a, "cwd") ?? "",
      left_out: a.left_out === null || a.left_out === undefined ? null : listOf(a.left_out).map((r) => whole(r)),
    };
    if (file) return this.agents.call("turn_file", { ...span, path: asText(a.path) });
    return this.agents.call("turn_files", {
      ...span,
      part: textOrNone(a, "part") ?? "all",
      first: wholeOr(a, "first", 0),
      last: wholeOrNone(a, "last"),
      index: wholeOrNone(a, "index"),
    });
  }

  /** Any agent closed, as the list's × closes it (the system tier's agents.close, Chat's: answered through agents/'
   * calls.ts, which closes an app's own for any other app): AgentAPI's `stop` -- its process ended, a turn it is in
   * cut off; its commands stopped by relationships/callbacks.ts's agent_closed. */
  async close(_c: CallContext, a: Row): Promise<null> {
    await this.agents.call("stop", { agent: channelOf(a) });
    return null;
  }

  /** Each call's answer (module doc), for the gate. */
  answers(): Record<string, Answer> {
    const ag = this.agents;
    const g = (c: CallContext, a: Row) => this.groupOf(c, a);
    const table: Record<string, Answer> = {
      "agents.view": (c, a) => this.views.view(c, a),
      "agents.live_reply": (c, a) => this.views.liveReply(c, a),
      "agents.switch_harness": async (_c, a) => {
        const channel = channelOf(a);
        const session = await this.session(channel);
        if (session?.gatherer !== a.group) throw new AppError("No managed agent in this group", 404);
        return ag.call("switch_harness", { agent: channel, harness: asText(a.harness) }, { timeoutMs: 250_000 });
      },
      "agents.dismiss_notice": async (c, a) => {
        await ag.call("dismiss_notice", { agent: channelOf(a), group: await g(c, a), notice: objectOf(a.notice) });
        return null;
      },
      "agents.detail": async (c, a) => {
        const channel = channelOf(a);
        return ag.call("detail", { agent: channel, group: await g(c, a) });
      },
      "agents.upload": (c, a) => this.upload(c, a),
      "agents.stage_images": (c, a) => this.stageImages(c, a),
      "agents.terminal": (c, a) => this.terminal(c, a),
      "agents.type": (c, a) => this.type(c, a),
      "agents.resize": (c, a) => this.resize(c, a),
      "agents.events": (c, a) => this.events(c, a),
      "agents.watch_events": (c, a) => this.views.watchEvents(c, a),
      "agents.event_body": (c, a) => this.eventBody(c, a),
      "agents.turn_files": (c, a) => this.turnFiles(c, a, false),
      "agents.turn_file": (c, a) => this.turnFiles(c, a, true),
      "agents.turn_counts": (c, a) => this.turnCounts(c, a),
      "agents.now": (c, a) => this.views.now(c, a),
      "agents.image": (c, a) => this.image(c, a),
      "agents.history": async (c, a) => {
        const channel = channelOf(a);
        const first = whole(a.first);
        const last = a.last ?? null;
        return ag.call("agent_history", { agent: channel, first_row: first, last_row: last, group: await g(c, a) });
      },
      "agents.context": async (c, a) => {
        const read = whole(a.read);
        return ag.call("read", { read_id: read, group: await g(c, a) });
      },
      "agents.rename": (c, a) => this.rename(c, a),
      "agents.reopen": (c, a) => this.reopen(c, a),
      "agents.discard": async (_c, a) => {
        await ag.call("discard", { agent: channelOf(a) });
        return null;
      },
      "agents.group_events": async (c, a) =>
        ag.call("group_events", {
          group: await g(c, a),
          agent: a.channel ?? null,
          after: wholeOr(a, "after", 0),
          limit: numberOr(a, "limit", 5000),
          preview: numberOr(a, "preview", 300),
        }),
      "agents.tasks": async (c, a) => ag.call("tasks", { group: await g(c, a), agent: a.channel ?? null }),
      "agents.find": async (c, a) => {
        const group = await g(c, a);
        return ag.call("find", {
          group,
          query: asText(a.q),
          agent: a.channel ?? null,
          around: numberOr(a, "around", 90),
          limit: numberOr(a, "limit", 2000),
        });
      },
      "agents.picked_events": async (c, a) => ag.call("picked_events", { group: await g(c, a), rows: listOf(a.rows) }),
      "agents.stored_events": async (c, a) => ({
        events: await ag.call("stored_events", { group: await g(c, a), rows: listOf(a.rows) }),
      }),
      "agents.event_parts": async (c, a) => {
        const row = whole(a.row);
        return ag.call("event_parts", { row, group: await g(c, a) });
      },
      "history.build": async (c, a) => {
        const channel = channelOf(a);
        return ag.call("build", { agent: channel, group: await g(c, a) });
      },
      "history.complete": (c, a) => this.complete(c, a),
      "history.job": (c, a) => this.job(c, a),
      "history.stop": async (_c, a) => {
        await ag.call("stop_job", { job_id: asText(a.job) });
        return null;
      },
      "history.save": (c, a) => this.save(c, a),
    };
    return Object.fromEntries(Object.entries(table).map(([k, fn]) => [k, refusals(fn)]));
  }
}

/** `send`'s app's own message (AgentAPI's `said`, `note`): with `said`, the message is the calling app's -- its sender
 * the app's name, set here from the call, never from its args; (1.16) its kind's `shared` and `kept`, with their line,
 * as the app's manifest says (said.ts's `messageClass`), never as its args do -- and, with `note`, not typed and never waking the agent
 * but kept as a note in the stream named for the app (its label); a note without `said` refused: it is never the
 * user's. None of these: the user's own message, as before. */
export function saidOf(c: CallContext, a: Row): Row {
  const said = a.said,
    note = truthy(a.note);
  if (said === undefined || said === null) {
    if (note) throw new AppError("agents.send: a note is the app's own message -- `said`, please", 400);
    return {};
  }
  if (typeof said !== "object" || Array.isArray(said)) throw new AppError("agents.send: `said` is an object", 400);
  const s = said as Row;
  const kept: Row = { kind: typeof s.kind === "string" ? s.kind : null, by_user: s.by_user === true };
  if (s.fields && typeof s.fields === "object" && !Array.isArray(s.fields)) kept.fields = s.fields;
  if (kept.by_user !== true) Object.assign(kept, messageClass(c.who.manifest, kept.kind, kept.fields, a.text)); // (1.16)
  return {
    sender: c.who.name,
    said: kept,
    ...(note ? { note: c.who.manifest.label || c.who.name } : {}),
  };
}
