// ag's settings in Settings' General: what they show of config.toml, and what each form sends (the panel's `lighthouse`, a
// fake: its config.* calls answered and kept); the look as the page answers it (config.look).
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FakeLighthouse } from "@lighthouse/kit/testing";
import { fakeLighthouse } from "../testing";
import { AgSettings, ModelInput } from "./AgSettings";
import { Look } from "./Look";
import { useSettings } from "./store";
import type { Settings } from "./types";

const SETTINGS: Settings = {
  path: "/home/u/.ag/config.toml",
  exists: true,
  error: "",
  version: "v1",
  text: '[context.model]\nmodel = ""\n',
  llm: { model: "", api_base: "", key_env: "" },
  env: {},
  policies: { available: ["proactive_context_manager", "pcm_small"], default: "proactive_context_manager" },
  pollers: { available: ["file_changes"], default: ["file_changes"] },
  cli: { gatherer: "", harnesses: { claude: { command: ["claude"], port: 4013 } } },
};

let fake: FakeLighthouse;
/** The panel's `lighthouse`, its calls answered as `answers` says (a value, or fn(args) -> it; thrown: refused). */
const answering = (answers: Record<string, unknown>) => {
  fake = fakeLighthouse(answers);
  return fake;
};

beforeEach(() =>
  useSettings.setState({
    settings: SETTINGS,
    rev: 1,
    said: "",
    savedDefaults: "",
    file: { open: false, error: "", rev: 0 },
    harnesses: null,
  }),
);
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Look", () => {
  it("shows the look the page answers, and sets each pick at once", async () => {
    let now = { theme: "dark", avatars: "acting" };
    const got = answering({ "config.look": (a: Partial<typeof now>) => (now = { ...now, ...a }) });
    await act(async () => {
      render(<Look />);
    });
    const pressed = (id: string) =>
      [...document.querySelectorAll(`#${id} button[aria-pressed=true]`)].map((b) => b.textContent);
    expect([pressed("theme"), pressed("avatar-mode")]).toEqual([["Dark"], ["Acting"]]);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Light" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "Simple" }));
    });
    expect([pressed("theme"), pressed("avatar-mode")]).toEqual([["Light"], ["Simple"]]);
    expect(got.made("config.look")).toEqual([{}, { theme: "light" }, { avatars: "simple" }]);
  });
});

