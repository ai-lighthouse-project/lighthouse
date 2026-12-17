import { useRef, useState } from "react";
import { terminalFont, terminalFontSize } from "@lighthouse/tokens";
import {
  chatStyle,
  chatStylePreset,
  chatStylePresets,
  readChatStyle,
  terminalBackground,
  type ChatStyle,
} from "@lighthouse/ui/chat-style";
import { chooseSetting } from "./store";
import type { AppSetting, CatalogApp } from "./types";

export function ChatStyleSetting({ app, setting }: { app: CatalogApp; setting: AppSetting }) {
  const file = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<ChatStyle | null>(null);
  const [error, setError] = useState("");
  const value = setting.value ?? "Chat view";
  const lightBackground = app.settings?.find(({ name }) => name === "terminal_background_light");
  const darkBackground = app.settings?.find(({ name }) => name === "terminal_background_dark");
  const active = chatStyle(value, lightBackground?.value, darkBackground?.value);
  const current = chatStylePreset(value) ?? "Custom";
  const sample = draft ?? active;
  const apply = (value: string) => void chooseSetting(app, setting.name, value);

  const load = async (chosen: File) => {
    setDraft(null);
    setError("");
    try {
      if (chosen.size > 65_536) throw new Error("Choose a Chat style file under 64 KB.");
      const style = readChatStyle(await chosen.text());
      if ([...JSON.stringify(style)].length > 4000) throw new Error("The style has too many settings to save.");
      setDraft(style);
    } catch (error) {
      setError((error as Error).message);
    }
  };

  const download = () => {
    const href = URL.createObjectURL(new Blob([JSON.stringify(sample, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = href;
    link.download = "chat-style.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  };

  return (
    <div className="ap-setting ap-chat-style">
      <div className="ap-opens">
        <label className="ap-opens-l" htmlFor="chat-style-choice">
          Chat style
        </label>
        <select
          id="chat-style-choice"
          className="ap-input"
          value={current}
          onChange={(event) => {
            setDraft(null);
            setError("");
            apply(event.currentTarget.value);
          }}
        >
          {chatStylePresets.map((preset) => (
            <option key={preset}>{preset}</option>
          ))}
          {current === "Custom" ? <option value="Custom">{active.name}</option> : null}
        </select>
        <input
          ref={file}
          type="file"
          accept=".json,application/json"
          hidden
          onChange={(event) => {
            const chosen = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (chosen) void load(chosen);
          }}
        />
        <button type="button" className="ap-input" onClick={() => file.current?.click()}>
          Import JSON
        </button>
        <button type="button" className="ap-input" onClick={download}>
          Export JSON
        </button>
      </div>
      {current === "Terminal view" ? (
        <>
          {lightBackground ? (
            <BackgroundSetting
              key={String(lightBackground.value)}
              app={app}
              setting={lightBackground}
              fallback="#fcfcfb"
            />
          ) : null}
          {darkBackground ? (
            <BackgroundSetting
              key={String(darkBackground.value)}
              app={app}
              setting={darkBackground}
              fallback="#1f1f1d"
            />
          ) : null}
        </>
      ) : null}
      {error ? <p role="alert">{error}</p> : null}
      {draft ? (
        <div>
          <strong>{draft.name}</strong>
          <StyleSample style={draft} />
          <button
            type="button"
            className="ap-input"
            onClick={() => {
              apply(JSON.stringify(draft));
              setDraft(null);
            }}
          >
            Apply style
          </button>
          <button type="button" className="ap-input" onClick={() => setDraft(null)}>
            Cancel
          </button>
        </div>
      ) : null}
    </div>
  );
}

function BackgroundSetting({ app, setting, fallback }: { app: CatalogApp; setting: AppSetting; fallback: string }) {
  const saved = terminalBackground(setting.value)?.toLowerCase();
  const [color, setColor] = useState(saved ?? fallback);
  return (
    <div className="ap-opens">
      <label className="ap-opens-l" htmlFor={setting.name}>
        {setting.label}
      </label>
      <input id={setting.name} type="color" value={color} onChange={(event) => setColor(event.currentTarget.value)} />
      <button
        type="button"
        className="ap-input"
        disabled={color === (saved ?? fallback)}
        aria-label={`Apply ${setting.label.toLowerCase()}`}
        onClick={() => void chooseSetting(app, setting.name, color)}
      >
        Apply
      </button>
      {saved ? (
        <button
          type="button"
          className="ap-input"
          aria-label={`Reset ${setting.label.toLowerCase()}`}
          onClick={() => void chooseSetting(app, setting.name, "")}
        >
          Reset
        </button>
      ) : null}
    </div>
  );
}

function StyleSample({ style }: { style: ChatStyle }) {
  return (
    <div
      className="ap-style-preview"
      style={{
        fontFamily: style.font === "mono" ? terminalFont : undefined,
        fontSize: style.layout === "transcript" && style.font === "mono" ? terminalFontSize : undefined,
        background: `light-dark(${style.light?.surface ?? "var(--term-bg)"}, ${style.dark?.surface ?? "var(--term-bg)"})`,
        color: `light-dark(${style.light?.text ?? "var(--term-ink)"}, ${style.dark?.text ?? "var(--term-ink)"})`,
      }}
    >
      <p
        style={{
          borderRadius: style.layout === "bubbles" ? 8 : 2,
          padding: style.density === "compact" ? "2px 6px" : "5px 8px",
          background: `light-dark(${style.light?.prompt ?? "var(--term-user)"}, ${style.dark?.prompt ?? "var(--term-user)"})`,
        }}
      >
        {style.prompt ?? (style.layout === "transcript" ? "›" : "")} Run the parser tests.
      </p>
      <p>{style.tools === "grouped" ? "Explored · read 2 files" : "Read tests/test_parser.py"}</p>
      <p>All 12 tests passed.</p>
    </div>
  );
}
