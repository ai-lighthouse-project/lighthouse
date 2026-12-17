// THE LOGO'S MENU, as the App draws it (Live.tsx: into the top bar's .about-wrap, once first opened), over its store
// (core/store/chrome.ts): a title, its Update (Lighthouse's own update and its apps': Update.tsx, the card it opens under
// the head) and its ×; Settings (the first party app: the look, Lighthouse's settings, the apps)
// opened from it; this page's own choices it has no call for (Chat's earlier turns, the notifications'); the hook servers; the
// groups' and apps' managers; at its foot, whether it is live and the home it shows. Each button does what the module
// whose it is set in the store (its `acts`); its parts keep the ids the page's tests and the reader's own views know
// them by.
import { InfoMark } from "@lighthouse/ui/InfoMark";
import { liveState, useChrome } from "../core/store/chrome";
import { Leave } from "../features/notify/Leave";
import { X } from "./Chrome";
import { UpdateButton, UpdateCard } from "./Update";

const pressed = (on: boolean) => (on ? "true" : "false");

/** The page's state, said: its dot green while live, amber paused, red on an error (drawn alone as it changes: at each
 * draw of the page, its clock). */
function LiveSaid() {
  const live = useChrome((s) => s.live);
  return (
    <span className="live">
      <span className="state-dot" id="state-dot-2" data-state={live ? liveState(live) : undefined}></span>
      <span id="live" role="status">
        {live}
      </span>
    </span>
  );
}

/** Pause, or Resume (none in a snapshot). */
function Pause() {
  const paused = useChrome((s) => s.paused);
  const snapshot = useChrome((s) => s.snapshot);
  const acts = useChrome((s) => s.acts);
  return (
    <button
      id="pause"
      type="button"
      title={paused ? "Resume live updates" : "Pause live updates (agents keep running)"}
      style={snapshot ? { display: "none" } : undefined}
      onClick={() => acts.pause?.()}
    >
      {paused ? "Resume" : "Pause"}
    </button>
  );
}

/** Chat's earlier turns and the notifications' choices: the page's own picks. */
function Picks() {
  const earlier = useChrome((s) => s.earlier);
  const heed = useChrome((s) => s.heed);
  const acts = useChrome((s) => s.acts);
  const heeds = (what: "actors" | "system", on: boolean) => (heed ? pressed(heed[what] === on) : undefined);
  const heedButton = (what: "actors" | "system", on: boolean, title: string, text: string) => (
    <button
      type="button"
      data-heed={`${what}:${on ? "on" : "off"}`}
      title={title}
      aria-pressed={heeds(what, on)}
      onClick={() => acts.heed?.(what, on)}
    >
      {text}
    </button>
  );
  const earlierButton = (pick: "messages" | "whole", title: string, text: string) => (
    <button
      type="button"
      data-earlier-pick={pick}
      title={title}
      aria-pressed={pressed(earlier === pick)}
      onClick={() => acts.earlier?.(pick)}
    >
      {text}
    </button>
  );
  return (
    <section className="about-sec">
      <h4 className="about-h">This page</h4>
      <div className="about-row">
        <h4>
          Chat's earlier turns
          <InfoMark>
            How an agent's pane shows the turns before its latest one. <b>Messages only</b>: your messages alone, each
            one clicked to show the agent's replies. <b>Whole</b>: every turn with its replies.
          </InfoMark>
        </h4>
        <div className="views" id="chat-earlier" role="group" aria-label="Chat's earlier turns">
          {earlierButton("messages", "Your messages only · click one to show the replies", "Messages only")}
          {earlierButton("whole", "With the agent's replies · click a message to fold them", "Whole")}
        </div>
      </div>
      <div className="about-row col">
        <h4>
          Notifications
          <InfoMark>
            What Lighthouse tells you of in the screen's corner. <b>Agents too</b>: also an agent waiting for your
            answer, or stopped on an error; <b>Apps only</b>: only what apps notify you of. <b>On this computer too</b>:
            also your computer's own notification while Lighthouse isn't in front; <b>In the platform only</b>: only in
            Lighthouse.
          </InfoMark>
        </h4>
        <div
          className="views"
          id="notify-actors"
          role="group"
          aria-label="Agents waiting for you or stopped on an error"
        >
          {heedButton(
            "actors",
            true,
            "Also notify when an agent is waiting for you or stops on an error",
            "Agents too",
          )}
          {heedButton("actors", false, "Only app notifications", "Apps only")}
        </div>
        <div className="views" id="notify-system" role="group" aria-label="On this computer">
          {heedButton(
            "system",
            true,
            "Also show a system notification when the platform isn't in front",
            "On this computer too",
          )}
          {heedButton("system", false, "Only in the platform", "In the platform only")}
        </div>
        <div className="row" id="notify-leave">
          <Leave />
        </div>
      </div>
    </section>
  );
}

export function About() {
  const about = useChrome((s) => s.about);
  const settings = useChrome((s) => s.settings);
  const groups = useChrome((s) => s.groups);
  const homePath = useChrome((s) => s.homePath);
  const servers = useChrome((s) => s.servers);
  const acts = useChrome((s) => s.acts);
  return (
    <div className="about" id="about" hidden={!about}>
      <div className="about-head">
        <h3>Settings</h3>
        <div className="about-head-end">
          {/* Lighthouse's own update, and its apps' (Update.tsx): not in a snapshot */}
          {settings ? <UpdateButton /> : null}
          <button
            className="about-x"
            id="about-x"
            type="button"
            title="Close (Esc)"
            aria-label="Close settings"
            onClick={() => acts.close?.()}
          >
            {X}
          </button>
        </div>
      </div>
      {settings ? <UpdateCard /> : null}
      <div className="row about-open" id="open-cfg" hidden={!settings}>
        <span className="cfg-note">Look, model and apps</span>
        <button id="open-settings" type="button" className="primary" onClick={() => acts.settings?.("general")}>
          Open Settings
        </button>
      </div>
      <Picks />
      <section className="about-sec">
        <h4 className="about-h">Lighthouse</h4>
        <details className="cfg-more">
          <summary>
            <span className="tw" aria-hidden="true"></span>Hook servers
          </summary>
          <div className="servers" id="servers">
            {servers}
          </div>
        </details>
      </section>
      <section className="about-sec opt">
        <h4 className="about-h">Groups and apps</h4>
        <div id="groups-cfg" hidden={!groups}>
          <div className="row">
            <span className="groups-say">Who shares context with whom</span>
            <button id="manage-groups" type="button" onClick={() => acts.groups?.()}>
              Manage groups
            </button>
          </div>
        </div>
        <div id="apps-cfg" hidden={!settings}>
          <div className="row">
            <span className="apps-say">Install and uninstall apps</span>
            <button id="manage-apps" type="button" onClick={() => acts.settings?.("apps")}>
              Manage apps
            </button>
          </div>
        </div>
      </section>
      <div className="about-foot">
        <div className="row">
          <LiveSaid />
          <Pause />
        </div>
        <div className="home" id="home" title={homePath}>
          {homePath}
        </div>
      </div>
    </div>
  );
}
