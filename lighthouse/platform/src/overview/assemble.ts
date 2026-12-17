// The home as the page gets it: every group and its agents as the agent layer lists them (AgentAPI's transitional
// `home_agents`), with what is the platform's own folded in (the Python server's
// application_layer/server/views/home.py, rule by rule) --
//
//     nodes       the list's tree (relationships/' `join`): its folders -- in groups, of groups --, its tasks, and each
//                 group with a place, a title or a hidden mark (and the top, "all", with a hidden mark), each a node
//                 with its parent; and the node each coordinator agent is over
//     items       where each actor and app window is: {item: its node} (none: its group's top)
//     left        (DESIGN.md step 44) {task number: the items taken out of it as tasks became an app's record of its own
//                 agents} -- what a screen tab of that task shows in its place (relationships/tasks.ts); none: not said
//     saved       the actors saved for later (relationships/' marks)
//     seen        when the reader last looked at each actor (relationships/' marks; null, never kept): what the page shows an actor
//                 FINISHED by, and an app's instance NOTIFIED
//     apps        each group's apps' open notifications, from the app host's records of its instances and of where
//                 each sits -- apps/' (`Notices`: kept between reads from what was written since)
//
// -- and each actor's avatar (agents/avatars.ts). All of it read with every home, never kept with the agents the agent
// layer keeps between reads: a choice the reader makes shows in the next read. The page's fields keep the order they
// have always had (FIELDS).
//
//     home(parts)                    the home as the list shows it, each actor given its avatar (agents/' `avatars`)
//     assembled(agentHome, parts)    the agent layer's home with the platform's own folded in
//     noticesOf(agentHome, parts)    the apps' open notifications brought up to date: as last read where they could
//                                    not be read now
//     withAppsAlone(groups, where)   (step 31, provisional) each app on its own's group of one listed too
//
// (The Python's `open_notices`, a group's open notifications from its records read whole, is apps/' -- `Notices` keeps
// them; its `snapshot`, for a page with no server, waits for `--out`.)
import { isAppAlone } from "../interfaces/apps.ts";
import type { HomeParts } from "../interfaces/overview.ts";

type Row = Record<string, unknown>;

/** The home's fields in the order the page has them: the agent layer's, with the platform's among them. */
export const FIELDS = [
  "home",
  "merged",
  "now",
  "running_seconds",
  "gatherers",
  "hook_servers",
  "saved",
  "nodes",
  "items",
  "seen",
  "harness_info",
  "harness_default",
] as const;

/** The home as the list shows it: the agent layer's, with the platform's own folded in (`assembled`), each actor given
 * its avatar, a new one kept (agents/' `avatars`); the apps' notifications brought up to date from what was written
 * since. */
export async function home(parts: HomeParts): Promise<Row> {
  const got = (await parts.agents.call("home_agents", {})) as Row;
  await noticesOf(got, parts);
  return parts.avatars.avatars(assembled(got, parts) as Row & { gatherers: { name: string; agents: Row[] }[] });
}

/** Everything, for a page that stands alone (`lighthouse --out`; views/home.py's `snapshot`): the home (`assembled`),
 * every agent over time and the last read's contents of each (AgentAPI's `snapshot`), and the avatars the actors were
 * given, each picture inside it (`avatars`) -- none given here: a snapshot writes nothing. */
export async function snapshot(parts: HomeParts): Promise<Row> {
  const got = (await parts.agents.call("snapshot", {})) as Row | null;
  if (!got || typeof got !== "object") throw new Error("the agent service gave no snapshot");
  const agentHome = (got.home ?? {}) as Row;
  await noticesOf(agentHome, parts);
  const [listed, pictures] = parts.avatars.avatarsKept(
    assembled(agentHome, parts) as Row & { gatherers: { name: string; agents: Row[] }[] },
  );
  return { ...got, home: listed, avatars: pictures };
}

/** The apps' open notifications brought up to date with the agent layer's home `agentHome`; as last read where they
 * could not be read now (said on stderr). */
export async function noticesOf(agentHome: Row, parts: HomeParts): Promise<void> {
  try {
    await parts.notices.read(agentHome);
  } catch (err) {
    parts.say(`platform: the apps' notifications not read now: ${(err as Error)?.message ?? err}`);
  }
}

