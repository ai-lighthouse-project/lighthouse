// A fake Lighthouse, for an app backend's unit tests (`@lighthouse/app/testing`), as lighthouse_app.testing's FakeLighthouse is a
// Python one's: the app's `setup(lighthouse)` given the object of an app connected, in the test's process, to an in-memory
// platform (fake-platform.ts) that serves every call of the definition, checks each against the app's manifest as the
// platform does, and records what the app did. The two talk over the protocol itself, through a pair of pipes.
//
//   const fake = await FakeLighthouse.start(setup, { folder });      // its app.toml read: what it may call
//   const inst = await fake.open({ folder: "/tmp/x" });           // its instances.onOpen, as the platform opens one
//   await fake.attach(inst, "c1");                                // an agent attached: its agents.onAttached
//   await fake.attach(inst, "c2", true);                          // (1.18) one the app made: agents.list's `own`
//   await fake.text(inst, "add", { text: "milk" }, "c1");         // its tool, as agent c1 calls it: the result's text
//   (await fake.request(inst, "GET", "count")).json();           // its panel's request: a Response
//   fake.rows, fake.told, fake.notices, fake.sent, fake.calls     // what it did
//   fake.setState("agent-1", { status: "idle", turn_over: true }) // an agent's state: (1.19) a job's turn ended
//   await fake.close();
//
// What it drives: open, close (an instance; none: the whole fake, the app's run() resolving), sleep, folded, attach,
// detach, tool, text, request (`panel`: as that panel asked; a stream's items as they come: frames [head, data],
// events [name, value], chunks bytes), json, guard, scheduled, takesOver, native, panelOpen, panelClose, setSettings,
// endSubscriptions, command (1.4: one of its [[commands]] run as the user picks it, on a target -- the palette's by
// default -- refused unless its manifest offers it there), reattach (the platform attaching the app again, as after a
// dropped stream to its process: the protocol's reattach hello, the app's hello again its answer). What it records and answers: the FakePlatform's (its
// fields, read through the fake: badges and status among them).
import type { LighthouseStream } from "@lighthouse/protocol";
import { PassThrough } from "node:stream";
import { Response, type Instance } from "./answers.ts";
import { connectOver } from "./app.ts";
import { FakePlatform, type FakeDocs } from "./fake-platform.ts";
import { loadManifest, offers, type Manifest } from "./manifest.ts";
import type { Session } from "./session.ts";
import type { Lighthouse } from "./types.ts";

export { FakePlatform, hello, type FakeDocs } from "./fake-platform.ts";
export { appsOf, type FakeApps } from "./fake-apps.ts"; // (1.32) the other apps an app uses, as the fake has them
export { firstParty, loadManifest, manifestOf, offers, type Manifest } from "./manifest.ts";

type Args = Record<string, unknown>;
type Caller = string | Args | null | undefined;

export interface FakeOptions {
  /** The app's folder: its app.toml says its name and what it may call. */
  folder?: string;
  /** Its manifest, read already (manifestOf / loadManifest); null: every call allowed, its arguments still checked. */
  manifest?: Manifest | null;
  /** Its name, where it has no manifest. */
  name?: string;
  /** What data.folder and data.home answer, from the first call on (a setup that reads them as it starts). */
  data?: string;
  home?: string;
  /** The shared files: an object with the methods docs.* names, each called with the call's arguments. */
  docs?: FakeDocs;
  /** The calls its hello says it serves (lighthouse.has); default every backend call, and the system tier's of a first
   * party app. */
  calls?: readonly string[];
}

/** A stream an app answered with: its items as they come; `send` one the other way (a two-way stream: the desktop
 * link); `close` it from the platform's side. */
export interface FakeStream {
  readonly items: LighthouseStream<unknown>;
  send(item: unknown): void;
  close(): void;
}

/** A tool call's caller as the platform hands it: the agent `caller` (its channel) of the instance's group, both ways
 * (1.25: `agent` and `channel`); an object as given, its agent named both ways; none, the user's. */
const who = (inst: Instance, caller: Caller): Args => {
  if (typeof caller === "string") return { channel: caller, agent: caller, gatherer: inst.gatherer };
  const given: Args = { ...(caller || {}) };
  const agent = given.channel || given.agent;
  return agent ? { ...given, channel: agent, agent } : given;
};

export class FakeLighthouse {
  readonly platform: FakePlatform;
  readonly session: Session;
  /** The object the app's handlers have. */
  readonly lighthouse: Lighthouse;
  readonly #ran: Promise<void>;

  private constructor(platform: FakePlatform, session: Session, ran: Promise<void>) {
    this.platform = platform;
    this.session = session;
    this.lighthouse = session.lighthouse;
    this.#ran = ran;
  }

