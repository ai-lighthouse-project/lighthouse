// The calls a panel makes over its own connection to Lighthouse (its WebSocket, /_lighthouse/ws: lighthouse_interface's
// protocol), held or changed by the test: what would start an actor or message one -- which the test home's actors have
// no terminal for -- answered by the test instead, a refusal among them; and an answer the platform gives changed on
// its way back. Re-exported by test.ts.
import type { Page } from "./pw";

/** A call the panel made over its own connection and the test held: its name and its arguments. */
export type HeldCall = { call: string; args: Record<string, unknown> };

/** A refusal a held call answers with, as the platform refuses one: its kind ("refused", "busy", ...) and why. Thrown
 * (or returned) by a function of `holdCalls`'s `held`. */
export class Refusal extends Error {
  constructor(
    public kind: string,
    message: string,
  ) {
    super(message);
  }
}

/** The calls named in `held` the panel makes over its own connection (lighthouse.agents.send, agents.answer,
 * agents.start, ...) answered by the test -- each with what its function returns (undefined: null), or, its function
 * throwing (a Refusal, or any error: kind "refused") or returning a Refusal, refused so -- the rest passed on to the
 * platform; and the platform's answers to the calls named in `replies` changed by them on their way back. A call
 * carrying bytes is passed on, never held. Set before the panel opens (its connection's every opening is held so).
 * -> the calls held, as they come. */
export async function holdCalls(
  page: Page,
  held: Record<string, (args: Record<string, unknown>) => unknown>,
  replies: Record<string, (value: unknown) => unknown> = {},
): Promise<HeldCall[]> {
  const calls: HeldCall[] = [];
  const parse = <T>(raw: string | Buffer): T | null => {
    if (typeof raw !== "string") return null;
    try {
      return JSON.parse(raw) as T;
    } catch {
      return null;
    }
  };
  await page.routeWebSocket(/\/_lighthouse\/ws\?/, (ws) => {
    const server = ws.connectToServer();
    const asked = new Map<number, string>(); // a call whose answer is changed: its id -> its name
    ws.onMessage((raw) => {
      const m = parse<{
        id?: number;
        call?: string;
        args?: Record<string, unknown>;
        bytes?: number;
      }>(raw);
      if (m && m.call && m.id !== undefined && !m.bytes && held[m.call]) {
        const args = m.args || {};
        calls.push({ call: m.call, args });
        let value: unknown;
        try {
          value = held[m.call](args);
        } catch (e) {
          value =
            e instanceof Refusal
              ? e
              : new Refusal("refused", String((e as Error).message || e));
        }
        ws.send(
          JSON.stringify(
            value instanceof Refusal
              ? { reply: m.id, error: value.kind, message: value.message }
              : { reply: m.id, value: value === undefined ? null : value },
          ),
        );
        return;
      }
      if (m && m.call && m.id !== undefined && replies[m.call])
        asked.set(m.id, m.call);
      server.send(raw);
    });
    server.onMessage((raw) => {
      if (asked.size) {
        const m = parse<{
          reply?: number;
          value?: unknown;
          error?: string;
          bytes?: number;
        }>(raw);
        if (
          m &&
          m.reply !== undefined &&
          asked.has(m.reply) &&
          !m.error &&
          !m.bytes
        ) {
          const name = asked.get(m.reply)!;
          asked.delete(m.reply);
          ws.send(JSON.stringify({ ...m, value: replies[name](m.value) }));
          return;
        }
      }
      ws.send(raw);
    });
  });
  return calls;
}
