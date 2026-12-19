// The platform's side, in memory, as lighthouse_app.testing's FakePlatform is: every call an app's backend makes
// answered, each checked against its manifest as the platform checks it (the protocol's capability check, which the
// interface's test vectors pin), and what it did recorded. It speaks the protocol itself, over a pair of pipes, so what
// passes here is what goes over an app's stdin and stdout. FakeLighthouse (testing.ts) drives an app with it.
import {
  check,
  compatible,
  failure,
  Streamed,
  TYPED,
  checkArguments,
  type Incoming,
  type Message,
} from "@lighthouse/protocol";
import { randomBytes } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Readable, Writable } from "node:stream";
import { instanceOf, type FileAt, type Instance } from "./answers.ts";
import { PROTOCOL } from "./calls.gen.ts";
import { firstParty, settingValue, type Manifest } from "./manifest.ts";
import { closed, started, stateOf } from "./fake-agents.ts";
import { calledApp, used } from "./fake-apps.ts";
import { Changes, FakePane } from "./fake-pane.ts";
import { FakeLink } from "./fake-link.ts";
import { FakeShell } from "./fake-shell.ts";
import { Pipe } from "./pipe.ts";

const CONTEXT_TYPES = ["context_stream", "environment_update"];
const id = () => randomBytes(8).toString("hex");
const without = (o: Args, key: string): Args => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
type Args = Record<string, unknown>;
type Row = {
  row_id: number;
  type: string;
  payload: unknown;
  text?: unknown;
  at: number;
  id?: string;
  /** (1.25) the agent it is of, as the platform names it in what it answers: its properties' `channel` */
  agent?: unknown;
  properties: Args;
};

/** The platform's hello: its protocol, the calls it serves (every backend call of the definition's, and the system
 * tier's of the system capabilities `system` -- the backend's of them: none of the page's), the app's label. */
export function hello(calls: readonly string[] | null, label: string, system: readonly string[]): Message {
  const mine = Object.entries(TYPED.system)
    .filter(([, c]) => system.includes(c.capability || "") && c.where !== "panel")
    .map(([n]) => n);
  const served =
    calls ??
    [
      ...new Set([
        ...Object.entries(TYPED.calls)
          .filter(([, c]) => c.where !== "panel")
          .map(([n]) => n),
        ...mine,
      ]),
    ].sort();
  return { protocol: PROTOCOL, calls: [...served], ...(label ? { label } : {}) };
}

export interface FakeDocs {
  [method: string]: (args: Args) => unknown;
}

export class FakePlatform {
  readonly name: string;
  readonly manifest: Manifest | null;
  readonly group: string;
  docs: FakeDocs | null;
  pipe: Pipe | null = null;
  /** Its end of the connection, the hellos made: the Peer of the attachment now, and a reattach (fake-link.ts). */
  link: FakeLink | null = null;
  readonly instances = new Map<string, Instance>();
  readonly attached = new Map<string, string[]>();
  /** (1.18) The instances' own agents (agents.list's `own`), each "<instance id> <channel>": each agents.start
   * started attached, each attached with `own`. */
  readonly ownAgents = new Set<string>();
  /** What the app did: every call, in order, its instance as its id ({call, args}); those refused, and why. */
  readonly calls: { call: string; args: Args }[] = [];
  readonly refused: { call: string; message: string }[] = [];
  /** The events inserted, each {row_id, type, payload, text, at, id?, properties}. */
  readonly rows: Row[] = [];
  /** panels.tell: [instance id, message]. */
  readonly told: [string, unknown][] = [];
  readonly notices: Args[] = [];
  readonly cleared: [string, string][] = [];
  readonly sent: [string, string][] = [];
  readonly answered: [string, string, Args][] = [];
  readonly interrupted: string[] = [];
  readonly started: Args[] = [];
  /** (1.19) agents.close's: the channels it closed. */
  readonly agentsClosed: string[] = [];
  /** The instances the app closed itself (instances.close). */
  readonly closed: string[] = [];
  /** (1.4) badges.set's, as they are now: "<instance id> <badge> <channel>" -> {value, tip} (taken off: gone); and
   * status.set's: item -> {text, tip} (hidden: gone). */
  readonly badges = new Map<string, { value: string; tip: string }>();
  readonly status = new Map<string, { text: string; tip: string }>();
  /** What it answers: an agent's state (by channel), transcripts, the group's actors, the harnesses, the panels open
   * (by instance id), the user's settings, a system call's answer (a value, or fn(args)). */
  readonly states: Record<string, Args> = {};
  readonly transcripts: Record<string, Args[]> = {};
  actors: Args[] = [];
  harnesses: Args[] = [{ name: "harness", label: "A harness" }]; // (as the test sets them: the fake names none)
  readonly panels: Record<string, number> = {};
  settings: Args = {};
  readonly answers: Record<string, unknown> = {};
  /** The system tier's agent's pane (`chat`): its views, terminals, what was typed (fake-pane.ts). */
  readonly pane: FakePane;
  /** The system tier's shell's calls (home, organize, layout, ...): the home it lists, the items pushed to a stream
   * (fake-shell.ts). */
  readonly shell: FakeShell;
  home: string | null;
  #data: string | null;
  readonly #own: string[] = [];
  readonly #changes = new Changes();
  #ended = 0;

