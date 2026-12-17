// The server's answers, whole, for tests: each type's fields that are always there given a plain value -- empty, none,
// at rest -- and what a test gives over them, so a test says only what it is about, and its answers keep the server's
// shape (./types.gen.ts) as it changes.
import { FakeLighthouse, type FakeOptions } from "@lighthouse/kit/testing";
import { TYPED } from "@lighthouse/protocol";
import { lighthouse, provide, type PageLighthouse } from "../features";
import { PAGE_CALLS } from "./lighthouse";
import type * as api from "../model/types";

/** An app found, as the host lists it: one per group, joining the task it is added to, giving agents nothing. */
export const appListedOf = (name: string, more: Partial<api.AppListed> = {}): api.AppListed => ({
  name,
  label: name,
  version: "1.0",
  description: "",
  instances: "one",
  access: "task",
  on_task: "join",
  instructions: "",
  agent: { offered: false, name: "{app} · {folder}" },
  mark: false,
  panel: null,
  tools: [],
  handles: [],
  links: [],
  capabilities: {
    native_view: false,
    reads: [],
    files: false,
    commands: false,
    message_agents: false,
    transcript: false,
    edit_guard: false,
    docs: false,
    actors: false,
    notify: false,
    message_actors: false,
  },
  origin: `http://127.0.0.1:${4300 + name.length}`, // (a port of its own: the platform's app_ports.ts)
  folder: null,
  opens_with_agent: false,
  failed: null,
  ...more,
});

export const homeOf = (more: Partial<api.Home> = {}): api.Home => ({
  home: "/h",
  merged: false,
  now: 0,
  running_seconds: 30,
  gatherers: [],
  hook_servers: [],
  saved: {},
  nodes: [],
  items: {},
  seen: null,
  harness_info: {},
  harness_default: "h1",
  app_groups: {},
  cwd: "/",
  permission_modes: [],
  terminals: true,
  harnesses: [],
  home_dir: "/home/u",
  app_requests: [],
  ...more,
});

export const gathererOf = (name: string, more: Partial<api.Gatherer> = {}): api.Gatherer => ({
  name,
  policy: null,
  agents: [],
  last: null,
  created: null,
  ...more,
});

export const actorOf = (channel: string, more: Partial<api.Actor> = {}): api.Actor => ({
  channel,
  harness: null,
  name: null,
  status: "idle",
  cwd: null,
  created: null,
  last: null,
  last_event: null,
  last_read: null,
  last_user_message: null,
  recap: null,
  events: 0,
  reads: 0,
  tasks: 0,
  est_tokens: null,
  real_tokens: null,
  limit_tokens: null,
  sent_tokens: null,
  running: false,
  building: false,
  turn_over: true,
  chattable: true,
  background: [],
  avatar: null,
  avatar_hue: null,
  avatar_motion: null,
  avatar_hello: null,
  state: { code: "idle", cut_off: null, cut: null, stop: null, takes_back: false, queue_ends: false },
  stopped: null,
  failing: null,
  asking: null,
  taken_back: null,
  ...more,
});

export const askOf = (more: Partial<api.Ask> = {}): api.Ask => ({
  id: null,
  kind: "question",
  harness: null,
  async: false,
  at: null,
  call: null,
  ...more,
});

export const itemOf = (more: Partial<api.Item> = {}): api.Item => ({
  position: null,
  group: "Recent history",
  name: "user_message",
  tokens: 0,
  row_id: null,
  made_id: null,
  at: null,
  clipped: 0,
  text: "",
  ...more,
});

/** The page's `lighthouse` played by a fake (@lighthouse/kit/testing's FakeLighthouse) as the server plays the page's connection
 * -- the compositor's: first party, asking every system capability, bound to no instance, serving the page's calls
 * (PAGE_CALLS) -- and put in the page's registry (core/features/lighthouse.ts) for the features under test: the fake, to
 * answer, push into and read back. */
export function fakeLighthouse(options: FakeOptions = {}): FakeLighthouse {
  const fake = new FakeLighthouse({
    manifest: {
      name: "compositor",
      label: "The page",
      capabilities: Object.fromEntries(TYPED.systemCapabilities.map((c) => [c, true])),
    },
    firstParty: true,
    instance: null,
    calls: PAGE_CALLS,
    ...options,
  });
  provide(lighthouse, { ...(fake.lighthouse as unknown as PageLighthouse) });
  return fake;
}