  /** `setup` run on the object of an app connected to a fake platform: its handlers registered, then served. */
  static async start(setup: (lighthouse: Lighthouse) => unknown, o: FakeOptions = {}): Promise<FakeLighthouse> {
    const manifest = o.manifest !== undefined ? o.manifest : o.folder ? loadManifest(o.folder) : null;
    const name = o.name || manifest?.name || "app";
    const platform = new FakePlatform(name, manifest, { data: o.data, home: o.home, docs: o.docs });
    const toApp = new PassThrough(),
      fromApp = new PassThrough();
    const [, session] = await Promise.all([
      platform.connect(fromApp, toApp, o.calls || null),
      connectOver(toApp, fromApp, name),
    ]);
    try {
      await setup(session.lighthouse);
    } catch (e) {
      platform.close();
      throw e;
    }
    return new FakeLighthouse(platform, session, session.lighthouse.run());
  }

  // -- what it recorded, and what it answers with: the platform's

  get rows() {
    return this.platform.rows;
  }
  get told() {
    return this.platform.told;
  }
  get notices() {
    return this.platform.notices;
  }
  get cleared() {
    return this.platform.cleared;
  }
  get sent() {
    return this.platform.sent;
  }
  get answered() {
    return this.platform.answered;
  }
  get interrupted() {
    return this.platform.interrupted;
  }
  get started() {
    return this.platform.started;
  }
  /** (1.19) agents.close's: the channels it closed. */
  get agentsClosed() {
    return this.platform.agentsClosed;
  }
  get closed() {
    return this.platform.closed;
  }
  /** (1.4) badges.set's as they are now ("<instance id> <badge> <channel>" -> {value, tip}); status.set's (item ->
   * {text, tip}). */
  get badges() {
    return this.platform.badges;
  }
  get status() {
    return this.platform.status;
  }
  get calls() {
    return this.platform.calls;
  }
  get refused() {
    return this.platform.refused;
  }
  get states() {
    return this.platform.states;
  }
  get panels() {
    return this.platform.panels;
  }
  get answers() {
    return this.platform.answers;
  }
  get settings() {
    return this.platform.settings;
  }
  /** The system tier's agent's pane, as the fake plays it (a first party app's): views, terminals, what was typed. */
  get pane() {
    return this.platform.pane;
  }
  /** The system tier's shell's calls, as the fake plays them (a first party app's): the home it lists (setHome), the
   * items pushed to a stream (push). */
  get shell() {
    return this.platform.shell;
  }
  /** The payloads of the events it inserted (of type `kind`). */
  events(kind?: string): unknown[] {
    return this.platform.rows.filter((r) => !kind || r.type === kind).map((r) => r.payload);
  }

  // -- the app's handlers