  constructor(
    name: string,
    manifest: Manifest | null,
    o: { data?: string; home?: string; docs?: FakeDocs; group?: string } = {},
  ) {
    this.name = name;
    this.manifest = manifest;
    this.group = o.group || "group";
    this.docs = o.docs || null;
    this.#data = o.data || null;
    this.home = o.home || null;
    this.pane = new FakePane(this.#changes, () => this._data_home());
    this.shell = new FakeShell(this.#changes, this);
  }

  // ---------------------------------------------------------------- the connection

  /** This platform answering an app over `input` and `output`: the hellos (the app's first), then served. */
  async connect(input: Readable, output: Writable, calls: readonly string[] | null = null): Promise<Message> {
    const pipe = (this.pipe = new Pipe(input, output, `fake lighthouse for ${this.name}`));
    const first = await pipe.first();
    const theirs = (first?.hello || null) as Message | null;
    if (!theirs)
      throw failure("gone", `${this.name}: it said no hello (${pipe.why || "its first message was not one"})`);
    const m = this.manifest;
    const system = m && firstParty(m) ? TYPED.systemCapabilities.filter((c) => !!m.capabilities?.[c]) : [];
    const refused = compatible(theirs.protocol, PROTOCOL)
      ? null
      : `${String(theirs.app)} speaks protocol ${String(theirs.protocol)}, this Lighthouse ${PROTOCOL}`;
    pipe.send({ hello: { ...hello(calls, m?.label || "", system), ...(refused ? { refused } : {}) } });
    if (refused) {
      pipe.close(refused);
      throw failure("refused", refused);
    }
    this.link = new FakeLink(pipe, theirs, `fake lighthouse for ${this.name}`, (c, a, inc) => this.serve(c, a, inc));
    return theirs;
  }

  /** The platform attaching the app again (the protocol's reattach), as it does once a dropped stream to the app's
   * process is back: what it was asking the app failed ("gone"), the streams between them ended, its hello sent again
   * with `reattach` -- `calls`, what it says it serves now (null: every backend call) -- and the app's hello again
   * waited for, what comes before it passed over -> that hello. Refused: the app's first hello did not say it takes one. */
  async reattach(calls: readonly string[] | null = null): Promise<Message> {
    if (!this.link) throw failure("gone", "not connected");
    const m = this.manifest;
    const system = m && firstParty(m) ? TYPED.systemCapabilities.filter((c) => !!m.capabilities?.[c]) : [];
    return this.link.reattach(hello(calls, m?.label || "", system));
  }

  /** One of the app's handlers called, as the platform calls it: its value, or {stream, id} for a stream. */
  async ask(handler: string, args: Args): Promise<unknown> {
    if (!this.link) throw failure("gone", "not connected");
    const got = await this.link.peer.request(handler, args);
    return "value" in got ? got.value : got;
  }

  close(): void {
    this.pipe?.close();
    for (const d of this.#own) fs.rmSync(d, { recursive: true, force: true });
  }

  // ---------------------------------------------------------------- serving the app's calls

  serve(call: string, args: Args, inc: Incoming): unknown {
    const inst = "instance" in args ? this.#instance(args.instance) : null;
    const attached = inst ? [...(this.attached.get(inst.id) || [])] : [];
    const known = TYPED.calls[call] || TYPED.system[call];
    if (!known || known.where === "panel") throw failure("not_found", `${call}: not a call the backend makes`);
    const rest = without(args, "instance");
    this.calls.push({ call, args: { ...rest, ...(inst ? { instance: inst.id } : {}) } });
    try {
      if (this.manifest) check(this.manifest, call, args, attached, "backend", firstParty(this.manifest));
      else checkArguments(call, known, args);
    } catch (e) {
      if ((e as { kind?: string }).kind === "refused") this.refused.push({ call, message: (e as Error).message });
      throw e;
    }
    const [part, what] = call.split(".");
    if (part === "docs") return this.#docs(what, rest);
    const own = (this as unknown as Record<string, unknown>)[`_${part}_${what}`];
    if (typeof own === "function") return own.call(this, inst, args, inc);
    if (TYPED.system[call] && this.pane.serves(call)) return this.pane.serve(call, args, inc);
    if (TYPED.system[call] && !(call in this.answers) && this.shell.serves(call))
      return this.shell.serve(call, rest, inc);
    if (TYPED.system[call]?.stream) return this.shell.pushes(call, rest, inc);
    if (TYPED.system[call]) {
      const got = this.answers[call] ?? (TYPED.system[call].returns === "null" ? null : {});
      return typeof got === "function" ? (got as (a: Args) => unknown)(rest) : got;
    }
    throw failure("not_found", `${call}: the fake has no answer for it`);
  }

  #instance(d: unknown): Instance {
    const iid = d && typeof d === "object" ? (d as { id?: unknown }).id : undefined;
    const got = this.instances.get(String(iid));
    if (!got) throw failure("not_found", `${String(iid)}: no open instance of ${this.name}`);
    return got;
  }

  /** Every stream waiting for a change told of one. */
  ring(): void {
    this.#changes.ring();
  }
  /** A change, or `ms` gone by. */
  changed(ms = 500): Promise<void> {
    return this.#changes.changed(ms);
  }

  state(channel: string): Args {
    return stateOf(this, channel);
  }

  _agents_attached(inst: Instance) {
    return [...(this.attached.get(inst.id) || [])];
  }
  _agents_list(inst: Instance, args: Args) {
    const mine = this.attached.get(inst.id) || [];
    const listed = mine.map((c) => ({
      channel: c,
      agent: c, // (1.25) as the platform names it, beside `channel`
      name: this.state(c).name,
      avatar: null,
      folder: inst.folder,
      status: this.state(c).status,
      own: this.ownAgents.has(`${inst.id} ${c}`),
    }));
    const others = this.actors
      .filter((a) => !mine.includes(String(a.channel)))
      .map((a) => ({ own: false, ...a, agent: a.agent ?? a.channel }));
    return args.all ? [...listed, ...others] : listed;
  }
  _agents_harnesses() {
    return this.harnesses.map((h) => ({ ...h }));
  }
  async _agents_attach(inst: Instance, args: Args) {
    await this.attach(inst, String(args.channel));
    return null;
  }
  async _agents_detach(inst: Instance, args: Args) {
    await this.detach(inst, String(args.channel));
    return null;
  }
  _agents_state(_: Instance, args: Args) {
    return this.state(String(args.channel));
  }
  _agents_states(inst: Instance, args: Args, inc: Incoming) {
    const channels = () => {
      const mine = this.attached.get(inst.id) || [];
      return args.all
        ? [...mine, ...this.actors.map((a) => String(a.channel)).filter((c) => !mine.includes(c))]
        : [...mine];
    };
    async function* items(self: FakePlatform) {
      const seen: Record<string, string> = {};
      while (!inc.cancelled) {
        for (const c of channels()) {
          const now = JSON.stringify(self.state(c));
          if (seen[c] !== now) {
            seen[c] = now;
            yield { channel: c, agent: c, state: self.state(c) };
          }
        }
        await self.changed();
      }
    }
    return new Streamed(items(this), () => this.ring());
  }
  _agents_send(_: Instance, args: Args) {
    this.sent.push([String(args.channel), String(args.text)]);
    if (this.manifest && this.manifest.capabilities?.chat && firstParty(this.manifest))
      return { channel: args.channel, queued: false, terminal: String(args.channel) in this.pane.terminals }; // (the system tier's, as before)
    return { channel: args.channel, agent: args.channel };
  }
  _agents_answer(_: Instance, args: Args) {
    this.answered.push([String(args.channel), String(args.call), { ...(args.choice as Args) }]);
    return null;
  }
  _agents_interrupt(_: Instance, args: Args) {
    this.interrupted.push(String(args.channel));
    return null;
  }
  _agents_transcript(_: Instance, args: Args) {
    const after = Number(args.after) || 0;
    return { items: (this.transcripts[String(args.channel)] || []).filter((i) => Number(i.row_id || 0) > after) };
  }
  // (fake-agents.ts: (1.18) the instance's own; (1.19) at work till its turn ends)
  _agents_start = (inst: Instance, args: Args) => started(this, inst, args);
  _apps_use = (inst: Instance, args: Args) => used(this, inst, args); // (fake-apps.ts: (1.32) another app used)
  _apps_call = (inst: Instance, args: Args) => calledApp(this, inst, args);
  _agents_close(inst: Instance, args: Args, inc: Incoming) {
    return closed(this, inst, args, inc); // (1.19) one of its own alone
  }

  rowsOf(inst: Instance, types: string[], after: number, channel: unknown, limit: number): Row[] {
    const out: Row[] = [];
    for (const r of this.rows) {
      const p = r.properties;
      const own = r.type.startsWith(`${this.name}.`) || r.type.startsWith("app_") || CONTEXT_TYPES.includes(r.type);
      if (!types.includes(r.type) || r.row_id <= after || (own && p.instance !== inst.id)) continue;
      if (channel !== undefined && channel !== null && p.channel !== channel) continue;
      out.push({ ...r, agent: p.channel ?? null }); // (1.25) its agent, as the platform names it
    }
    return out.slice(0, Math.max(1, limit));
  }
  _events_read(inst: Instance, args: Args) {
    return this.rowsOf(
      inst,
      (args.types as unknown[]).map(String),
      Number(args.after) || 0,
      args.channel,
      Number(args.limit) || 500,
    );
  }
  _events_subscribe(inst: Instance, args: Args, inc: Incoming) {
    const types = (args.types as unknown[]).map(String);
    if (args.channel !== undefined && !(this.attached.get(inst.id) || []).includes(String(args.channel)))
      throw failure("refused", `${String(args.channel)}: not an agent attached to this instance`);
    const began = this.#ended;
    async function* items(self: FakePlatform) {
      let last = Number(args.after) || 0;
      while (!inc.cancelled && self.#ended === began) {
        const top = self.rows.length ? self.rows[self.rows.length - 1].row_id : 0; // (rows past it: the next look's)
        for (const r of self.rowsOf(inst, types, last, args.channel, 10000)) {
          if (r.row_id > top) break;
          yield r;
        }
        last = Math.max(last, top); // every row so far looked at, its own or not
        if (!self.rows.some((r) => r.row_id > last)) await self.changed();
      }
    }
    return new Streamed(items(this), () => this.ring());
  }
  _events_insert(inst: Instance, args: Args) {
    const channel = args.channel as string | undefined;
    if (channel !== undefined && !(this.attached.get(inst.id) || []).includes(channel))
      throw failure("refused", `${channel}: not an agent attached to this instance`);
    for (const e of args.events as Args[]) {
      if (!e || typeof e !== "object" || typeof e.type !== "string" || !("payload" in e))
        throw failure("invalid", `not an event: ${JSON.stringify(e).slice(0, 120)}`);
    }
    for (const e of args.events as Args[]) {
      const eid = typeof e.id === "string" && e.id ? e.id : null;
      if (eid && this.rows.some((r) => r.id === eid && r.properties.channel === channel)) continue; // stored once
      this.rows.push({
        row_id: this.rows.length + 1,
        type: String(e.type),
        payload: e.payload,
        text: e.text ?? null,
        at: Date.now() / 1000,
        ...(eid ? { id: eid } : {}),
        properties: {
          ...((e.properties as Args) || {}),
          app: this.name,
          instance: inst.id,
          ...(channel ? { channel } : {}),
        },
      });
    }
    this.ring();
    return null;
  }
  async _tools_call(inst: Instance, args: Args) {
    const tool = String(args.tool);
    const t = this.manifest?.tools.find((x) => x.name === tool);
    if (this.manifest && !t) throw failure("not_found", `${tool}: not a tool of ${this.manifest.label}`);
    if (t?.handled_by === "panel")
      throw failure("refused", `${tool}: its panel answers it, and the fake Lighthouse has no panel`);
    return this.ask("tool", {
      instance: { ...inst },
      tool,
      args: { ...((args.args as Args) || {}) },
      caller: { gatherer: inst.gatherer },
    });
  }
  _notices_send(inst: Instance, args: Args) {
    const nid = randomBytes(6).toString("hex");
    this.notices.push({
      id: nid,
      instance: inst.id,
      title: args.title,
      text: args.text || "",
      key: args.key ?? null,
      show: args.show === undefined ? ["ag"] : [...(args.show as unknown[])],
      where: args.where ?? null,
    });
    return nid;
  }
  _badges_set(inst: Instance, args: Args) {
    const key = `${inst.id} ${String(args.badge)} ${String(args.channel)}`;
    if (args.value) this.badges.set(key, { value: String(args.value), tip: String(args.tip || "") });
    else this.badges.delete(key);
    return null;
  }
  _status_set(_inst: Instance | null, args: Args) {
    if (args.text) this.status.set(String(args.item), { text: String(args.text), tip: String(args.tip || "") });
    else this.status.delete(String(args.item));
    return null;
  }
  _notices_clear(inst: Instance, args: Args) {
    this.cleared.push([inst.id, String(args.which)]);
    return null;
  }
  #docs(what: string, args: Args): unknown {
    if (!this.docs) throw failure("refused", "the fake Lighthouse has no shared files: give it `docs`");
    const fn = this.docs[what];
    if (typeof fn !== "function") throw failure("not_found", `docs.${what}: the fake's \`docs\` has no such method`);
    return fn.call(this.docs, args);
  }
  _panels_tell(inst: Instance, args: Args) {
    this.told.push([inst.id, args.message]);
    return null;
  }
  _panels_count(inst: Instance) {
    return this.panels[inst.id] || 0;
  }
  _instances_list() {
    return [...this.instances.values()].map((i) => ({ ...i }));
  }
  async _instances_close(inst: Instance) {
    await this.closeInstance(inst);
    this.closed.push(inst.id);
    return null;
  }
  /** (1.29) What the instance shows now, its app's word: its title and a line more, as the platform keeps them. */
  _instances_retitle(inst: Instance, { title, detail }: Args) {
    return this.instances.set(inst.id, { ...inst, title: String(title ?? ""), detail } as Instance) && null;
  }
  _data_folder() {
    if (!this.#data) this.#own.push((this.#data = fs.mkdtempSync(path.join(os.tmpdir(), `lh-${this.name}-data-`))));
    fs.mkdirSync(this.#data, { recursive: true });
    return this.#data;
  }
  _data_home() {
    if (!this.home) this.#own.push((this.home = fs.mkdtempSync(path.join(os.tmpdir(), `lh-${this.name}-home-`))));
    return this.home;
  }
  /** Each declared setting: the user's value, else its default. */
  _settings_get() {
    return { ...Object.fromEntries((this.manifest?.settings || []).map((s) => [s.name, s.default])), ...this.settings };
  }

  // ---------------------------------------------------------------- driving the app, as the platform does

  /** A new instance, opened by its `open` handler -> it, its title and data the app's. */
  async open(o: { folder?: string; args?: Args; gatherer?: string; id?: string } = {}): Promise<Instance> {
    const made = instanceOf({
      id: o.id || id(),
      app: this.name,
      gatherer: o.gatherer || this.group,
      folder: o.folder ? fs.realpathSync(o.folder) : null,
    });
    this.instances.set(made.id, made);
    if (!this.attached.has(made.id)) this.attached.set(made.id, []);
    const got = instanceOf(await this.ask("open", { instance: { ...made }, args: { ...(o.args || {}) } }));
    const now = instanceOf({ ...made, title: got.title, data: got.data });
    this.instances.set(now.id, now);
    return now;
  }
  async closeInstance(inst: Instance): Promise<void> {
    await this.ask("close", { instance: { ...inst } });
    this.instances.delete(inst.id);
    this.attached.delete(inst.id);
  }
  /** Agent `channel` attached to `inst`, its `attached` handler told; `own` (1.18), one the app made for it, as its
   * [[agents]] make them: agents.list says it is its own. */
  async attach(inst: Instance, channel: string, own = false): Promise<void> {
    if (own) this.ownAgents.add(`${inst.id} ${channel}`);
    const mine = this.attached.get(inst.id) || [];
    if (mine.includes(channel)) return;
    this.attached.set(inst.id, [...mine, channel]);
    this.ring();
    await this.ask("attached", { instance: { ...inst }, channel, agent: channel });
  }
  async detach(inst: Instance, channel: string): Promise<void> {
    const mine = this.attached.get(inst.id) || [];
    if (!mine.includes(channel)) return;
    this.ownAgents.delete(`${inst.id} ${channel}`);
    this.attached.set(
      inst.id,
      mine.filter((c) => c !== channel),
    );
    this.ring();
    await this.ask("detached", { instance: { ...inst }, channel, agent: channel });
  }
  /** The user's change of the app's settings, as the Apps page makes one: each value checked, kept, and its
   * settings_changed handler told -> all of them now. */
  async setSettings(values: Args): Promise<Args> {
    for (const [name, value] of Object.entries(values)) {
      const declared = this.manifest?.settings.find((s) => s.name === name);
      if (this.manifest && !declared) throw failure("invalid", `${name}: not a setting of ${this.manifest.label}`);
      this.settings[name] = declared ? settingValue(declared, value) : value;
    }
    const now = this._settings_get();
    await this.ask("settings_changed", { settings: now });
    return now;
  }
  /** A panel of `inst` connected (panel_opened) -> its id. */
  async panelOpen(inst: Instance): Promise<string> {
    const panel = id();
    this.panels[inst.id] = (this.panels[inst.id] || 0) + 1;
    await this.ask("panel_opened", { instance: { ...inst }, panel });
    return panel;
  }
  async panelClose(inst: Instance, panel: string): Promise<void> {
    this.panels[inst.id] = Math.max(0, (this.panels[inst.id] || 0) - 1);
    await this.ask("panel_closed", { instance: { ...inst }, panel });
  }
  /** Every events.subscribe stream ended from the platform's side, as a platform going ends them. */
  endSubscriptions(): void {
    this.#ended += 1;
    this.ring();
  }
  setState(channel: string, state: Args): void {
    this.states[channel] = { ...(this.states[channel] || {}), ...state };
    this.ring();
  }
  /** The real path of the file a request's answer names (Response.fileAt), if the app may serve it, as the platform
   * checks it: a regular file under its data folder, the instance's folder, its own folder, or (docs) the root it
   * names. Refused, NotFound. */
  servedFile(inst: Instance | null, named: FileAt): string {
    let real: string;
    try {
      real = fs.realpathSync(named.path);
    } catch {
      throw failure("not_found", `${named.path}: no such file`);
    }
    const docs = !!this.manifest?.capabilities?.docs || (!this.manifest && !!this.docs);
    const folders = [this._data_folder(), inst?.folder, this.manifest?.folder, docs ? named.root : null].filter(
      (f): f is string => !!f,
    );
    const under = folders.some((f) => {
      try {
        const r = fs.realpathSync(f);
        return real === r || real.startsWith(r + path.sep);
      } catch {
        return false;
      }
    });
    if (!path.isAbsolute(named.path) || !under || !fs.statSync(real).isFile())
      throw failure("refused", `${named.path}: not a file ${this.name} may serve`);
    return real;
  }
}
