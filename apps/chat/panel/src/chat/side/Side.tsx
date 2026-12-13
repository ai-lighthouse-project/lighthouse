// What the Chat view reads of a turn's files and commands (files.py's `files`), wherever it shows them -- under a turn's
// message (TurnFiles.tsx), among its messages (Turn.tsx), beside the conversation (FileView.tsx): which files show, how
// the commands went, and what runs in the background.
import type { Command, TurnFile } from "../types";

/** A task the harness runs in the background (data.py's `background`). */
export interface Task {
  id: string;
  kind: string;
  label?: string | null;
  started?: number | null;
  active?: number | null;
  event?: string | null;
  event_at?: number | null;
  output?: string | null;
  /** whether the agent waits on it to go on with its work; false: left running once its work was done (a server) */
  waited_on?: boolean | null;
}

/** A task the agent left running once its work was done (a server, a preview, a watcher): not work it waits on. */
export const leftRunning = (t: Task) => t.waited_on === false;

/** A passive item whose completion produces a notification in Chat. */
export const notification = (t: Task) => t.kind.startsWith("notification-");

export const notificationKinds: Record<string, string> = {
  "notification-timer": "Timer",
  "notification-actor-watch": "Agent watch",
  "notification-browser-watch": "Browser watch",
  "notification-browser-wait": "Browser wait",
};

export function nextUpdate(t: Task): string | null {
  if (t.kind !== "notification-timer" || !t.event_at) return null;
  const time = new Date(t.event_at * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  return "Next update at " + time;
}

/** A file only git changed. */
export const gitOnly = (f: TurnFile) => !f.kinds.length && !!(f.git || []).length;

/** The files the tree shows, and why the others are not: the kinds switched off, git's, in temporary folders. */
export function shownFiles(all: TurnFile[], hiddenKinds: ReadonlySet<string>, showTmp: boolean, showGit: boolean) {
  const untmp = all.filter((f) => showTmp || !f.temporary);
  const kept = untmp.filter((f) => showGit || !gitOnly(f));
  const files = kept.filter((f) => !f.kinds.length || f.kinds.some((k) => !hiddenKinds.has(k)));
  return {
    files,
    kindHidden: kept.length - files.length,
    gitHidden: untmp.length - kept.length,
    tmpFiles: all.filter((f) => f.temporary).length,
    gitFiles: untmp.filter((f) => (f.git || []).length).length,
  };
}

/** How the turn's commands went: passed, failed, running (only while the actor runs). */
export function cmdCounts(commands: Command[], running: boolean) {
  const err = commands.filter((c) => c.error).length,
    run = commands.filter((c) => !c.error && c.running && running).length;
  return { ok: commands.length - err - run, err, run };
}
