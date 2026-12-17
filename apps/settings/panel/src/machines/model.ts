// SETTINGS' MACHINES, as plain rules (MachinesPage.tsx draws them; store.ts reads what they work on): the machines --
// This Mac first, each in words: its kind, whether it is connected and since when, its Python, the folder copied in --
// and the form that adds one, by its kind.
import { agentsOn, inSentence, THIS_MAC } from "@lighthouse/ui/home/executors";
import { actorTitle } from "@lighthouse/ui/home/tasks";
import type { Actor } from "@lighthouse/ui/home/types";
import { FOLDERS, LOCAL, type Details, type Job, type Listed, type Machine, type Server } from "./types";

/** The machines shown: machines.list's (This Mac first, as it says them), each with what machines.details knows of
 * it, then those added by kind and listed no more (an add cut off: Remove takes away what it made). */
export function machinesOf(listed: Listed[], details: Details[], running: Record<string, string[]> = {}): Machine[] {
  const known = new Map(details.map((d) => [d.name, d]));
  const shown = (m: Listed, d: Details | undefined, isListed: boolean): Machine => ({
    ...m,
    local: m.name === LOCAL,
    listed: isListed,
    made: !!d?.made,
    kind: d?.kind ?? null,
    python: d?.python ?? null,
    hostname: d?.hostname ?? null,
    container: d?.container ?? null,
    copied: d?.copied ?? null,
    agents: running[m.name] ?? [],
    said: d?.said ?? null,
    hint: d?.hint ?? null,
    next: d?.next ?? null,
    tries: d?.tries ?? null,
  });
  const out = listed.map((m) => shown(m, known.get(m.name), true));
  const names = new Set(listed.map((m) => m.name));
  for (const d of details)
    if (!names.has(d.name))
      out.push(
        shown({ name: d.name, reach: [], home: "", state: "not added", since: null, why: null, there: null }, d, false),
      );
  return out;
}

/** A machine's name as shown: the home's own as the home calls it (its `label`: else This Mac), another its name. */
export const nameOf = (m: Pick<Machine, "name" | "label">): string => m.label || (m.name === LOCAL ? THIS_MAC : m.name);
/** The home's own machine's name inside a sentence ("this Mac", or what the home calls it): `all` the machines shown. */
export const homeMachine = (all: readonly Pick<Machine, "name" | "label">[]): string =>
  inSentence(nameOf(all.find((x) => x.name === LOCAL) ?? { name: LOCAL }));

/** What kind of machine it is, in a few words: "" where Lighthouse knows only the command that reaches it (one added as
 * "Any command", or with lighthouse machines add) -- (step 34, the user's) how it was added is said nowhere. */
export function kindOf(m: Machine, all: Machine[] = []): string {
  if (m.local) return "where Lighthouse runs";
  if (m.dialed) return "a client that connected here";
  if (m.kind === "container") {
    const host = m.container?.host || LOCAL;
    const on = all.find((x) => x.name === host);
    return `a container on ${host === LOCAL ? homeMachine(all) : on ? nameOf(on) : host}`;
  }
  if (m.kind === "ssh") return "a server over SSH";
  if (m.kind === "gcloud") return "a gcloud VM";
  return "";
}

/** Whether it can run commands now. */
export const reachable = (m: Pick<Machine, "local" | "state">): boolean => m.local || m.state === "reachable";

/** When, in words: "10:42" today, "Dec 3" before. */
export function when(t: number | null, now = new Date()): string {
  if (!t) return "";
  const d = new Date(t * 1000);
  return d.toDateString() === now.toDateString()
    ? d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString([], { month: "short", day: "numeric" });
}

/** A machine's state, in words. */
export function stateOf(m: Machine, now = new Date()): string {
  if (m.local) return "connected";
  if (!m.listed) return "not added";
  if (m.state === "reachable") return m.since ? `connected since ${when(m.since, now)}` : "connected";
  if (m.state === "connecting") return "connecting…";
  return m.since ? `unreachable since ${when(m.since, now)}` : "unreachable";
}

/** (Step 25's "Trouble") Whether its link's trouble is shown: a machine listed that is down (not This Mac, not one
 * connecting for the first time). */
export const troubled = (m: Machine): boolean => !m.local && m.listed && m.state === "unreachable";

