// A stream answered to an app's backend (the gate's Streamed: an answer of any part) as the apps' protocol sends it --
// @lighthouse/protocol's Peer knows its own Streamed alone, and would send any other as a value. And (`servedCall`) a call
// an app's backend made, served by the gate's way in as the app's: what a hosted backend's and a connected one's share.
import { Streamed as PeerStreamed } from "@lighthouse/protocol";
import { AppError, Streamed } from "../../interfaces/dispatch.ts";
import { kindOfError } from "../words.ts";

/** How a backend's call is served (apps.ts's AppsOptions' `serve`): its seat named for the connection it came on. */
export type ServeAs = (
  app: string,
  call: string,
  args: Record<string, unknown>,
  seat: string,
  signal: AbortSignal,
) => Promise<unknown>;

/** A call app `name`'s backend made, served (calls.py's `serve` by way of ProcessApp's `_serve`): its seat, as the
 * shared files know an editor, the backend's connection's (`serial`) -- each instance a seat of it. Its refusal a
 * failure of its kind; a stream's answer the protocol's stream (@lighthouse/protocol's Streamed, which its Peer sends item
 * by item), an item's refusal its failure of its kind. */
export async function servedCall(
  serve: ServeAs,
  name: string,
  call: string,
  args: Record<string, unknown>,
  cancelled: Promise<void>,
  serial: number,
): Promise<unknown> {
  const control = new AbortController();
  void cancelled.then(() => control.abort("cancelled"));
  const failure = (err: unknown) =>
    err instanceof AppError ? Object.assign(new Error(err.message), { kind: kindOfError(err) }) : err;
  try {
    return peerAnswer(await serve(name, call, args, `app:${name}:${serial}`, control.signal), failure);
  } catch (err) {
    throw failure(err);
  }
}

/** A call's answer as the protocol's Peer sends it to the backend that made it: the gate's stream the protocol's (its
 * items as each comes, an item's failure `failed`'s), any other answer as it is. */
export function peerAnswer(got: unknown, failed: (err: unknown) => unknown): unknown {
  if (!(got instanceof Streamed)) return got;
  const items = got.items;
  return new PeerStreamed(
    (async function* () {
      try {
        yield* items;
      } catch (err) {
        throw failed(err);
      }
    })(),
    got.cancel ?? null,
  );
}
