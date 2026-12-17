// The page's look, as Settings picks it: the theme (the system's, light or dark) and how an actor at work is drawn
// (acting out what it does, or simple) -- through `lighthouse.system.config.look`, the page's own to answer (kept in its
// browser): read as it is drawn, each pick set at once, the buttons pressed as the page answers.
import { InfoMark } from "@lighthouse/ui/InfoMark";
import { useEffect, useState } from "react";
import { lighthouse } from "../lighthouse";

export interface LookNow {
  theme: string;
  avatars: string;
}

const THEMES = [
  ["system", "System", undefined],
  ["light", "Light", undefined],
  ["dark", "Dark", undefined],
] as const;
const AVATARS = [
  ["acting", "Acting", "Shows what it's doing"],
  ["simple", "Simple", "Small, with one animation"],
] as const;

/** A row of buttons, one pressed: `pick`'s value. */
function Picks(props: {
  id: string;
  label: string;
  attr: string;
  options: readonly (readonly [string, string, string | undefined])[];
  now: string | undefined;
  pick: (v: string) => void;
}) {
  return (
    <div className="views" id={props.id} role="group" aria-label={props.label}>
      {props.options.map(([v, label, title]) => (
        <button
          key={v}
          type="button"
          {...{ [`data-${props.attr}-pick`]: v }}
          title={title}
          aria-pressed={props.now === v ? "true" : "false"}
          onClick={() => props.pick(v)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/** The two picks, each a row of Settings' "This page". */
export function Look() {
  const [now, setNow] = useState<LookNow | null>(null);
  const [error, setError] = useState("");
  const ask = (args: { theme?: string; avatars?: string }) =>
    lighthouse()
      .system.config.look(args)
      .then(
        (got) => {
          setNow(got as unknown as LookNow);
          setError("");
        },
        (e: Error) => setError(e.message),
      );
  useEffect(() => {
    void ask({});
  }, []);
  return (
    <>
      <div className="about-row">
        <h4>Theme</h4>
        <Picks
          id="theme"
          label="Theme"
          attr="theme"
          options={THEMES}
          now={now?.theme}
          pick={(v) => void ask({ theme: v })}
        />
      </div>
      <div className="about-row">
        <h4>
          Avatar at work
          <InfoMark>
            How an agent's avatar is drawn in its pane while it works. <b>Acting</b>: it acts out what it is doing:
            reading, writing, running a command. <b>Simple</b>: small, with one animation.
          </InfoMark>
        </h4>
        <Picks
          id="avatar-mode"
          label="Avatar at work"
          attr="avatar"
          options={AVATARS}
          now={now?.avatars}
          pick={(v) => void ask({ avatars: v })}
        />
      </div>
      {error ? <div className="cfg-note err">{error}</div> : null}
    </>
  );
}