/** When its link is tried next, in words: "Trying again now…" while a try is on, else in how long ('' where the
 * platform says nothing of its tries: an older one). */
export function nextSaid(m: Pick<Machine, "next" | "tries">, now = Date.now()): string {
  if (m.tries === null) return "";
  if (!m.next) return "Trying again now…";
  const s = Math.max(0, Math.round(m.next - now / 1000));
  return s < 2 ? "Trying again now…" : s < 90 ? `Next try in ${s} s` : `Next try in ${Math.round(s / 60)} min`;
}

/** One fact of a machine in its row's Details: its heading, what it says, and a command in it (`code`, shown as code,
 * after `text`). */
export interface Detail {
  head: string;
  text: string;
  code?: string;
}
/** (step 34, the user's) What else is known of it, each fact under its own heading, in its row's Details (closed to
 * begin with): its host's name, its Python, the image of its container, the folder copied in, Lighthouse's folder there,
 * the command Lighthouse reaches it with, and for a client that connected here how it disconnects. */
export function detailsOf(m: Machine): Detail[] {
  const out: Detail[] = [];
  if (m.hostname) out.push({ head: "Host", text: m.hostname });
  if (m.python) out.push({ head: "Python", text: m.python });
  if (m.container?.image) out.push({ head: "Image", text: m.container.image });
  if (m.copied) out.push({ head: "Folder copied in", text: `${m.copied.from} → ${m.copied.to}` });
  if (!m.local && m.there) out.push({ head: "Lighthouse's folder there", text: m.there });
  if (!m.local && !m.dialed && m.reach.length) out.push({ head: "Reached with", text: "", code: m.reach.join(" ") });
  if (m.dialed) out.push({ head: "To disconnect it", text: "on that machine, run ", code: "lighthouse client stop" });
  return out;
}

/** (step 25.3) The agents running there -- whose own executor is there -- in words: three named, then how many more. */
export function agentsSaid(m: Machine): string {
  const n = m.agents.length;
  if (!n) return "No agent runs here";
  const named = m.agents.slice(0, 3).join(", ") + (n > 3 ? ` and ${n - 3} more` : "");
  return `${n === 1 ? "1 agent runs" : `${n} agents run`} here: ${named}`;
}

/** (step 27) The Lighthouse home started on a machine, in words: whether it answers, its home and port there. */
export function homeSaid(s: Server, now = new Date()): string {
  const where = `${s.home || "~/.lighthouse"}, port ${s.port || 4200}`;
  if (s.state === "running") return `A Lighthouse server of its own runs here (${where})`;
  if (s.state === "stopped") return `A Lighthouse server of its own here is stopped (${where})`;
  const started = s.started ? `, started ${when(s.started, now)}` : "";
  return `A Lighthouse server of its own here (${where})${started}: not asked now`;
}

/** The agents whose own executor runs on each machine, by its name, each as named (@lighthouse/ui's `agentsOn`): of the
 * home (its open instances, its groups) and the apps found (which have the [executor] role). */
export function runningOn(
  home: {
    instances?: Record<string, { app: string; gatherer: string; machine?: string; agent?: string }> | null;
    gatherers?: { name: string; agents: Actor[] }[];
  },
  apps: { name: string; executor?: boolean }[],
): Record<string, string[]> {
  const executors = new Set(apps.filter((a) => a.executor).map((a) => a.name));
  const out: Record<string, string[]> = {};
  const instances = Object.values(home.instances || {});
  for (const name of new Set(instances.map((i) => i.machine || LOCAL)))
    out[name] = agentsOn(home, name, (app) => executors.has(app)).map(({ group, channel }) => {
      const a = (home.gatherers || []).find((g) => g.name === group)?.agents.find((x) => x.channel === channel);
      return a ? actorTitle(a) : channel;
    });
  return out;
}

/** What removing it does, in words (asked before it is done). */
export function removing(m: Machine, all: Machine[]): string {
  const goes: string[] = [];
  // (step 34) one Lighthouse did not add by kind: only no longer reached -- nothing of it there taken away
  if (!m.made) goes.push("Lighthouse stops reaching it; nothing on it is removed");
  if (m.dialed) goes.push("it can connect again from that machine (to leave for good, lighthouse client stop there)");
  if (m.agents.length) goes.push(`its agents run their commands on ${homeMachine(all)} again`);
  if (m.container) goes.push("its container is deleted");
  else if (m.copied) goes.push(`${m.copied.to} stays there`);
  const on = all.filter((x) => x.container?.host === m.name);
  if (on.length) goes.push(`the containers on it stay (${on.map((x) => x.name).join(", ")})`);
  const said = goes.join("; ");
  return `Remove ${m.name}?${said ? ` ${said.charAt(0).toUpperCase()}${said.slice(1)}.` : ""}`;
}

