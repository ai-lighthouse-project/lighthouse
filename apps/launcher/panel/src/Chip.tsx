import type { ComponentPropsWithRef, ReactNode } from "react";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { ICONS } from "./icons";

// a choice of the message box's line, as chat apps draw a composer's: its mark and its value -- or its mark alone
// (`bare`), its value said on hover or focus (`tip`) -- its drop-down or box a click away (none: it is off). The trigger
// of its drop-down or box, which hands it its handlers, its ref and its state (Radix's Slot: `rest`). What it is
// (`label`) and its value (the children's .val) are drawn or not, but always its name: a screen reader's, the tests'.
export function Chip({
  pop,
  label,
  mark,
  tip,
  bare = false,
  end = false,
  on,
  children,
  ...rest
}: {
  pop: string;
  label: string;
  mark?: ReactNode;
  tip: string;
  bare?: boolean;
  /** at the line's end: its tip drawn from its right edge */
  end?: boolean;
  on: boolean;
  children: ReactNode;
} & ComponentPropsWithRef<"button">) {
  return (
    <button
      type="button"
      className={`nt-chip${bare ? " bare" : ""}${end ? " end" : ""}`}
      data-pop={pop}
      disabled={!on}
      {...rest}
    >
      <span className="lbl">{label}</span>
      {mark}
      {children}
      {on && !bare ? (
        <span className="caret" aria-hidden="true">
          <StrokeIcon d={ICONS.caret} size={12} />
        </span>
      ) : null}
      <Tip text={tip} />
    </button>
  );
}

/** A button's tip, shown as it is hovered or focused: its words drawn, never part of its name. */
export function Tip({ text }: { text: string }) {
  return (
    <span className="tip" aria-hidden="true">
      {text}
    </span>
  );
}
