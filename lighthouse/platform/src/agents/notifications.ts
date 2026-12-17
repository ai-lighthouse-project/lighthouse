import type { Row } from "../interfaces/agents.ts";
import type { Grants } from "./grants.ts";
import type { Timers } from "./timers.ts";

/** Timer and actor-watch rows shown in Chat while their notifications are pending. */
export function pendingNotifications(
  timers: Pick<Timers, "forChannels">,
  grants: Pick<Grants, "watchesOf">,
  channels: readonly string[],
  nameOf: (target: string) => string,
): Row[] {
  return [
    ...timers.forChannels(channels).map((timer) => ({
      id: "notification:timer:" + timer.id,
      kind: "notification-timer",
      label: timer.every === null ? "One-time status update" : "Status update every " + timer.every + " min",
      started: timer.set / 1000,
      event_at: timer.at / 1000,
      waited_on: false,
    })),
    ...channels
      .flatMap((channel) => grants.watchesOf(channel))
      .map((watch) => ({
        id: "notification:actor:" + watch.id,
        kind: "notification-actor-watch",
        label: "Waiting for " + (nameOf(watch.target) || watch.target.slice(0, 8)) + " to finish",
        started: watch.minted_at,
        waited_on: false,
      })),
  ];
}
