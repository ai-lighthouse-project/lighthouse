// The calls of `config`, the system tier's (the definition's SYSTEM; DESIGN.md, "The end": Settings, a first party
// app): ag's settings, its config.toml, as the Settings app shows and changes them -- each answered by AgentAPI: the
// agent layer reads and writes the file (lighthouse/agents/execution/runtime/config.py). The Python server's
// application_layer/server/apps/config.py, rule by rule.
//
//     config.read           AgentAPI's `config`
//     config.model          AgentAPI's `set_model` (`api_base`, `key_env`: none left as they are, "" removed) -> the
//                           settings, and `said`: what ag says it now runs on
//     config.defaults       AgentAPI's `set_defaults` -- `group` the group `ag` names by default (its `gatherer`);
//                           `harness` the one a new agent starts on where it names none (step 25: [start] harness)
//     config.save           AgentAPI's `save_config`
//
// `config.look` is the page's own (`where` "panel": the page's look, kept in its browser): the compositor answers it
// for the panel that asks, never the platform. Its refusals (invalid: a model, policy or file ag would not take;
// refused: no config.toml yet, or it changed since it was read) are the call's (errors.ts's `refusals`).
import type { Answer } from "../interfaces/dispatch.ts";
import type { AgentCalls } from "../interfaces/services.ts";
import { refusals } from "./errors.ts";
import { listOf } from "../shared/arguments.ts";
import { asText } from "../shared/text.ts";

type Row = Record<string, unknown>;

/** An optional parameter as AgentAPI takes it: null, not given (left as it is); else its text. */
function text(a: Row, name: string): string | null {
  return a[name] === null || a[name] === undefined ? null : asText(a[name]);
}

export function answers(agents: AgentCalls): Record<string, Answer> {
  const config = async () => (await agents.call("config", {})) as Row;
  const table: Record<string, Answer> = {
    "config.read": () => config(),
    /** The Gatherer's model set, as `ag model` sets it -> the settings, and what it runs on (`said`). */
    "config.model": async (_c, a) => {
      const got = (await agents.call("set_model", {
        model: asText(a.model),
        api_base: text(a, "api_base"),
        key_env: text(a, "key_env"),
      })) as Row;
      return { ...(await config()), said: got.said ?? "" };
    },
    "config.defaults": async (_c, a) => {
      const pollers = a.pollers === null || a.pollers === undefined ? null : listOf(a.pollers).map(asText);
      return agents.call("set_defaults", {
        version: asText(a.version),
        policy: text(a, "policy"),
        pollers,
        gatherer: text(a, "group"),
        harness: text(a, "harness"),
      });
    },
    "config.save": async (_c, a) => agents.call("save_config", { text: asText(a.text), version: asText(a.version) }),
  };
  return Object.fromEntries(Object.entries(table).map(([k, fn]) => [k, refusals(fn)]));
}
