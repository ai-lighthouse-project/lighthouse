// WHERE AN AGENT RUNS ITS COMMANDS (DESIGN.md, step 25.3): its card's executor pressed opens the picker -- in the start
// box's popup (list/start-popup.ts), hung where the card was -- of the machines, This Mac first (Settings -> Machines'),
// each with what is wrong with reaching it, then a folder there (on This Mac its own folder; on another machine its
// folder's name under that machine's home), then Move: agents.executor, which places the executor there where it is
// not yet, opens it at that folder for the agent and closes the one before. The agent goes on, its next command run
// there. What the platform refuses (the machine unreachable, the folder no full path) is said in the picker.
import { ago } from "@lighthouse/ui/format";
import { executorChoices, executorOf } from "@lighthouse/ui/home/executors";
import { instanceName } from "@lighthouse/ui/home/instances";
import { actorTitle } from "@lighthouse/ui/home/tasks";
import type { ExecutorBoxSaid, ExecutorBoxWire, StartBoxSaid } from "../list/card-wire";
import { CTX } from "../list/list";
import type { HungFrom } from "../list/menu-popup";
import { openBox } from "../list/start-popup";
import type { Actor, Gatherer } from "../list/types";
import { state } from "../page/state";
import { appNamed } from "./apps";
import { lighthouse } from "./features";

const say = (text: string) => void lighthouse.system.notify.say(text).catch(() => {});

/** The picker's wire for agent `a` of `g`: its executor now, and each machine with the folder offered there. */
export function executorWire(g: Gatherer, a: Actor): ExecutorBoxWire {
  const x = executorOf(CTX, g.name, a, (app) => !!appNamed(app)?.executor);
  return { kind: "executor", ...executorChoices(state.home!, a, x, ago), error: "" };
}

/** The picker opened for agent `a` of `g`, hung at `at`: a machine and folder picked, its executor moved there. */
export function openExecutorBox(g: Gatherer, a: Actor, at: HungFrom): void {
  const go = async (s: StartBoxSaid | ExecutorBoxSaid) => {
    if (!("move" in s)) return;
    const { machine, folder } = s.move;
    await lighthouse.system.agents.executor(g.name, a.channel, machine, folder.trim());
    say(`${actorTitle(a)} runs its commands on ${instanceName(machine)} now, in ${folder.trim()}`);
  };
  openBox(`executor:${g.name}\u0000${a.channel}`, at, executorWire(g, a), go, (why) => say(`Not moved: ${why}`));
}
