// What the Chat view shows of each turn, as the switches on top of the conversation have it (Tools.tsx): the agent's
// messages -- and among those, each type it gave them (msgKind: a persistent message, a progress update, none given) --
// its thinking, its commands -- and among those, each kind of command (cmdKind: by the view its harness gives the call)
// -- the messages to and from other agents (the coordinator's and other actors', a subagent's report, those
// it sent), and the notices of apps and watches. Each turned on or off by the reader, kept in this browser, the same for
// every actor. At first only the messages and the thoughts: the rest off, the turn's latest call still shown under the
// rest while nothing readable followed it.
import { create } from "zustand";
import * as prefs from "../core/prefs";
import { envelopeOf } from "./Bubble";
import type { Command, Sender } from "./types";

export type Shown = "messages" | "thoughts" | "commands" | "agents" | "notices";

/** The switches, in the order the bar shows them: their words, and what each shows. */
export const SHOWN: readonly (readonly [Shown, string, string])[] = [
  ["messages", "Messages", "what the agent said"],
  ["thoughts", "Thoughts", "what the agent thought on the way"],
  ["commands", "Commands", "every command the agent ran, among its messages"],
  ["agents", "Other agents", "messages to and from other agents: the coordinator's, other agents', subagents' reports"],
  ["notices", "Notices", "what apps and watches told the agent: a background command ended, an agent it watches"],
];

export type CmdKind = "shell" | "read" | "edit" | "search" | "web" | "agent" | "skill" | "other";

/** The kinds of command, in the order the Commands list shows them, with their words. */
export const CMD_KINDS: readonly (readonly [CmdKind, string])[] = [
  ["shell", "Shell"],
  ["read", "Reads"],
  ["edit", "Edits"],
  ["search", "Searches"],
  ["web", "Web"],
  ["agent", "Subagents"],
  ["skill", "Skills"],
  ["other", "Other tools"],
];
const BY_KIND = new Set<string>(CMD_KINDS.map(([k]) => k));

export type MsgKind = "persistent_message" | "progress_update" | "untyped";

/** The types of the agent's messages (its `message_type`: galaxia/agents/model/message_types.py), in the order the
 * Messages list shows them, with their words: a message it gave none, untyped. */
export const MSG_KINDS: readonly (readonly [MsgKind, string])[] = [
  ["persistent_message", "Persistent messages"],
  ["progress_update", "Progress updates"],
  ["untyped", "Untyped messages"],
];
const BY_MSG_KIND = new Set<string>(MSG_KINDS.map(([k]) => k));

/** What type of message the agent's is: the one it gave it, else untyped. */
export function msgKind(r: { message_type?: string | null }): MsgKind {
  const t = r.message_type;
  return t && t !== "untyped" && BY_MSG_KIND.has(t) ? (t as MsgKind) : "untyped";
}

/** A call's view's shape (the harness's rules': harnesses/base.py's Shape), by the kind of command it is. */
const BY_SHAPE: Record<string, CmdKind> = {
  shell: "shell",
  script: "shell",
  read: "read",
  edit: "edit",
  write: "edit",
  patch: "edit",
  search: "search",
  web: "web",
  agent: "agent",
  skill: "skill",
};

/** What kind of command a call is: by its view's shape; a skill the user loaded by its /name, a skill's. */
export function cmdKind(c: Pick<Command, "call" | "loaded">): CmdKind {
  if (c.loaded) return "skill";
  const shape = (c.call as { view?: { shape?: unknown } } | null)?.view?.shape;
  return (typeof shape === "string" && BY_SHAPE[shape]) || "other";
}

/** Which switch shows a message the agent was given, by who it is from -- as its bubble is drawn (Bubble.tsx's envelopeOf
 * and bubbleClass): a watch's news, an app's notice or a prompt the agent scheduled for itself; any other sender's, a
 * message between actors; null, the user's own. */
export function senderShown(s: Sender | null | undefined): Shown | null {
  const env = envelopeOf(s);
  if (!env || (env.from === "app" && env.by_user === true)) return null; // ((1.11) an app carrying the user's words: theirs)
  return env.from === "update" || env.from === "app" || env.from === "schedule" ? "notices" : "agents";
}

// (kept under a key of its own since Other agents and Notices start off: those kept on before under the old key, back
// to off; the messages, thoughts and commands as the reader had them)
const KEY = "ag-platform-chat-shown-2",
  OLD_KEY = "ag-platform-chat-shown",
  KINDS_KEY = "ag-platform-chat-cmd-kinds-hidden",
  MSG_KINDS_KEY = "ag-platform-chat-msg-kinds-hidden";
const TRANSCRIPT_COMMANDS = "ag-platform-chat-transcript-commands";
const AT_FIRST: Record<Shown, boolean> = {
  messages: true,
  thoughts: true,
  commands: false,
  agents: false,
  notices: false,
};
const CARRIED: readonly Shown[] = ["messages", "thoughts", "commands"];

/** The switches as this browser keeps them; those it keeps none of, as at first. */
export function savedSwitches(): Record<Shown, boolean> {
  const now = prefs.json(KEY),
    got = now ?? prefs.json(OLD_KEY);
  const out = { ...AT_FIRST };
  if (got && typeof got === "object")
    for (const k of now ? (Object.keys(AT_FIRST) as Shown[]) : CARRIED) {
      const v = (got as Record<string, unknown>)[k];
      if (typeof v === "boolean") out[k] = v;
    }
  return out;
}

