// The fake platform's agents, as the platform keeps them (fake-platform.ts's FakePlatform): an agent's state, a new
// agent started (agents.start), and (1.19) one of the instance's own closed (agents.close) -- each a FakePlatform
// method's body, kept here so that the fake's file stays one reader's size.
import { failure, type Incoming } from "@lighthouse/protocol";
import type { Instance } from "./answers.ts";
import type { FakePlatform } from "./fake-platform.ts";
import { firstParty } from "./manifest.ts";

type Args = Record<string, unknown>;
const without = (o: Args, key: string): Args => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));

/** An agent's state as agents.state answers it: idle, its turn over, unless the test said otherwise (`states`). */
export function stateOf(p: FakePlatform, channel: string): Args {
  return {
    status: "idle",
    turn_over: true,
    asking: null,
    failing: null,
    stopped: null,
    name: channel,
    ...(p.states[channel] || {}),
  };
}

/** agents.start: a new agent, "agent-<n>" -- (1.19) at work as the platform says one is till its first message has
 * reached it (the test ends its turn: setState), unless the test said its state already -- attached as the instance's
 * own (1.18) unless attach=false. */
export async function started(p: FakePlatform, inst: Instance, args: Args): Promise<string> {
  const channel = `agent-${p.started.length + 1}`;
  p.started.push({ channel, ...without(args, "instance") });
  if (!p.states[channel]) p.setState(channel, { status: "starting", turn_over: false });
  if (args.attach !== false) await p.attach(inst, channel, true);
  return channel;
}

/** (1.19) agents.close: one of the instance's own agents closed, as the platform closes it -- any other refused; Chat's
 * (the system tier's: any agent) answered as the pane's calls are. */
export function closed(p: FakePlatform, inst: Instance, args: Args, inc: Incoming): unknown {
  const channel = String(args.channel);
  if (p.manifest && firstParty(p.manifest) && p.manifest.capabilities?.chat) {
    if (p.pane.serves("agents.close")) return p.pane.serve("agents.close", args, inc);
    const got = p.answers["agents.close"] ?? null;
    return typeof got === "function" ? (got as (a: Args) => unknown)(without(args, "instance")) : got;
  }
  if (!p.ownAgents.has(`${inst.id} ${channel}`)) {
    const message = `${channel}: not one of this ${p.manifest?.label || p.name}'s own agents -- an app closes only its own`;
    p.refused.push({ call: "agents.close", message });
    throw failure("refused", message);
  }
  p.agentsClosed.push(channel);
  p.setState(channel, { status: "closed", turn_over: true, stopped: "closed" });
  return null;
}