describe("AgSettings", () => {
  it("keeps what is typed in its forms when config.toml is opened and the settings read again unchanged", async () => {
    answering({ "config.read": SETTINGS });
    render(<AgSettings closePanel={() => {}} />);
    fireEvent.change(screen.getByLabelText("Gatherer model"), { target: { value: "claude-code/opus" } });
    await act(async () => {
      fireEvent.click(document.getElementById("cfg-edit")!);
    });
    expect(useSettings.getState().file.open).toBe(true);
    expect((screen.getByLabelText("Gatherer model") as HTMLInputElement).value).toBe("claude-code/opus");
  });

  it("says no model is set, and lists the harnesses ag runs", () => {
    answering({});
    render(<AgSettings closePanel={() => {}} />);
    const note = document.getElementById("cfg-model-note")!;
    expect(note.textContent).toMatch(/^No model set: Gatherer calls fail/);
    expect(note.className).toBe("cfg-note bad");
    expect(document.getElementById("cfg-harnesses")!.textContent).toBe("claude runs claude · hook port 4013");
    expect((screen.getByLabelText("Gatherer model") as HTMLInputElement).value).toBe("");
  });

  it("sets the model, says what it runs on, and closes the panel", async () => {
    const got = answering({
      "config.model": (b: { model: string }) => ({
        ...SETTINGS,
        llm: { ...SETTINGS.llm, model: b.model },
        said: "Runs on Claude Code.",
      }),
    });
    const closePanel = vi.fn();
    render(<AgSettings closePanel={closePanel} />);
    fireEvent.change(screen.getByLabelText("Gatherer model"), { target: { value: "claude-code/sonnet" } });
    await act(async () => {
      fireEvent.submit(document.getElementById("cfg-model")!);
    });
    expect(got.made("config.model")).toEqual([{ model: "claude-code/sonnet", api_base: "", key_env: "" }]);
    expect(closePanel).toHaveBeenCalledOnce();
    expect(document.getElementById("cfg-model-note")!.textContent).toBe("Runs on Claude Code.");
    expect((screen.getByLabelText("Gatherer model") as HTMLInputElement).value).toBe("claude-code/sonnet");
  });

  it("suggests models in the page under the box: filtered, picked by click or by keys", () => {
    let v = "";
    const { rerender } = render(<ModelInput value={v} onChange={(x) => (v = x)} />);
    const box = screen.getByLabelText("Gatherer model");
    fireEvent.focus(box);
    expect(screen.getAllByRole("option").length).toBe(5);
    rerender(<ModelInput value="codex" onChange={(x) => (v = x)} />);
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual(["codex/gpt-5-mini"]);
    fireEvent.mouseDown(screen.getByRole("option"));
    expect(v).toBe("codex/gpt-5-mini");
    expect(screen.queryByRole("listbox")).toBeNull();
    rerender(<ModelInput value="" onChange={(x) => (v = x)} />);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(v).toBe("claude-code/haiku");
  });

  it("saves the defaults, as the file's version had them, and says so", async () => {
    const got = answering({ "config.defaults": () => SETTINGS });
    render(<AgSettings closePanel={() => {}} />);
    fireEvent.change(document.getElementById("cfg-policy")!, { target: { value: "pcm_small" } });
    fireEvent.click(screen.getByLabelText("file_changes"));
    await act(async () => {
      fireEvent.submit(document.getElementById("cfg-defaults")!);
    });
    expect(got.made("config.defaults")).toEqual([{ version: "v1", policy: "pcm_small", pollers: [], group: "" }]);
    expect(document.getElementById("cfg-defaults-note")!.textContent).toBe("Saved: for new groups");
  });

  it("sets the harness a new agent starts on: those that run here, the default first; kept at once", async () => {
    let start = "claude";
    const hs = [
      { name: "claude", label: "Claude Code" },
      { name: "codex", label: "Codex" },
    ];
    const got = answering({
      "agents.harnesses": () => [...hs].sort((a, b) => (a.name === start ? -1 : b.name === start ? 1 : 0)),
      "config.defaults": (b: { harness: string }) => {
        start = b.harness;
        return { ...SETTINGS, cli: { ...SETTINGS.cli, harness: b.harness } };
      },
    });
    await act(async () => {
      await useSettings.getState().readHarnesses();
    });
    render(<AgSettings closePanel={() => {}} />);
    const pick = screen.getByLabelText("New agents run on") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.textContent)).toEqual(["Claude Code", "Codex"]);
    expect(pick.value).toBe("claude");
    await act(async () => {
      fireEvent.change(pick, { target: { value: "codex" } });
    });
    expect(got.made("config.defaults")).toEqual([{ version: "v1", harness: "codex" }]);
    expect((screen.getByLabelText("New agents run on") as HTMLSelectElement).value).toBe("codex");
    expect(document.getElementById("cfg-start-note")!.textContent).toBe("Saved");
    act(() => useSettings.setState({ harnesses: [hs[0]] })); // one alone: nothing to choose
    expect(screen.queryByLabelText("New agents run on")).toBeNull();
  });

  it("opens config.toml as it is now, shows why a save failed, and closes", async () => {
    answering({
      "config.read": { ...SETTINGS, text: "fresh = 1\n" },
      "config.save": () => {
        throw new Error("config.toml changed since it was loaded. Reload and try again.");
      },
    });
    render(<AgSettings closePanel={() => {}} />);
    const dialog = document.getElementById("cfg-file")!;
    expect(dialog.hidden).toBe(true);
    await act(async () => {
      fireEvent.click(screen.getByText("Edit config.toml…"));
    });
    expect(dialog.hidden).toBe(false);
    expect((screen.getByRole("textbox", { name: "config.toml" }) as HTMLTextAreaElement).value).toBe("fresh = 1\n");
    await act(async () => {
      fireEvent.submit(document.getElementById("cfg-file-form")!);
    });
    expect(document.getElementById("cfg-file-err")!.textContent).toBe(
      "config.toml changed since it was loaded. Reload and try again.",
    );
    fireEvent.click(screen.getByText("Cancel"));
    expect(dialog.hidden).toBe(true);
  });
});
