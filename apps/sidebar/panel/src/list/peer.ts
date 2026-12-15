// (Step 43, I3) An agent another Lighthouse instance of this server runs: only that instance holds and drives it (agents.db's
// sessions.instance). The home says so on its record (AgentAPI 11.1's `instance`: its name, its folder, whether it is up);
// the list says it under the row ("on B"), and that it isn't running while its instance is stopped. A whole home's agents,
// and this instance's own, carry none: nothing changes for them.
import type { Actor } from "./types";

/** The instance running it and whether that is down, for the row (rows.ts's `peer`); none where it runs here. */
export interface Peer {
  name: string;
  /** the server's router says the instance is not running (past its grace): its agent is not running either */
  down: boolean;
}

export const peerOf = (a: Pick<Actor, "instance">): { peer?: Peer } =>
  a.instance ? { peer: { name: a.instance.name, down: a.instance.up === false } } : {};

/** (I5b) An app instance another Lighthouse instance of this server opened, and so runs: the home's instance says so
 * (`elsewhere`: its name, whether it is up); a whole home's, and this instance's own, say none. */
export const appPeerOf = (inst: unknown): { peer?: Peer } => {
  const on = (inst as { elsewhere?: { name?: unknown; up?: unknown } } | null | undefined)?.elsewhere;
  return on && typeof on.name === "string" && on.name ? { peer: { name: on.name, down: on.up === false } } : {};
};

/** What the row's muted line says of it, and its title. */
export const peerSaid = (p: Peer): { text: string; title: string } => ({
  text: `on ${p.name}${p.down ? " · not running" : ""}`,
  title:
    `It runs on ${p.name}, another Lighthouse of this server: only ${p.name} drives it` +
    (p.down ? `. ${p.name} isn't running, so neither is it` : ""),
});
