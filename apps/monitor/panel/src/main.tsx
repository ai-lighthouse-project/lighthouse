// Monitor's panel: every actor's latest turn, full screen, in the overlay slot (apps/monitor; DESIGN.md, "The end",
// step 8). Connected (the panel kit's `lighthouse`, /_lighthouse/lighthouse.js: its instance the overlay's, in the first
// group), the avatars taken from the platform's origin, the clocks started (each card's "3m ago", a turn's time so
// far), then the Monitor at work (app.tsx).
import "@lighthouse/ui/old-keys"; // first: the keys this browser kept under the old name moved, before any is read
import "./styles";
import type { LighthouseGlobal } from "@lighthouse/kit/lighthouse";
import type { LighthouseFirstParty } from "@lighthouse/kit/lighthouse-system";
import { startClocks } from "@lighthouse/ui/clocks";
import { setAvatarOrigin } from "@lighthouse/ui/stage/model";
import { MonitorApp } from "./app";

declare global {
  interface Window {
    Lighthouse?: LighthouseGlobal;
  }
}

async function boot(): Promise<void> {
  const lighthouse = (await window.Lighthouse!.connect()) as unknown as LighthouseFirstParty;
  setAvatarOrigin(lighthouse.origin || "");
  startClocks();
  new MonitorApp(lighthouse, document.getElementById("monitor")!).start();
}

void boot();