/** Whether a job on machine `name` is running (its row's Remove waits). */
export const busy = (jobs: Job[], name: string): boolean =>
  jobs.some((j) => j.machine === name && j.state === "running");

// THE FORM: a new machine, by its kind

export type Kind = "ssh" | "gcloud" | "container" | "command";
export interface Field {
  key: string;
  label: string;
  optional?: boolean;
  placeholder?: string;
}
export const KINDS: { kind: Kind; label: string; about: string }[] = [
  { kind: "ssh", label: "A server", about: "over SSH, with your own keys" },
  { kind: "gcloud", label: "A gcloud VM", about: "with gcloud compute ssh, as you're logged in" },
  { kind: "container", label: "A container", about: "started for it, where Lighthouse runs or on a machine here" },
  { kind: "command", label: "Any command", about: "one that runs Python there, like ssh box python3" },
];
export const FIELDS: Record<Kind, Field[]> = {
  ssh: [
    { key: "host", label: "Server", placeholder: "example.com, or a name from ~/.ssh/config" },
    { key: "user", label: "User", optional: true },
    { key: "key", label: "Key file", optional: true, placeholder: "~/.ssh/id_ed25519" },
    { key: "port", label: "Port", optional: true, placeholder: "22" },
  ],
  gcloud: [
    { key: "zone", label: "Zone", placeholder: "us-central1-f" },
    { key: "instance", label: "VM", placeholder: "its instance name" },
    { key: "project", label: "Project" },
  ],
  container: [{ key: "image", label: "Image", optional: true, placeholder: "python:3.11-slim" }],
  command: [{ key: "command", label: "Command", placeholder: "ssh box python3" }],
};
/** What of a folder is copied in, in words (the service's copying.py). */
export const COPIED = "In a git repository: tracked files and new ones not ignored. Otherwise all of it.";

/** The machines a container can run on: This Mac, and each connected machine that is not a container itself. */
export const hostsOf = (all: Machine[]): Machine[] => all.filter((m) => reachable(m) && m.kind !== "container");

/** The form's values as machines.create takes them: (name, kind, {fields, folder?, to?, home?}) -- a container's
 * machine its `on` (This Mac by default). */
export function createArgs(
  kind: Kind,
  v: Record<string, string>,
): [string, Kind, { fields: Record<string, string>; folder?: string; to?: string; home?: string; folders?: string[] }] {
  const fields: Record<string, string> = {};
  for (const f of FIELDS[kind]) if ((v[f.key] || "").trim()) fields[f.key] = v[f.key].trim();
  if (kind === "container") fields.on = (v.on || "").trim() || LOCAL;
  const options: { fields: Record<string, string>; folder?: string; to?: string; home?: string; folders?: string[] } = {
    fields,
  };
  for (const k of ["folder", "to", "home"] as const) if ((v[k] || "").trim()) options[k] = v[k].trim();
  const folders = foldersOf(v.folders ?? "");
  if (folders.length && folders.join("\n") !== FOLDERS.join("\n")) options.folders = folders; // (the defaults: unsaid)
  return [(v.name || "").trim(), kind, options];
}

/** (step 34) Lighthouse folders as typed -- one a line, or comma-separated -- each trimmed, none empty. */
export const foldersOf = (text: string): string[] =>
  text
    .split(/[\n,]/)
    .map((f) => f.trim())
    .filter(Boolean);

/** The fields a form still needs, by their labels (none: it can be sent). */
export function missing(kind: Kind, v: Record<string, string>): string[] {
  const need = [{ key: "name", label: "Name" }, ...FIELDS[kind].filter((f) => !f.optional)];
  return need.filter((f) => !(v[f.key] || "").trim()).map((f) => f.label);
}

/** Another folder there, as machines.answer takes it: a full path (none yet: null). */
export const otherFolder = (folder: string): string | null => {
  const f = folder.trim();
  return f.startsWith("/") ? f : null;
};
