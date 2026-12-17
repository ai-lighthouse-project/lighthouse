// The page's own `lighthouse` (DESIGN.md, "The end", step 3): the generated client over the page's connection -- one
// WebSocket to the page's own origin, /_lighthouse/ws (application_layer/server/api/page_socket.py), speaking the protocol
// a panel's does, made by @lighthouse/protocol's Connection as the panel kit's is (reconnecting as it does: 1 s, then
// twice as long each try, at most 10 s) -- its calls the definition's, bound from the same tables as the kit's, typed
// as a first party panel's (@lighthouse/kit's lighthouse-system.d.ts). The server takes them as the compositor's: Lighthouse's
// own, trusted as a first party app -- the system tier's calls, and the public calls that need no instance
// (application_layer/server/apps/compositor.py) -- bound to no instance unless a call names one.
//
// A feature is handed it through the page's registry (core/features/lighthouse.ts), and is written against it as a first
// party panel is against its `lighthouse`: `lighthouse.system.agents.terminal(channel, cols, rows, { open: true })`. Moving
// the feature into a frame is then a change of transport, not a rewrite. Opened on its first call; a call made while it
// opens waits for it, one made while it is closed (the platform restarting) fails at once ("gone"), as a panel's.
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import {
  bindCall,
  bindParts,
  CALLS,
  camel,
  Connection,
  definitionName,
  PROTOCOL,
  SYSTEM,
  type CallDef,
  type SocketLike,
} from "@lighthouse/protocol";

/** The public calls the page makes: those whose answer is no instance's (the server's compositor.PUBLIC). */
export const PAGE_PUBLIC = ["agents.harnesses"] as const;

/** The page's `lighthouse`: the system tier's calls, and the public ones that need no instance, as a first party panel
 * has them -- so a feature written against it runs against a panel's, its type a part of LighthouseFirstParty. */
export type PageLighthouse = Pick<LighthouseFirstParty, "protocol" | "has" | "system"> & {
  readonly agents: Pick<LighthouseFirstParty["agents"], "harnesses">;
};

/** The calls the page's connection serves (its hello says so too): what a fake of it serves (core/lighthouse/testing.ts). */
export const PAGE_CALLS: readonly string[] = [...new Set([...Object.keys(SYSTEM), ...PAGE_PUBLIC])].sort();

/** The page's connection: a WebSocket to its own origin's /_lighthouse/ws; `gone`, told each time it goes. */
export function pageConnection(hooks: { gone?: () => void } = {}): Connection {
  return new Connection({
    gone: hooks.gone,
    // (the browser's WebSocket, as a connection uses one)
    socket: () =>
      new WebSocket(
        `${location.protocol === "https:" ? "wss:" : "ws:"}//${location.host}/_lighthouse/ws`,
      ) as unknown as SocketLike,
    library: "lighthouse-page",
    what: "the page's connection",
    refused: "the page's connection to the platform was refused",
    failed: (e) => console.warn(`the page's connection: ${e.message}: tried again`),
  });
}

/** The page's `lighthouse` over `link` (the page's connection, by default): its calls, bound as the kit binds a panel's. */
export function pageLighthouse(link: Connection = pageConnection()): PageLighthouse {
  let started = false;
  const start = () => {
    if (!started) {
      started = true;
      void link.start();
    }
  };
  const bound = (on: string) => (name: string, def: CallDef) =>
    bindCall(
      `${on}.${name.split(".")[0]}.${camel(name.split(".")[1])}`,
      def,
      (args) => {
        start();
        return link.ask(name, args);
      },
      (args) => {
        start();
        return link.stream(name, args);
      },
    );
  const own = Object.fromEntries(Object.entries(CALLS).filter(([n]) => (PAGE_PUBLIC as readonly string[]).includes(n)));
  const o = bindParts({}, own, bound("lighthouse"));
  const system = bindParts({}, SYSTEM, bound("lighthouse.system"));
  for (const part of Object.values(system)) Object.freeze(part);
  for (const part of Object.values(o)) Object.freeze(part);
  return Object.freeze({
    ...o,
    system: Object.freeze(system),
    protocol: PROTOCOL as PageLighthouse["protocol"],
    /** Whether the page's connection serves `name` ("system.agents.terminal", "agents.harnesses"), as its hello
     * says; false before it has opened. */
    has(name: string): boolean {
      const n = definitionName(name).replace(/^system\./, "");
      return !!link.calls && link.calls.includes(n);
    },
  }) as unknown as PageLighthouse;
}
