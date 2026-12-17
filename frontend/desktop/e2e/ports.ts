// The ports the app's end-to-end tests listen on. AG_E2E_PORT given, each spec
// has a block of its own from there -- its platforms', its test site's, and its homes' apps' panels' (app_ports.json:
// lighthouse/platform/src/connections/http/app_ports.ts) -- so a run keeps to the range it was given, and a spec's ports
// are free of the one before it's (a platform it left stopping); none given, free ones the system gives.
import { writeFileSync } from "node:fs";
import http from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";

const BASE = Number(process.env.AG_E2E_PORT) || 0;
/** A spec's ports: its platforms' (up to PLATFORMS), its site's, then its apps' panels'. */
const BLOCK = 16;
const PLATFORMS = 4;
/** The apps a home of these tests can have: Lighthouse's own, and the ones e2e/apps.ts installs. */
const APPS = ["browser", "chat", "groups", "launcher", "monitor", "notes", "notifications", "settings", "sidebar"];
/** Each spec's block, by its name. */
const SPECS = ["app", "browser", "drag", "links", "spelling", "tasks", "windows", "unload"];

/** A port nothing listens on now, as the system gives one. */
export const freePort = () =>
  new Promise<number>((resolve) => {
    const s = http.createServer().listen(0, "127.0.0.1", () => {
      const { port } = s.address() as AddressInfo;
      s.close(() => resolve(port));
    });
  });

/** Spec `spec`'s ports. */
export function portsOf(spec: string) {
  const block = SPECS.indexOf(spec);
  if (block < 0) throw new Error(`${spec}: no block of ports (e2e/ports.ts's SPECS)`);
  const at = (i: number) => BASE + block * BLOCK + i;
  return {
    /** Its `i`th platform's (0: its first). */
    platform: async (i = 0): Promise<number> => {
      if (i >= PLATFORMS) throw new Error(`${spec}: ${PLATFORMS} platforms at most`);
      return BASE ? at(i) : freePort();
    },
    /** Its test site's: 0, one the system gives as it listens. */
    site: BASE ? at(PLATFORMS) : 0,
    /** Its apps' panels' ports kept in Lighthouse home `home` (before its platform first runs there). */
    keepApps: (home: string): void => {
      if (!BASE) return;
      const ports = Object.fromEntries(APPS.map((a, i) => [a, at(PLATFORMS + 1 + i)]));
      writeFileSync(path.join(home, "app_ports.json"), JSON.stringify(ports));
    },
  };
}
