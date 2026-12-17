// WHAT AN APP DOES WHEN CLOSED: one with work of its own ([[schedules]]) either stops or keeps running, as the reader
// chose (settings.ts's `background`, Settings' Apps page: "When closed").
//
//   KEEPS RUNNING  The page does not end its last instance as its window closes (features/layout/lifecycle.ts): the
//                  instance stays open with no panel shown, so its backend, its own agents and its notifications go
//                  on, and the Dock keeps it, marked running in the background. Its schedules run even with no
//                  instance at all (schedules.ts). The Dock's "Stop Background" is its real close: every instance of
//                  its closed, no schedule of its run, its backend's process ended -- until it is next opened, or
//                  started again there.
//   STOPS          (the default) Its schedules run only while an instance is open, and its backend's process is ended
//                  STOP_GRACE seconds after its last instance closes, unless one opened meanwhile.
//
//   backgroundOf(host, m)          "off", "running" or "stopped"; null: it has no work the platform keeps
//   setBackground(host, name, run) stopped, or started again -> {background}
//   reopened(host, name)           an instance of it opened: stopped, it runs again
//   lastClosed(host, instance)     an instance of it closing: one that stops, stopped once none is left
//   changed(host)                  what the list says of it changed: those that follow the list read it again
import type { Manifest } from "@lighthouse/protocol";
import type { Instance } from "../interfaces/apps.ts";
import { AppError } from "../interfaces/dispatch.ts";
import type { Apps } from "./apps.ts";
import { stopHome } from "./hosted.ts";
import type { Background } from "./settings.ts";

/** seconds after its last instance closes before the process of an app that stops is ended */
export const STOP_GRACE = 30;

/** What app manifest `m`'s work is while none of its instances is open; null: it has none the platform keeps -- no
 * [[schedules]], or (step 28) an app that connected, which keeps its own time. */
export function backgroundOf(host: Apps, m: Manifest): Background | null {
  return host.o.installed.connected?.holds(m.name) ? null : host.settings.background(m);
}

/** What the list says of an app's background work changed: read again by those that follow it (the Dock). */
export function changed(host: Apps): void {
  host.background?.listed();
  host.appsChanged?.();
}

/** Whether an instance of app `name` is open here, `but` apart (one closing now). */
const openHere = (host: Apps, name: string, but: string | null = null): boolean =>
  host.places.all().some((i) => i.app === name && i.id !== but && !host.lighthouses?.elsewhere(i.id));

/** App `name`'s background work started again (`run`), or stopped until the app is next opened: every instance of its
 * closed (`closeAll`), no schedule of its run, its backend's process ended (started afresh on the next need; the
 * desktop app's link not told: it would start it again) -> {background}. AppError 409: it is not kept running. */
export async function setBackground(host: Apps, name: string, run: boolean): Promise<{ background: Background }> {
  const h = host.need(name);
  const was = backgroundOf(host, h.manifest);
  if (was === null || was === "off")
    throw new AppError(`${h.manifest.label} isn't kept running in the background`, 409);
  const now = host.settings.stopBackground(h.manifest, !run) as Background;
  if (!run) {
    await host.background?.closeAll(name);
    if (!h.on.size && !openHere(host, name)) await stopHome(h);
  }
  if (now !== was) changed(host);
  return { background: now };
}

/** An instance of app `name` opened: its background work, stopped from the Dock, runs again. */
export function reopened(host: Apps, name: string): void {
  const m = host.hostedApps.get(name)?.manifest;
  if (!m || host.settings.background(m) !== "stopped") return;
  host.settings.stopBackground(m, false);
  changed(host);
}

/** Instance `instance` closing: where its app is one that stops when closed and no other instance of its is open,
 * its backend's process is ended `grace` seconds on -- unless one opened meanwhile, or the reader keeps it running
 * by then -> the timer (a test's to wait on), or null: nothing to stop. */
export function lastClosed(host: Apps, instance: Instance, grace = STOP_GRACE): NodeJS.Timeout | null {
  const name = instance.app;
  const h = host.hostedApps.get(name);
  if (!h || backgroundOf(host, h.manifest) !== "off" || openHere(host, name, instance.id)) return null;
  const timer = setTimeout(() => {
    const now = host.hostedApps.get(name);
    if (now !== h || now.on.size || backgroundOf(host, now.manifest) !== "off" || openHere(host, name)) return;
    void stopHome(now);
  }, grace * 1000);
  timer.unref();
  return timer;
}

/** How app manifest `m` opens and what it does with none open, as the catalog shows it (the installer's `opens`). */
export const opensOf = (host: Apps, m: Manifest) => ({ ...host.settings.opens(m), background: backgroundOf(host, m) });
