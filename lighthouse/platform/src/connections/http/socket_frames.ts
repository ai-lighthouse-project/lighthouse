// The sockets' transport (DESIGN.md, step 15, section 2: connections/http/ speaks WebSockets; each socket handed to the
// gate as a connection): a message one text frame of JSON; one holding bytes says `"bytes": n`, each bytes value in it
// `{"$bytes": [offset, length]}`, and the next frame, binary, is those n bytes (application_layer/server/api/
// panel_socket.py's `send`, `receive`; @lighthouse/protocol's pack and unpack). A frame
// that is no message of the protocol's is read as {} (nothing it answers).
import { unpack } from "@lighthouse/protocol";
import type { WebSocket } from "ws";
import type { Connection, Transport } from "../../interfaces/dispatch.ts";
import { pack } from "@lighthouse/protocol";

type Message = Record<string, unknown>;
const NONE = new Uint8Array(0);

/** A WebSocket as a connection's transport. */
export class SocketTransport implements Transport {
  private ws: WebSocket;

  constructor(ws: WebSocket) {
    this.ws = ws;
  }

  send(message: Message): Promise<void> {
    const [packedValue, blob] = pack(message);
    const value = packedValue as Record<string, unknown>;
    const bytes = blob && blob.length ? blob : null;
    if (bytes) value.bytes = bytes.length;
    return new Promise((resolve, reject) => {
      if (this.ws.readyState !== this.ws.OPEN) return reject(new Error("closed"));
      const done = (err?: Error) => (err ? reject(err) : resolve());
      // (a message and its bytes together: `ws` sends a socket's frames in the order they are given)
      if (!bytes) return this.ws.send(JSON.stringify(value), done);
      this.ws.send(JSON.stringify(value), (err) => (err ? reject(err) : undefined));
      this.ws.send(bytes, done);
    });
  }

  close(code: number): void {
    try {
      this.ws.close(code);
    } catch {
      // (closed already)
    }
  }
}

/** The WebSocket's messages handed to `connection`, each read whole (its bytes frame after it); its end told. */
export function follow(ws: WebSocket, connection: Connection): void {
  let waiting: Message | null = null;
  ws.on("message", (data, isBinary) => {
    const raw = Array.isArray(data) ? Buffer.concat(data) : Buffer.from(data as ArrayBuffer);
    if (waiting) {
      const m = waiting;
      waiting = null;
      connection.receive(isBinary ? unpack(m as never, new Uint8Array(raw)) : {});
      return;
    }
    if (isBinary) {
      connection.receive({}); // bytes with no message: not the protocol's
      return;
    }
    const text = raw.toString("utf8");
    let m: unknown;
    try {
      m = JSON.parse(text);
    } catch {
      connection.receive({});
      return;
    }
    if (!m || typeof m !== "object" || Array.isArray(m)) {
      connection.receive({});
      return;
    }
    const message = m as Message;
    const n = message.bytes;
    delete message.bytes;
    if (typeof n === "number" && Number.isInteger(n) && n > 0) waiting = message;
    else connection.receive(text.includes('"$bytes"') ? (unpack(message as never, NONE) as Message) : message);
  });
  ws.on("close", () => connection.closed());
  ws.on("error", () => {});
}