export interface ShownState {
  on: Readonly<Record<Shown, boolean>>;
  transcript(on: boolean): void;
  /** the kinds of command left out while the commands show: never every kind; none while the commands are off */
  hiddenCmds: ReadonlySet<CmdKind>;
  /** the types of message left out while the messages show, as the kinds of command are */
  hiddenMsgs: ReadonlySet<MsgKind>;
  /** one switched on or off, and kept so -- Commands and Messages with their kinds: on, every kind; off, none */
  set: (k: Shown, on: boolean) => void;
  /** a kind of command shown or left out, and kept so -- the commands with it: one ticked while they are off, they on
   * with it alone; the last one unticked, they off */
  setCmd: (k: CmdKind, on: boolean) => void;
  /** a type of message shown or left out, and kept so -- the messages with it, as `setCmd` */
  setMsg: (k: MsgKind, on: boolean) => void;
}

/** The switches with kinds under them: Commands', Messages'. */
type Parent = "commands" | "messages";
const KINDS_OF: Record<Parent, readonly (readonly [string, string])[]> = { commands: CMD_KINDS, messages: MSG_KINDS };
type Kinds = Pick<ShownState, "on" | "hiddenCmds" | "hiddenMsgs">;

/** Each switch with kinds in step with them, as a box and the boxes under it are: on while some kind shows, off while
 * none does -- off, no kind kept left out (ticked again, every kind shown). */
function inStep(on: Record<Shown, boolean>, cmds: Set<CmdKind>, msgs: Set<MsgKind>): Kinds {
  const commands = on.commands && cmds.size < CMD_KINDS.length,
    messages = on.messages && msgs.size < MSG_KINDS.length;
  return {
    on: { ...on, commands, messages },
    hiddenCmds: commands ? cmds : new Set(),
    hiddenMsgs: messages ? msgs : new Set(),
  };
}

/** The kinds this browser keeps left out under `key`, those of `known` alone. */
function savedKinds<K extends string>(key: string, known: Set<string>): Set<K> {
  return new Set(((prefs.list(key) as string[] | null) || []).filter((k) => known.has(k)) as K[]);
}

export const useShown = create<ShownState>()((set, get) => {
  let transcript = false;
  const keepSwitches = (on: Readonly<Record<Shown, boolean>>) =>
    prefs.keep(KEY, { ...on, commands: transcript ? savedSwitches().commands : on.commands });
  const keep = (now: Kinds) => {
    keepSwitches(now.on);
    if (transcript) prefs.keep(TRANSCRIPT_COMMANDS, { on: now.on.commands, hidden: [...now.hiddenCmds] });
    else prefs.keep(KINDS_KEY, [...now.hiddenCmds]);
    prefs.keep(MSG_KINDS_KEY, [...now.hiddenMsgs]);
    set(now);
  };
  /** a kind of `parent` shown or left out -- while it is off, every kind left out: one ticked, it alone shown */
  const setKind = (parent: Parent, k: string, on: boolean) => {
    const st = get();
    const was = parent === "commands" ? st.hiddenCmds : st.hiddenMsgs;
    const hidden = new Set<string>(st.on[parent] ? was : KINDS_OF[parent].map(([x]) => x));
    if (on) hidden.delete(k);
    else hidden.add(k);
    const now = { ...st.on, [parent]: true };
    keep(
      parent === "commands"
        ? inStep(now, hidden as Set<CmdKind>, new Set(st.hiddenMsgs))
        : inStep(now, new Set(st.hiddenCmds), hidden as Set<MsgKind>),
    );
  };
  return {
    // (as this browser kept them -- in step, though kept apart before)
    ...inStep(savedSwitches(), savedKinds(KINDS_KEY, BY_KIND), savedKinds(MSG_KINDS_KEY, BY_MSG_KIND)),
    transcript(on) {
      if (on === transcript) return;
      transcript = on;
      const st = get();
      const saved = prefs.json(TRANSCRIPT_COMMANDS) as { on?: boolean; hidden?: CmdKind[] } | null;
      const commands = on ? saved?.on !== false : savedSwitches().commands;
      const hidden = on
        ? new Set(Array.isArray(saved?.hidden) ? saved.hidden.filter((key) => BY_KIND.has(key)) : [])
        : savedKinds<CmdKind>(KINDS_KEY, BY_KIND);
      set(inStep({ ...st.on, commands }, hidden, new Set(st.hiddenMsgs)));
    },
    set: (k, on) => {
      const st = get();
      const now = { ...st.on, [k]: on };
      if (k !== "commands" && k !== "messages") {
        keepSwitches(now);
        return set({ on: now });
      }
      keep(
        inStep(
          now,
          k === "commands" ? new Set() : new Set(st.hiddenCmds),
          k === "messages" ? new Set() : new Set(st.hiddenMsgs),
        ),
      );
    },
    setCmd: (k, on) => setKind("commands", k, on),
    setMsg: (k, on) => setKind("messages", k, on),
  };
});
