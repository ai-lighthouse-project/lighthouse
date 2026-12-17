// Lighthouse's system tier, as a backend of one of Lighthouse's own apps makes it (lighthouse_app's system.py): what only an app
// that comes with Lighthouse -- first party, shipped in its repository's apps/ -- may call, versioned with Lighthouse itself
// and free to change in any commit. Any other app is refused each call, whatever its manifest asks; `lighthouse.has(name)`
// says whether this platform serves one to the app. Typed apart (calls.gen.ts's System*), so no other app's types show
// them.
//
//   import { system } from "@lighthouse/app/system";
//   const pane = system.at(here);           // here: lighthouse.at(instance); the calls of that instance
//   pane.agents.view(channel);              // a call as the public ones are made
//   system.of(lighthouse).agents.now(channel, { group });   // bound to no instance: the backend's own
import { TYPED } from "@lighthouse/protocol";
import type { SystemCalls } from "./calls.gen.ts";
import { backendCalls, bound } from "./object.ts";
import { sessionOf } from "./sessions.ts";
import type { Lighthouse, Here } from "./types.ts";

const SYSTEM = backendCalls(TYPED.system);

export type * from "./calls.gen.ts";

export const system = {
  /** The system tier's calls, bound to `here`'s instance. */
  at(here: Here): SystemCalls {
    return frozen(
      bound(sessionOf(here.lighthouse), SYSTEM, "system", {
        instance: { id: here.instance.id, gatherer: here.instance.gatherer },
      }),
    );
  },
  /** The system tier's calls bound to no instance -- the backend's own, as an app whose panels are bound to none makes
   * them (Chat's: every agent's pane), each naming its agent's group (`group`). */
  of(lighthouse: Lighthouse): SystemCalls {
    return frozen(bound(sessionOf(lighthouse), SYSTEM, "system", {}));
  },
};

function frozen(parts: Record<string, Record<string, unknown>>): SystemCalls {
  for (const p of Object.values(parts)) Object.freeze(p);
  return Object.freeze(parts) as unknown as SystemCalls;
}
