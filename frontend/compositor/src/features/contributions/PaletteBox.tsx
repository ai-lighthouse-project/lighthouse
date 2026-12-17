// THE COMMAND PALETTE, as React draws it (palette.ts opens it: a mount of the page's root in the page's body): a box for
// the words typed over the commands they find (palette.ts's matching: the commands as they are now), the one picked
// marked -- moved by ↑ and ↓, run by Enter or a click -- closed by Esc or a press outside it (`done`: with the focus
// given back, but for a command run). Each key's change drawn at once (flushSync).
import { contributionIcon } from "@lighthouse/ui/contribution-icons";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { Offered } from "../../core/features/contributions";
import { Html } from "../../core/ui/PageNode";
import { matching } from "./palette";
import { paletteCommands } from "./points";

export function Palette({ done }: { done: (back?: boolean) => void }) {
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const q = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const all = paletteCommands(); // (as they are now: one that came while it is open, there)
  const shown = matching(all, typed);
  const sel = Math.min(at, Math.max(0, shown.length - 1));
  const pick = (o: Offered) => {
    done(false);
    void o.run();
  };
  useLayoutEffect(() => q.current?.focus(), []);
  useLayoutEffect(() => {
    list.current?.querySelector<HTMLElement>("[aria-selected=true]")?.scrollIntoView?.({ block: "nearest" });
  });
  useEffect(() => {
    const away = (ev: PointerEvent) => {
      if (!(ev.target instanceof Node) || !box.current?.contains(ev.target)) done();
    };
    document.addEventListener("pointerdown", away, true);
    return () => document.removeEventListener("pointerdown", away, true);
  }, [done]);
  return (
    <div className="palette-back">
      <div className="palette" role="dialog" aria-label="Commands" ref={box}>
        <input
          ref={q}
          className="palette-q"
          type="text"
          placeholder="Run a command…"
          aria-label="Run a command"
          role="combobox"
          aria-controls="palette-list"
          aria-expanded="true"
          aria-activedescendant={shown.length ? `palette-${sel}` : ""}
          autoComplete="off"
          spellCheck={false}
          value={typed}
          onChange={(ev) => {
            const v = ev.target.value;
            flushSync(() => {
              setTyped(v);
              setAt(0);
            });
          }}
          onKeyDown={(ev) => {
            if (ev.key === "Escape") {
              ev.preventDefault();
              ev.stopPropagation();
              done();
            } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
              ev.preventDefault();
              const n = shown.length;
              if (n) flushSync(() => setAt((sel + (ev.key === "ArrowDown" ? 1 : n - 1)) % n));
            } else if (ev.key === "Enter" && !ev.nativeEvent.isComposing) {
              ev.preventDefault();
              const o = shown[sel];
              if (o) pick(o);
            }
          }}
        />
        <ul className="palette-list" id="palette-list" role="listbox" ref={list}>
          {shown.length ? (
            shown.map((o, i) => (
              <li
                key={`${o.app} ${o.command} ${i}`}
                role="option"
                id={`palette-${i}`}
                aria-selected={i === sel ? "true" : "false"}
                data-app={o.app}
                data-command={o.command}
                onPointerDown={(ev) => ev.preventDefault()} // (the box keeps the focus)
                onClick={() => pick(o)}
              >
                <span className="palette-icon">
                  <Html node={contributionIcon(o.icon, 15)} />
                </span>
                <span className="palette-title">{o.title}</span>
                <span className="palette-app">{o.label}</span>
              </li>
            ))
          ) : (
            <li className="palette-none">{all.length ? "No command matches" : "No commands yet"}</li>
          )}
        </ul>
      </div>
    </div>
  );
}
