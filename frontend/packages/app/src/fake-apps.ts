// The fake platform's other apps, as an app uses them (1.32: apps.use, apps.call) -- each a FakePlatform method's body,
// kept here so that the fake's file stays one reader's size, as fake-agents.ts's are. What a test reads and sets, by
// `appsOf(fake)`:
//
//   used       the instances of other apps apps.use gave the app, by id ("<app>-<n>", the fake's own)
//   calls      apps.call's: [app, instance id, tool, args, caller]
//   tools      the other apps' tools, as the test gives them: tools[app][tool] = fn(args, caller) -> text, a tool
//              result, or any JSON; a tool not given answers an error result, as the platform answers one refused
import { failure } from "@lighthouse/protocol";
import type { Instance } from "./answers.ts";
import type { FakePlatform } from "./fake-platform.ts";

type Args = Record<string, unknown>;
type Used = Instance & { by: string };

export interface FakeApps {
  readonly used: Map<string, Used>;
  readonly calls: [string, string, string, Args, Args][];
  readonly tools: Record<string, Record<string, (args: Args, caller: Args) => unknown>>;
}

const APPS = new WeakMap<FakePlatform, FakeApps>();

/** The other apps of fake platform `p`, as its app has used them and the test gives them (module doc). */
export function appsOf(p: FakePlatform): FakeApps {
  let got = APPS.get(p);
  if (!got) APPS.set(p, (got = { used: new Map(), calls: [], tools: {} }));
  return got;
}

/** apps.use: an instance of another app for this one to use -- the one it kept (`kept`), while the fake has it for that
 * app in its group, else a new one -> {instance, link}. */
export function used(p: FakePlatform, inst: Instance, args: Args): unknown {
  const apps = appsOf(p);
  const app = String(args.app);
  let kept = apps.used.get(String(args.kept ?? ""));
  if (!kept || kept.app !== app || kept.gatherer !== inst.gatherer) {
    const n = [...apps.used.values()].filter((u) => u.app === app).length + 1;
    const made = {
      id: `${app}-${n}`,
      app,
      gatherer: inst.gatherer,
      folder: inst.folder,
      title: "",
      data: {},
      name: "",
    };
    kept = { ...made, by: inst.id } as Used;
    apps.used.set(kept.id, kept);
  }
  const instance: Args = { ...kept };
  delete instance.by;
  return { instance, link: `ag://${app}?instance=${kept.id}` };
}

/** apps.call: a tool of another app, called as this one, on an instance apps.use gave it in its group ("not_found"
 * else), answered by the test's `tools` (module doc). */
export async function calledApp(p: FakePlatform, inst: Instance, args: Args): Promise<unknown> {
  const apps = appsOf(p);
  const app = String(args.app);
  const id = String(args.target);
  const tool = String(args.tool);
  const kept = apps.used.get(id);
  if (!kept || kept.app !== app || kept.gatherer !== inst.gatherer)
    throw failure("not_found", `${id}: no ${app} of this group open`);
  const caller = { channel: null, agent: null, gatherer: inst.gatherer, app: p.name, app_instance: inst.id };
  const given = { ...((args.args as Args) || {}) };
  apps.calls.push([app, id, tool, given, caller]);
  const fn = apps.tools[app]?.[tool];
  if (!fn) return { content: [{ type: "text", text: `${tool}: not a tool of ${app}` }], isError: true };
  const got = await fn(given, caller);
  if (got && typeof got === "object" && "content" in got) return got;
  return { content: [{ type: "text", text: typeof got === "string" ? got : JSON.stringify(got) }], isError: false };
}
