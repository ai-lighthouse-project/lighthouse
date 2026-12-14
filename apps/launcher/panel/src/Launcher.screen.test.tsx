// The screen a new agent's terminal runs in when the Launcher's first message opens it: its harness's own, as Chat's
// send asks (term.ts's fullscreenFor) -- full screen unless the home says the harness has none. Claude Code's classic
// screen shows its command rows as the commands; its full screen, as what Claude says each does.
import { act, fireEvent } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { launchFullscreen } from "./actions";
import { useLauncher } from "./store";
import { NEW, box, enter, fake, home, homeIs, tab } from "./Launcher.testing";

const INFO = {
  claude: { runs: true, mcp: true, label: "Claude Code", fullscreen: true },
  codex: { runs: true, mcp: true, label: "Codex", fullscreen: false },
};

async function start(harness: string) {
  homeIs(home({ harness_info: INFO }));
  tab();
  act(() => useLauncher.setState({ harness }));
  fireEvent.change(box(), { target: { value: "Look at the parser" } });
  await enter();
  return fake.made("agents.send");
}

describe("the screen of a terminal the Launcher's first message opens", () => {
  it("is Claude Code's full screen", async () => {
    expect(await start("claude")).toEqual([
      { channel: NEW, text: "Look at the parser", group: "demo", fullscreen: true },
    ]);
  });

  it("is Codex's classic screen, as its harness says", async () => {
    expect(await start("codex")).toEqual([
      { channel: NEW, text: "Look at the parser", group: "demo", fullscreen: false },
    ]);
  });

  it("is full screen where the home says nothing of the harness's screen, or nothing of the harness", () => {
    expect(launchFullscreen(home({ harness_info: INFO }) as never, "claude")).toBe(true);
    expect(launchFullscreen(home({ harness_info: INFO }) as never, "codex")).toBe(false);
    expect(launchFullscreen(home() as never, "claude")).toBe(true); // an entry with no `fullscreen`
    expect(launchFullscreen(home({ harness_info: {} }) as never, "claude")).toBe(true); // no entry
    expect(launchFullscreen(home({ harness_info: undefined }) as never, "claude")).toBe(true); // no harness_info
    expect(launchFullscreen(null, "claude")).toBe(true);
  });
});
