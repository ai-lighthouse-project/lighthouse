// (1.16) What the context policy is to make of an app's message, as its manifest declares its kind: what the group's
// other agents are shown of it (`shared`) and what its own agent keeps once its turn is over (`kept`), with the line each
// shows -- stamped by the platform onto the record of its delivery (agents/said.ts's appSaid, Chat's sends, agents.start)
// and into a note that wakes its agent (apps/apps.ts's `insert`), never the caller's to say.
import type { CheckedManifest } from "@lighthouse/protocol";

/** (1.16) The most a stamped line holds, as Chat's notice line (apps/chat's notice.ts LINE_MOST). */
export const LINE_MOST = 300;
const FIELD = /\{([a-z_][a-z0-9_]*)\}/g;

/** A field's value as text: a string as it is, a number or a flag as written, none as nothing, anything else as JSON. */
function plain(v: unknown): string {
  if (v === null || v === undefined) return "";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return String(v);
  try {
    return JSON.stringify(v) ?? "";
  } catch {
    return "";
  }
}

/** A kind's `line` as Chat draws it (apps/chat's notice.ts `filled`): each {field} filled from `fields` as plain text,
 * on one line, at most LINE_MOST characters -- "": the words' first line. */
export function filledLine(template: string, fields: unknown, words: unknown): string {
  const f = fields && typeof fields === "object" && !Array.isArray(fields) ? (fields as Record<string, unknown>) : {};
  const source = template || (typeof words === "string" ? words.trim().split("\n")[0] || "" : "");
  const text = (template ? source.replace(FIELD, (_, k: string) => plain(Object.hasOwn(f, k) ? f[k] : "")) : source)
    .replace(/\s+/g, " ")
    .trim();
  return text.length > LINE_MOST ? text.slice(0, LINE_MOST - 1) + "…" : text;
}

/** (1.16) What the context policy is to make of an app's message of `kind`, as its manifest says: {shared, kept, line}
 * -- each class its kind declares, and the line they show, "<label> · <its line filled>" -- or {} for a kind that
 * declares neither (shown as before 1.16), or one it declares none of. */
export function messageClass(
  m: Pick<CheckedManifest, "label" | "messages">,
  kind: unknown,
  fields: unknown,
  words: unknown,
): Record<string, string> {
  const declared = (m.messages ?? []).find((x) => x.kind === kind);
  if (!declared || (!declared.shared && !declared.kept)) return {};
  const line = filledLine(declared.line ?? "", fields, words);
  const label = m.label ?? "";
  const out: Record<string, string> = { line: line && label ? `${label} · ${line}` : line || label };
  if (declared.shared) out.shared = declared.shared;
  if (declared.kept) out.kept = declared.kept;
  return out;
}

/** (1.16) A note of `m`'s with its kind's `shared` and `kept` stamped into its `said`, with their line (`messageClass`), as its manifest says -- whichever way it reaches its agent (a note that wakes it is then the message
 * that starts its next turn, kept as the app's with them); any other event, or a kind that declares neither, as it is. */
export function withClass(
  m: Pick<CheckedManifest, "label" | "messages">,
  e: Record<string, unknown>,
): Record<string, unknown> {
  if (e.type !== "context_stream") return e;
  const payload = (e.payload as Record<string, unknown> | null) ?? {};
  const said = payload.said as Record<string, unknown> | null | undefined;
  if (!said || typeof said !== "object" || Array.isArray(said) || said.by_user === true) return e;
  const stamped = messageClass(m, said.kind, said.fields, payload.text);
  return Object.keys(stamped).length ? { ...e, payload: { ...payload, said: { ...said, ...stamped } } } : e;
}