/** The agent layer's home (`home_agents`) with what is the platform's folded in (module doc): the list's folders
 * (relationships/' `join`); each group's apps' open notifications (`apps`, beside its agents) where its log was read
 * (the notices' `logsRead`); each agent an app started given its role, as the page reads it (`inHome`); the reader's
 * own
 * records beside the groups. */
export function assembled(agentHome: Row, parts: HomeParts): Row {
  const withFolders = parts.places.join(inHome(agentHome, parts.ownAgents()));
  const read = new Set(parts.notices.logsRead(agentHome));
  const listed: Row = {
    ...withFolders,
    gatherers: ((withFolders.gatherers as Row[] | undefined) ?? []).map((g) => withNotices(g, parts, read)),
    saved: parts.marks.saved(),
    seen: parts.marks.seen(),
  };
  const inOrder: Row = {};
  for (const field of FIELDS)
    if (Object.hasOwn(listed, field)) {
      inOrder[field] = listed[field];
      delete listed[field];
    }
  return { ...inOrder, ...listed };
}

/** The group with its apps' open notifications (`apps`, after its agents), its log read (`read`); a group whose log was
 * not read (none yet, or it could not be read: its `error`) has none. */
function withNotices(group: Row, parts: HomeParts, read: ReadonlySet<string>): Row {
  if (!read.has(String(group.name))) return group;
  const apps = parts.notices.of(String(group.name));
  const out: Row = {};
  let put = false;
  for (const [key, value] of Object.entries(group)) {
    out[key] = value;
    if (key === "agents") {
      out.apps = apps;
      put = true;
    }
  }
  if (!put) out.apps = apps;
  return out;
}

/** (step 31, provisional: DESIGN.md) The groups `gatherers` with each app on its own's group of one (`self:app:<id>`:
 * interfaces/apps.ts's ALONE_APP) that holds an open instance (`where`: {instance id: its group}, the home's
 * `app_groups`), in name order, with the groups of one -- after any of the actors on their own, before the first group
 * of the home's, where the home lists those -- a group of one with no agents, as the agent layer lists an actor on its
 * own's: the agent layer knows none of them, no agent's record naming one -- with its app's open notifications
 * (`notices`, by group: the notices' `of`, which places each by its instance's own group), where given. */
export function withAppsAlone(
  gatherers: Row[],
  where: Record<string, string>,
  notices: ((group: string) => unknown) | null = null,
): Row[] {
  const listed = new Set(gatherers.map((g) => String(g.name)));
  const more = [...new Set(Object.values(where))].filter((g) => isAppAlone(g) && !listed.has(g)).sort();
  const at = gatherers.findIndex((g) => !g.alone);
  const made = more.map((name) => ({
    name,
    policy: null,
    agents: [],
    ...(notices ? { apps: notices(name) } : {}),
    last: null,
    created: null,
    alone: true,
  }));
  return at < 0 ? [...gatherers, ...made] : [...gatherers.slice(0, at), ...made, ...gatherers.slice(at)];
}

/** Every agent of the agent layer's home started here by an app: its record's `role` and its session's, as the page
 * reads them (app-actors.ts's `appRole`) -> it, changed in place (own_agents.py's `in_home`). */
export function inHome(home: Row, rows: Map<string, [string, string]>): Row {
  if (!rows.size) return home;
  for (const g of (home.gatherers as Row[] | undefined) ?? [])
    for (const a of (g.agents as Row[] | undefined) ?? []) {
      const got = rows.get(String(a.channel || ""));
      const s = a.session;
      if (got !== undefined && s && typeof s === "object" && !Array.isArray(s) && !(s as Row).role)
        (s as Row).role = a.role = role(got[0], got[1]);
    }
  return home;
}

/** An app's agent's role as the page reads it (app-actors.ts's `appRole`): {"app": name, "key": instance}, as JSON --
 * in the form the agents' roles are stored in (apps/own_agents.ts's `role`). */
export function role(app: string, key: string): string {
  return `{"app": ${JSON.stringify(app)}, "key": ${JSON.stringify(key)}}`;
}
