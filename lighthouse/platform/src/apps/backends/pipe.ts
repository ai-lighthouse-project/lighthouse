// The apps' protocol on a pipe, the platform's end of it (lighthouse_interface's protocol.py, "The wire"; the interface's
// README): each message one line of JSON and a newline; one holding bytes says `"bytes": n` (its last key), and exactly
// n raw bytes follow its newline, each bytes value in it standing in its place as {"$bytes": [offset, length]}
// (@lighthouse/protocol's pack and unpack). What an app's process reads from its stdin and writes to its stdout -- as
// @lighthouse/app's wire.ts reads it at the app's end.
import { namesBytes, unpack, type Message } from "@lighthouse/protocol";
import { pack } from "@lighthouse/protocol";

const encoder = new TextEncoder();
const decoder = new TextDecoder();
const NEWLINE = 0x0a;
/** The longest line read: past it, the other side is not speaking this protocol (protocol.py's MAX_LINE). */
export const MAX_LINE = 256 * 1024 * 1024;

/** A message as it goes: its line, and after it the bytes it holds. TypeError: not something JSON carries. */
export function encode(message: Message): Uint8Array {
  const [value, blob] = pack(message);
  if (blob && blob.length) (value as Record<string, unknown>).bytes = blob.length;
  const line = encoder.encode(JSON.stringify(value) + "\n");
  if (!blob || !blob.length) return line;
  const out = new Uint8Array(line.length + blob.length);
  out.set(line);
  out.set(blob, line.length);
  return out;
}

/** Messages read back from bytes as they come, cut anywhere: `push` gives the messages each piece completes, their
 * bytes in place. An Error: not this protocol (a line not a JSON object, one too long). */
export class LineReader {
  #chunks: Uint8Array[] = [];
  #size = 0;
  #held: Message | null = null; // a message whose bytes are still to come
  #want = 0;

  push(chunk: Uint8Array): Message[] {
    this.#chunks.push(chunk);
    this.#size += chunk.length;
    const out: Message[] = [];
    for (;;) {
      if (this.#held) {
        if (this.#size < this.#want) return out;
        const blob = this.#take(this.#want);
        out.push(unpack<Message>(this.#held, blob));
        this.#held = null;
        continue;
      }
      const at = this.#newline();
      if (at < 0) {
        if (this.#size > MAX_LINE) throw new Error("a line longer than the protocol allows");
        return out;
      }
      const raw = this.#take(at + 1);
      const text = decoder.decode(raw.subarray(0, at));
      let m: unknown;
      try {
        m = JSON.parse(text);
      } catch {
        throw new Error(`not JSON: ${text.slice(0, 200)}`);
      }
      if (!m || typeof m !== "object" || Array.isArray(m)) throw new Error(`not a message: ${text.slice(0, 200)}`);
      const msg = m as Message;
      const n = msg.bytes;
      if (n === undefined) {
        out.push(namesBytes(text) ? unpack<Message>(msg, new Uint8Array(0)) : msg);
        continue;
      }
      if (typeof n !== "number" || !Number.isInteger(n) || n < 0) throw new Error(`bytes: ${String(n)}`);
      delete msg.bytes;
      this.#held = msg;
      this.#want = n;
    }
  }

  #newline(): number {
    let base = 0;
    for (const c of this.#chunks) {
      const i = c.indexOf(NEWLINE);
      if (i >= 0) return base + i;
      base += c.length;
    }
    return -1;
  }

  #take(n: number): Uint8Array {
    const out = new Uint8Array(n);
    let at = 0;
    while (at < n) {
      const c = this.#chunks[0];
      const k = Math.min(c.length, n - at);
      out.set(c.subarray(0, k), at);
      at += k;
      if (k === c.length) this.#chunks.shift();
      else this.#chunks[0] = c.subarray(k);
    }
    this.#size -= n;
    return out;
  }
}
