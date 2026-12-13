// A turn's latest command as its head keeps it (heads.ts's `last`): made at its call, running; given what it has
// printed so far while it runs (the agent layer's events.py PROGRESS: nothing ended by it); settled by its result.
import { COMMAND_OUTPUT } from "./parts.ts";
import { pySlice } from "./text.ts";
import type { Obj, Part } from "./types.ts";

/** The command of call `p`, just made: its line and its view, running, nothing printed. */
export const lastCall = (p: Part, text: string, call: unknown): Obj => ({
  id: p.id ?? null,
  text,
  call,
  running: true,
  error: false,
  output: "",
});

/** What call `p.id` has printed so far (a progress part), where it is the latest command: its output, still running. */
export function printedSoFar(last: Obj | null, p: Part): void {
  if (p.id && last?.id === p.id && typeof p.text === "string") last.output = pySlice(p.text, COMMAND_OUTPUT);
}

/** The result `p`, where it is the latest command's: it ran, failed or not, with its output and what its run said. */
export function settled(last: Obj | null, p: Part): void {
  if (last && last.id === p.id)
    Object.assign(last, {
      running: false,
      error: !!p.error,
      output: pySlice(String(p.shown ?? p.text ?? "") || "", COMMAND_OUTPUT),
      exit: p.exit ?? null,
      took: p.took ?? null,
    });
}
