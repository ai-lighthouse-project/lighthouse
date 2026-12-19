// Which part answers each call of the apps' contract (DESIGN.md, step 15, section 2, rule 5: every call answered by
// exactly one part, or by the page) -- named in what a call no part has answered is told. A call whose `where` is
// "panel" is the page's (postMessage): never the platform's.

/** call -> the part that answers it, where it is not its prefix's (PREFIXES). */
const CALLS: Readonly<Record<string, string>> = {
  "agents.attached": "relationships",
  "agents.attach": "relationships",
  "agents.detach": "relationships",
  "agents.save": "relationships",
  "instances.list": "relationships",
  "instances.close": "relationships",
  "instances.machines": "relationships",
  "instances.move": "relationships",
  "instances.retitle": "relationships",
  "home.read": "overview",
  "home.watch": "overview",
  "home.launch_options": "overview",
  "home.seen": "relationships",
  "apps.list": "overview",
  "apps.open": "relationships",
  "apps.start": "apps", // (an app opened with an agent of its own: app_agents.py's, apps/')
  "apps.use": "apps", // (1.32: another app of the group used as the app)
  "apps.call": "apps",
  "apps.close": "relationships",
  "apps.rename": "relationships",
  "apps.sleep": "relationships",
  "apps.watch": "apps",
  "apps.handle": "apps",
  "apps.show": "apps", // (step 28: a connected app shown, started first if it must be)
  "apps.background": "apps", // (an app's background work stopped or started again: the Dock's menu)
  "apps.choose": "apps", // (an app's choices and settings: app_settings.json, apps/' -- as POST /api/apps/settings)
  // (1.14, step 37.2: the system capability `coordinate`, for the agent whose call the app answers: agents/for_apps.ts)
  "agents.told": "for_apps",
  "access.usable": "for_apps",
  "apps.open_as": "for_apps",
  "tools.call_as": "for_apps",
  "tree.ls": "for_apps",
  "actors.list_op": "for_apps",
  "actors.call_as": "for_apps",
  "actors.shown": "for_apps",
  "grants.mint": "for_apps",
  "grants.revoke": "for_apps",
  "grants.handover": "for_apps",
  "grants.handed": "for_apps",
  "watches.look": "for_apps",
  "watches.tell": "for_apps",
  "subagents.look": "for_apps",
  "subagents.close": "for_apps",
};

/** a call's prefix -> the part that answers its calls (CALLS: those that are another's) */
const PREFIXES: Readonly<Record<string, string>> = {
  agents: "agents",
  history: "agents",
  config: "agents",
  events: "apps",
  tools: "apps",
  notices: "apps",
  panels: "apps",
  data: "apps",
  settings: "apps",
  badges: "apps",
  status: "apps",
  contributions: "apps",
  commands: "apps",
  notify: "apps",
  layout: "apps",
  docs: "files",
  edits: "files", // (1.6: the edit guard asked before an app changes a file for an agent)
  machines: "machines", // (1.6: the machines the home reaches, machines/)
  update: "updates", // (Lighthouse's own update, Settings' Update: updates/)
  tree: "relationships", // (the list's tree: tree.*, relationships/tree/calls.ts)
  apps: "installer",
  requests: "apps",
};

/** The part that answers `call` (null: the page's, or no call of the contract). */
export function ownerOf(call: string): string | null {
  return CALLS[call] ?? PREFIXES[call.split(".")[0]] ?? null;
}
