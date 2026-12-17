// An app's own agents, read (application_layer/server/own_agents.py's `every`, `of`, `of_instance`): lighthouse.db's
// `own_agents`, apps/' table (step 15.5 declares and writes it) -- {agent, app, instance}, one row an agent an app
// started for one of its instances. relationships/ reads it where a move takes an app's own agent with its instance,
// and `lighthouse actors` names an app's agent by its app; it writes none of it (DESIGN.md, step 15, section 2, rule 4).
import { has, type Store } from "../shared/store.ts";
import type { OwnAgents } from "./apps_seen.ts";

export class OwnAgentsRead implements OwnAgents {
  private store: Store;
  constructor(store: Store) {
    this.store = store;
  }

  every(): Map<string, [string, string]> {
    return this.store.reading((db) => {
      const out = new Map<string, [string, string]>();
      if (!db || !has(db, "own_agents")) return out;
      for (const r of db.prepare("SELECT agent, app, instance FROM own_agents").all() as {
        agent: string;
        app: string;
        instance: string;
      }[])
        out.set(r.agent, [r.app, r.instance]);
      return out;
    });
  }

  of(agent: string): [string, string] | null {
    return this.every().get(agent) ?? null;
  }

  ofInstance(instance: string): string[] {
    return [...this.every()]
      .filter(([, [, i]]) => i === instance)
      .map(([a]) => a)
      .sort();
  }
}
