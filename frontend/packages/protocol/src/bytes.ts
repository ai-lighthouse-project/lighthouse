// The bytes in a message (a "bytes" parameter or item: a Yjs update), as the protocol carries them: the message's JSON,
// each byte array in it {"$bytes": [offset, length]} into the one blob sent after it, the message saying how long that
// is ("bytes"). As lighthouse_interface's protocol.py has it.

export const BYTES = "$bytes";

type Json = unknown;

const isBytes = (v: unknown): v is ArrayBufferView | ArrayBuffer =>
  v instanceof ArrayBuffer || ArrayBuffer.isView(v as ArrayBufferView);

/** A message as it goes: its JSON value, each byte array in it a reference into the blob after it -- [value, blob], the
 * value saying the blob's size ("bytes"); [value, null] when it holds none. */
export function pack(message: Json): [Json, Uint8Array | null] {
  const parts: Uint8Array[] = [];
  let size = 0;
  const walk = (v: unknown): unknown => {
    if (isBytes(v)) {
      const b = v instanceof ArrayBuffer ? new Uint8Array(v) : new Uint8Array(v.buffer, v.byteOffset, v.byteLength);
      parts.push(b);
      size += b.length;
      return { [BYTES]: [size - b.length, b.length] };
    }
    if (Array.isArray(v)) return v.map(walk);
    if (v && typeof v === "object")
      return Object.fromEntries(Object.entries(v as Record<string, unknown>).map(([k, x]) => [k, walk(x)]));
    return v;
  };
  const value = walk(message);
  if (!size) return [value, null];
  const blob = new Uint8Array(size);
  let at = 0;
  for (const p of parts) {
    blob.set(p, at);
    at += p.length;
  }
  return [{ ...(value as Record<string, unknown>), bytes: size }, blob];
}

/** A message's value with its bytes put back in place: each {"$bytes": [offset, length]} the bytes of `blob` it names. */
export function unpack<T = Json>(value: Json, blob: Uint8Array): T {
  const walk = (v: unknown): unknown => {
    if (Array.isArray(v)) return v.map(walk);
    if (v && typeof v === "object") {
      const o = v as Record<string, unknown>;
      const keys = Object.keys(o);
      const at = o[BYTES];
      if (keys.length === 1 && Array.isArray(at) && at.length === 2)
        return blob.slice(Number(at[0]), Number(at[0]) + Number(at[1]));
      return Object.fromEntries(keys.map((k) => [k, walk(o[k])]));
    }
    return v;
  };
  return walk(value) as T;
}

/** Whether a message's text names bytes: one whose bytes are all empty comes with no blob after it. */
export const namesBytes = (text: string): boolean => text.includes(`"${BYTES}"`);
