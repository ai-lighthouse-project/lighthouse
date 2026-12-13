// (1.4) "⋯" in the pane's head (Controls.tsx) or its files bar (side/PaneActs.tsx): what apps offer in the pane's menu
// -- the contribution point actor.pane, which Chat draws (frame/offered.ts) -- each the app's command, run by its app,
// given the actor alone; none offered, no button.
import * as Menu from "@radix-ui/react-dropdown-menu";
import { useState } from "react";
import { Html } from "../core/ui/PageNode";
import type { Offered } from "./link";

export interface PaneMenuProps {
  items: Offered[];
  /** a contribution's icon, by its name (none: a blank of its size) */
  icon(name: string, size?: number): SVGSVGElement | null;
  /** the button's own icon */
  more: React.ReactNode;
  /** the button's class: the head's or the files bar's */
  className: string;
}

export function PaneMenu({ items, icon, more, className }: PaneMenuProps) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  return (
    <Menu.Root modal={false} open={open} onOpenChange={setOpen}>
      <Menu.Trigger asChild>
        <button className={`${className} pane-more`} type="button" title="Apps' commands" aria-label="Apps' commands">
          {more}
        </button>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          className="br-menu row-menu pane-menu"
          aria-label="Apps' commands for this agent"
          side="bottom"
          align="end"
          sideOffset={4}
          collisionPadding={8}
          style={{ position: "relative" }}
        >
          {items.map((it) => {
            const svg = icon(it.icon, 16);
            return (
              <Menu.Item key={`${it.app} ${it.command}`} asChild onSelect={() => void it.run()}>
                <button type="button" data-app={it.app} data-command={it.command}>
                  {svg ? <Html node={svg} /> : <span className="none" aria-hidden="true" />}
                  <span className="nm">{it.title}</span>
                  <span className="at">{it.label}</span>
                </button>
              </Menu.Item>
            );
          })}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
