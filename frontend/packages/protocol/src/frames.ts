// Frames: what a backend's Response.stream answers (lighthouse_interface's frames.py, which the platform's relay uses) --
// each its head's length and its data's length (0xFFFFFFFF: none), both 4 bytes big-endian; its head's JSON; its data.

/** One frame: its head (JSON) and its data (bytes, or none). */
export interface Frame {
  head: Record<string, unknown>;
  data: Uint8Array | null;
}

/** A data length that says there is no data. */
export const NO_DATA = 0xffffffff;
const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** A frame's bytes. */
export function frameBytes(head: Record<string, unknown>, data: Uint8Array | null = null): Uint8Array {
  const h = encoder.encode(JSON.stringify(head));
  const out = new Uint8Array(8 + h.length + (data ? data.length : 0));
  const view = new DataView(out.buffer);
  view.setUint32(0, h.length);
  view.setUint32(4, data ? data.length : NO_DATA);
  out.set(h, 8);
  if (data) out.set(data, 8 + h.length);
  return out;
}

/** Frames read from bytes as they come, in pieces cut anywhere: `push` gives the frames each piece completes; `end`
 * fails if the bytes stopped inside one. */
export class FrameReader {
  #buf: Uint8Array = new Uint8Array(0);

  push(chunk: Uint8Array): Frame[] {
    const more = new Uint8Array(this.#buf.length + chunk.length);
    more.set(this.#buf);
    more.set(chunk, this.#buf.length);
    const buf = more;
    const out: Frame[] = [];
    let at = 0;
    while (buf.length - at >= 8) {
      const v = new DataView(buf.buffer, buf.byteOffset + at, 8);
      const hn = v.getUint32(0),
        dn = v.getUint32(4);
      const size = 8 + hn + (dn === NO_DATA ? 0 : dn);
      if (buf.length - at < size) break;
      const head = JSON.parse(decoder.decode(buf.subarray(at + 8, at + 8 + hn))) as Record<string, unknown>;
      const data = dn === NO_DATA ? null : buf.slice(at + 8 + hn, at + size);
      out.push({ head, data });
      at += size;
    }
    this.#buf = buf.slice(at);
    return out;
  }

  /** Whether the bytes so far end where a frame does. */
  get whole(): boolean {
    return this.#buf.length === 0;
  }
}
