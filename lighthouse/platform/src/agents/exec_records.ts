import path from "node:path";
import type { AgentToolsParts } from "../interfaces/agents.ts";
import type { EventType } from "../interfaces/apps.ts";
import type { Recorder } from "./answered.ts";
import { EXEC, EXEC_ENDED, EXEC_STARTED, PROGRAMS_STREAM, RECORD_TYPES } from "./exec_names.ts";

type NativeCall =
  { harness: "claude"; call_id: string } | { harness: "codex"; call_id: string; item_id?: string; thread_id?: string };

function nativeId(value: unknown): string | undefined {
  return typeof value === "string" && value.length > 0 && value.length <= 512 && !/\s/.test(value) ? value : undefined;
}

/** IDs observed in Claude Code 2.1.346 and Codex 0.174.0. These are hints inside the authenticated session's channel.
 * Codex Code Mode gives each nested call its own callId and shares the outer exec's itemId among them. */
function nativeCall(harness: unknown, metadata: Record<string, unknown> | undefined): NativeCall | undefined {
  if (harness === "claude") {
    const call_id = nativeId(metadata?.["claudecode/toolUseId"]);
    return call_id === undefined ? undefined : { harness, call_id };
  }
  if (harness === "codex") {
    const call_id = nativeId(metadata?.callId);
    if (call_id === undefined) return undefined;
    const item_id = nativeId(metadata?.itemId);
    const thread_id = nativeId(metadata?.threadId);
    return { harness, call_id, ...(item_id ? { item_id } : {}), ...(thread_id ? { thread_id } : {}) };
  }
  return undefined;
}

/** The recorder for a tool call routed on behalf of one agent. Save native provenance alongside the run UUID
 * without altering the tool answer or waiting for the agent's local copy to catch up. */
export function programRecorder(
  { record, flushRecords }: Pick<AgentToolsParts, "record" | "flushRecords">,
  group: string,
  channel: string,
  harness: unknown,
  metadata?: Record<string, unknown>,
): Recorder | undefined {
  if (!record || !flushRecords) return undefined;
  const native_call = nativeCall(harness, metadata);
  return {
    chat: harness === "codex",
    record: (kind, payload) =>
      record(
        group,
        channel,
        kind,
        native_call && (kind === EXEC_STARTED || kind === EXEC_ENDED) ? { ...payload, native_call } : payload,
      ),
    flush: flushRecords,
  };
}

/** The host's writer as a program's records use it (apps/' `write` and `flush`), and its notes' follower (apps/'
 * `notes`: note_follow.ts's NoteFollows), which an answered program's end is told through. */
interface Writes {
  write(
    group: string,
    properties: Record<string, unknown>,
    events: Record<string, unknown>[],
    types: EventType[],
  ): void;
  flush(): Promise<void>;
  notes?: {
    woken(
      name: string,
      gatherer: string,
      channel: string,
      events: Record<string, unknown>[],
    ): Promise<Record<string, unknown>[]>;
  };
}

/** AgentToolsParts' `record` and `flushRecords` (main.ts's): a record written in its group, in the agent's channel,
 * behind and in order with the host's own writes, `at` the platform's clock -- and, given the platform's `home`
 * (2026-12-09), its `programsAt`: the answered programs running on kept in <home>/run/programs.json, the platform
 * named by its home (the restart sweep's, answered.ts's). */
export function programRecords(apps: Writes, now: () => number, home?: string) {
  return {
    ...(home !== undefined
      ? { programsAt: { registry: path.join(home, "run", "programs.json"), platform: home } }
      : {}),
    record: (group: string, channel: string, kind: string, payload: Record<string, unknown>) =>
      apps.write(
        group,
        { channel },
        [{ type: kind, payload: { ...payload, at: now() } }],
        RECORD_TYPES.filter((t) => t.name === kind),
      ),
    flushRecords: () => apps.flush(),
    /** An answered program's end told its agent (module doc): a context_stream of the lighthouse app's in its channel --
     * the message that starts its next turn where its turn is over (NoteFollows' `woken`, as an executor's note is),
     * else a note its next model call carries. Never a user_message. */
    note: async (group: string, channel: string, text: string, said: Record<string, unknown>, wake = true) => {
      const events: Record<string, unknown>[] = [
        { type: "context_stream", payload: { stream: PROGRAMS_STREAM, author: EXEC, text, said, at: now() } },
      ];
      // (`wake` false: a note its next model call carries, never a turn of its own -- lighthouse.notify's: NOTIFY)
      const left = wake && apps.notes ? await apps.notes.woken("lighthouse", group, channel, events) : events;
      if (left.length) apps.write(group, { channel }, left, []);
    },
  };
}