  open(o: { folder?: string; args?: Args; gatherer?: string } = {}): Promise<Instance> {
    return this.platform.open(o);
  }
  /** `inst` closed (its instances.onClose); none given, the whole fake: the app's connection ends, its run() resolves,
   * its followers closed. */
  async close(inst?: Instance): Promise<void> {
    if (inst) return this.platform.closeInstance(inst);
    this.platform.close();
    await this.#ran;
  }
  async sleep(inst: Instance): Promise<void> {
    await this.platform.ask("sleep", { instance: { ...inst } });
  }
  /** Agent `channel` attached to `inst`; `own` (1.18), one the app made for it: agents.list says it is its own. */
  attach(inst: Instance, channel: string, own = false): Promise<void> {
    return this.platform.attach(inst, channel, own);
  }
  detach(inst: Instance, channel: string): Promise<void> {
    return this.platform.detach(inst, channel);
  }
  async folded(inst: Instance, was: string, title = ""): Promise<void> {
    await this.platform.ask("folded", { instance: { ...inst }, was, title: title || was });
  }
  /** Its tool called: by the agent `caller` (a channel), or the user (none) -> {content, isError}. A tool it doesn't
   * have, or a refusal its handler threw: rejected so. */
  async tool(
    inst: Instance,
    tool: string,
    args: Args = {},
    caller?: Caller,
  ): Promise<{ content: Args[]; isError: boolean }> {
    return (await this.platform.ask("tool", { instance: { ...inst }, tool, args, caller: who(inst, caller) })) as {
      content: Args[];
      isError: boolean;
    };
  }
  /** A tool's answer as its text (the error's, for an error result). */
  async text(inst: Instance, tool: string, args: Args = {}, caller?: Caller): Promise<string> {
    const got = await this.tool(inst, tool, args, caller);
    return got.content
      .filter((c) => c.type === "text")
      .map((c) => String(c.text))
      .join("\n");
  }
  /** Its panel's request -> its Response; a streamed one with `items`, as they come. `body` bytes, or JSON; `panel`: as
   * that panel asked (panelOpen's id). */
  async request(
    inst: Instance | null,
    method = "GET",
    path = "",
    o: { query?: Record<string, string>; body?: unknown; panel?: string } = {},
  ): Promise<Response> {
    const raw =
      o.body instanceof Uint8Array
        ? o.body
        : new TextEncoder().encode(o.body === undefined ? "" : JSON.stringify(o.body));
    const got = (await this.platform.ask("request", {
      ...(inst ? { instance: { ...inst } } : {}),
      method,
      path,
      query: { _here: "1", ...(o.query || {}) },
      body: raw,
      ...(o.panel ? { panel: o.panel } : {}),
    })) as Args;
    if (!("stream" in got && "id" in got)) {
      const headers = (got.headers as Record<string, string>) || {};
      if (got.file && typeof got.file === "object") {
        const named = got.file as { path: string; type: string; name: string; download: boolean };
        return new Response(Number(got.status), "", headers, null, {
          ...named,
          path: this.platform.servedFile(inst, named),
        });
      }
      return new Response(Number(got.status), (got.body as Uint8Array) || new Uint8Array(0), headers);
    }
    const stream = got.stream as LighthouseStream<unknown>;
    const it = stream[Symbol.asyncIterator]();
    const head = (await it.next()).value as { status?: number; headers?: Record<string, string> };
    const r = new Response(Number(head?.status ?? 200), "", head?.headers || {});
    const [events, framed] = [r.isEvents(), r.isFrames()];
    r.items = (async function* () {
      for (;;) {
        const { value, done } = await it.next();
        if (done) return;
        const i = value as Args;
        yield events ? [i.event, i.data] : framed ? [i.head, i.data ?? null] : value;
      }
    })();
    return r;
  }
  /** Its panel's request as the panel kit's lighthouse.request makes one -> [status, its JSON answer]. */
  async json(
    inst: Instance | null,
    method = "GET",
    path = "",
    body?: unknown,
    o: { query?: Record<string, string>; panel?: string } = {},
  ): Promise<[number, unknown]> {
    const r = await this.request(inst, method, path, { ...o, body });
    return [r.status, r.body.length ? r.json() : null];
  }
  async guard(inst: Instance, path: string, caller?: Caller): Promise<string | null> {
    return (await this.platform.ask("guard", { instance: { ...inst }, path, caller: who(inst, caller) })) as
      string | null;
  }
  async scheduled(schedule: string, due = Date.now() / 1000): Promise<number | null> {
    return (await this.platform.ask("scheduled", { schedule, due })) as number | null;
  }
  /** (1.4) Its command `name` run as the user picks it on `target` ({point, ...}; none: in the palette) -> what it
   * answers. Refused, as the platform refuses it, unless its manifest offers the command at that point. */
  async command(name: string, target: Args = { point: "palette" }): Promise<unknown> {
    const point = String(target.point || "");
    const m = this.platform.manifest;
    if (m && !offers(m, name, point))
      throw Object.assign(new Error(`${name}: not a command ${m.label} offers at ${point}`), { kind: "refused" });
    return this.platform.ask("command", { name, target: { ...target, point } });
  }
  async takesOver(inst: Instance): Promise<number> {
    return Number(await this.platform.ask("takes_over", { instance: { ...inst } }));
  }
  /** The desktop app's link: a stream both ways -- `send(text)` to the app, its items what the app sends. */
  async native(): Promise<FakeStream> {
    const got = (await this.platform.ask("native", {})) as { id: number; stream: LighthouseStream<unknown> };
    const peer = this.platform.link!.peer; // (the attachment's it was answered on)
    return { items: got.stream, send: (item) => peer.streamItem(got.id, item), close: () => got.stream.close() };
  }
  panelOpen(inst: Instance): Promise<string> {
    return this.platform.panelOpen(inst);
  }
  panelClose(inst: Instance, panel: string): Promise<void> {
    return this.platform.panelClose(inst, panel);
  }
  setSettings(values: Args): Promise<Args> {
    return this.platform.setSettings(values);
  }
  endSubscriptions(): void {
    this.platform.endSubscriptions();
  }
  /** The platform attaching the app again, as after a dropped stream to its process (the protocol's reattach): the
   * app's calls waiting fail ("gone"), the streams both ways end, its handlers and state stay -> its hello again.
   * `calls`: what the platform's hello says it serves now (default: every backend call). */
  reattach(calls?: readonly string[]): Promise<Record<string, unknown>> {
    return this.platform.reattach(calls);
  }
  setState(channel: string, state: Args): void {
    this.platform.setState(channel, state);
  }
}
