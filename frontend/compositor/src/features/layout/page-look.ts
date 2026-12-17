// The page's look, picked in Settings (apps/settings: the system tier's `config.look`, the page's to answer: `look`) and
// kept in this browser: light, dark or the system's; the actor at work acting or simple -- and, in the logo's menu,
// Chat's earlier turns as messages only or whole. And the menu itself: opened by its button, closed by it again, by a
// click elsewhere, by Esc.
import * as prefs from "../../core/prefs";
import { avatarMode, keepAvatarMode } from "../../core/page/avatar";
import { useTheme, type ThemePick } from "../../core/store/theme";
import { lighthouse } from "../../core/features";
import { chromeActs, useChrome } from "../../core/store/chrome";
import { flushSync } from "react-dom";
import { layout } from "./provide";

const $ = (id: string) => document.getElementById(id) as HTMLElement;
/** The platform's panel opened or closed: drawn so at once (the App's, over core/store/chrome.ts). */
export function setAbout(open: boolean): void {
  if (useChrome.getState().about !== open) flushSync(() => useChrome.setState({ about: open }));
}

// Light, dark, or the system's: kept in this browser, the page is dark until one is picked. "system": the system's look,
// followed as it changes (startLook's listener). The page always says which it shows (data-theme), so its stylesheet
// has the dark palette once (core/page/base.css).
const THEME_KEY = "ag-platform-theme";
let themePick = "system";
const systemDark = () => matchMedia("(prefers-color-scheme: dark)").matches;
/** The theme picked (`keep`: kept in this browser). */
export function setTheme(pick: string | null | undefined, keep: boolean): void {
  if (pick !== "light" && pick !== "dark") pick = "system";
  themePick = pick;
  const shown = pick === "light" || pick === "dark" ? pick : systemDark() ? "dark" : "light";
  flushSync(() => useTheme.setState({ pick: pick as ThemePick, shown })); // (set on the page at once: app/Theme.tsx)
  if (keep) prefs.setText(THEME_KEY, pick);
  window.dispatchEvent(new Event("ag-theme"));
}

// The actor at work in the Chat view: acting out what it does (the stage), or small with its one motion ("simple");
// kept in this browser, simple until one is picked -- a part of the look Chat's panels are told (ui.theme's `avatar`).
const AVATAR_KEY = "ag-platform-avatar";
/** How an actor at work is drawn, picked (`keep`: kept in this browser; `tell`: the panels told). */
export function setAvatarMode(pick: string | null | undefined, keep: boolean, tell = true): void {
  keepAvatarMode(pick === "acting" ? "acting" : "simple");
  if (keep) prefs.setText(AVATAR_KEY, avatarMode);
  if (tell) window.dispatchEvent(new Event("ag-theme"));
}

// The Chat's turns before the latest, at first: the user's messages only, a click on one showing the rest ("messages")
// -- all but the latest two the agent answered, the one before them folded once a newer turn has its first answer; or
// each whole, a click on its message folding it. Chat's own setting (apps/chat's [[settings]] earlier_turns: its panels
// told as it changes), picked here as on the Apps page; the pick shown here as this browser last made it.
const EARLIER_KEY = "ag-platform-chat-earlier";
/** Chat's earlier turns: "messages" or "whole". */
export let earlierTurns = "messages";
export function setEarlierTurns(pick: string | null | undefined, keep: boolean): void {
  earlierTurns = pick === "whole" ? "whole" : "messages";
  useChrome.setState({ earlier: earlierTurns as "messages" | "whole" }); // (its buttons pressed so: the App's)
  if (!keep) return;
  prefs.setText(EARLIER_KEY, earlierTurns);
  const chat = layout.agentApp(); // (the app of the agent slot: Chat)
  if (chat)
    lighthouse.system.apps
      .choose(chat, { settings: { earlier_turns: earlierTurns } })
      .catch((e: Error) => setAboutSaid(`Not kept: ${e.message}`));
}
const setAboutSaid = (text: string) => useChrome.setState({ live: text });

/** The page's look as Settings picks it (the system tier's `config.look`, the page's own to answer: the shell's `look`,
 * features/apps/shell-calls.ts): `theme` and `avatars`, each given set and kept in this browser -> both as they are
 * now. */
export function look(args: { theme?: unknown; avatars?: unknown }): { theme: string; avatars: string } {
  const { theme, avatars } = args;
  if (theme !== undefined && theme !== null && !["system", "light", "dark"].includes(String(theme)))
    throw new Error('config.look: theme is "system", "light" or "dark"');
  if (avatars !== undefined && avatars !== null && !["acting", "simple"].includes(String(avatars)))
    throw new Error('config.look: avatars is "acting" or "simple"');
  if (theme) setTheme(String(theme), true);
  if (avatars) setAvatarMode(String(avatars), true);
  return { theme: themePick, avatars: avatarMode };
}

/** The picks as kept, and the panel's listeners: data.ts's start runs it, in the order the page's script ran them. */
export function startLook(): void {
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (themePick === "system") setTheme("system", false);
    else window.dispatchEvent(new Event("ag-theme"));
  });
  setAvatarMode(prefs.text(AVATAR_KEY), false, false);
  setEarlierTurns(prefs.text(EARLIER_KEY), false);
  chromeActs({
    earlier: (pick) => setEarlierTurns(pick, true),
    close: () => setAbout(false), // its own ×, as Esc
  });
  setTheme(prefs.text(THEME_KEY) || "dark", false);
  $("about-btn").addEventListener("click", () => setAbout(!useChrome.getState().about));
  document.addEventListener("click", (ev) => {
    if (!(ev.target as Element).closest(".about-wrap")) setAbout(false);
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") setAbout(false);
  });
}
