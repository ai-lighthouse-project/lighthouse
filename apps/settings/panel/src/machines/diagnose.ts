// DIAGNOSE (DESIGN.md, Step 25, 1, "Trouble"): a machine Lighthouse can't reach, handed to a new actor on its own -- in
// no folder, on the home's default harness, in Lighthouse's home folder, where its logs are -- whose first message is
// Settings' brief (its
// [[messages]] kind "diagnose": Settings' words, not the user's): what Lighthouse knows of the machine and its link, what
// the actor may fix here, what it asks the user first, and what only the user can do. The store starts it (store.ts's
// diagnose); this says what it is told and where it runs.
import { homeMachine, kindOf, nameOf, when } from "./model";
import { LOCAL, type Machine } from "./types";

/** Settings' kind of message the brief is (its app.toml's [[messages]]) */
export const DIAGNOSE = "diagnose";

/** The home as Diagnose reads it (home.read): whether it keeps every group in one database (an actor on its own can
 * start only there), the user's home folder, and its groups. */
export interface HomeRead {
  merged?: boolean;
  home_dir?: string;
  gatherers?: { name: string; title?: string; alone?: boolean; last?: number | null }[];
}

/** Where its actor starts: the group it runs under -- the latest active, as the list head's "+" picks one for an actor
 * on its own when none is shown -- and the folder it works in: Lighthouse's home folder (`lighthouse`, the home machine's `home`),
 * where its logs are -- its harness asks to trust a folder once, the user's home folder on every start (Claude Code's
 * rule) -- else the user's. null: none can start on its own here (a home of a database per group, or no group yet). */
export function startOf(home: HomeRead, lighthouse: string | null = null): { group: string; cwd: string } | null {
  if (!home.merged) return null;
  const real = (home.gatherers || []).filter((g) => !g.alone);
  const latest = [...real].sort((x, y) => (y.last || 0) - (x.last || 0))[0];
  return latest ? { group: latest.name, cwd: lighthouse || home.home_dir || "~" } : null;
}

/** The message's data, as its kind's `line` names it ("Diagnose {machine}"). */
export const fieldsOf = (m: Machine): Record<string, string> => ({ machine: m.name, kind: m.kind || "" });

/** Its link's log here: the home's logs/machines/<name>.log (the home's folder, the home machine's `home`). */
export function logOf(m: Machine, all: Machine[]): string | null {
  const home = all.find((x) => x.name === LOCAL)?.home;
  return home ? `${home}/logs/machines/${m.name}.log` : null;
}

/** The brief: what Lighthouse knows of machine `m` and its link, and how to work -- plain text, the reach's words as it
 * wrote them (capped by the machines service, what looks like a secret cut out). */
export function brief(m: Machine, all: Machine[], now = new Date()): string {
  const reach = m.reach.join(" ");
  const log = logOf(m, all);
  const known = [
    `- What it is: ${kindOf(m, all) || "a machine Lighthouse reaches by a command"}${m.hostname ? ` (${m.hostname})` : ""}.`,
    reach ? `- How Lighthouse reaches it: \`${reach}\` -- a command that runs Python 3 there.` : "",
    `- Its Lighthouse folder there: ${m.home || "~/.lighthouse-node"}.`,
    `- Unreachable${m.since ? ` since ${when(m.since, now)}` : ""}${m.tries ? ` (${m.tries} tries so far)` : ""}.` +
      (m.why ? ` Its last try ended: ${m.why}` : ""),
    m.said ? `- What the reach wrote during its last try:\n\n${indent(m.said)}\n` : "",
    m.hint ? `- Lighthouse's guess at the cause: ${m.hint}` : "",
    log ? `- Its link's whole log: ${log}` : "",
  ].filter(Boolean);
  // (where Lighthouse runs, and the actor with it: "this Mac", or what the home calls its machine -- never assumed a
  // Mac; and the tool its reach runs, whatever it is: ssh, gcloud, docker or another)
  const here = homeMachine(all);
  const side = `${here}'s side: network and DNS, ${m.reach[0] ? `\`${m.reach[0]}\` and ` : ""}the logins and keys it uses.`;
  return [
    `Lighthouse can't reach the machine "${nameOf(m)}". Find out what's wrong with the machine or with ${here}'s link ` +
      "to it, and fix it.",
    "",
    "What Lighthouse knows:",
    ...known,
    "",
    "How to work:",
    reach
      ? `- Run its reach yourself with a harmless command to see what fails, e.g. \`${reach} --version\`, and check ` +
        side
      : `- Check ${side}`,
    `- Fix what you can on ${here}, and tell me what you changed.`,
    `- When you think it's fixed, run \`lighthouse machines retry ${m.name}\`: it tries the link at once and says ` +
      "whether it came up. `lighthouse machines` shows every machine's state.",
    "- If the cause is a bug in Lighthouse's own code, tell me what and where. Don't edit Lighthouse's code.",
    "",
    "Ask me first before you:",
    "- remove the machine, add it again, or change how it's reached;",
    "- stop or delete anything on the machine itself: its containers, a Lighthouse home there, its files;",
    "- touch my credentials (logins, keys, tokens) in any way beyond telling me what to run.",
    "",
    "If a step needs me -- a login in a browser, a password, a second factor -- tell me the exact command to run " +
      "here, as `! <command>`.",
  ].join("\n");
}

const indent = (text: string): string =>
  text
    .split("\n")
    .map((l) => `    ${l}`)
    .join("\n");
