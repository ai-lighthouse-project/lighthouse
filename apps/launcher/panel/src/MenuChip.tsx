import * as Menu from "@radix-ui/react-dropdown-menu";
import { useState, type ReactNode } from "react";
import { Chip } from "./Chip";

export interface Item {
  mark: ReactNode;
  text: string;
  note?: string;
  depth?: number;
  disabled?: boolean;
  run: () => void;
}
/** A chip with its drop-down: the page's (a heading, each choice its mark, its name, a note under it). */
export function MenuChip(props: {
  onClose: () => void;
  pop: string;
  label: string;
  mark?: ReactNode;
  tip: string;
  bare?: boolean;
  end?: boolean;
  head: string;
  items: Item[];
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const on = props.items.length > 0;
  return (
    <Menu.Root modal={false} open={open} onOpenChange={setOpen}>
      <Menu.Trigger asChild disabled={!on}>
        <Chip
          pop={props.pop}
          label={props.label}
          mark={props.mark}
          tip={props.tip}
          bare={props.bare}
          end={props.end}
          on={on}
        >
          {props.children}
        </Chip>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content
          className="br-menu row-menu nt-menu"
          aria-label={props.head}
          side="bottom"
          align="start"
          sideOffset={4}
          collisionPadding={8}
          onCloseAutoFocus={(ev) => {
            ev.preventDefault();
            props.onClose();
          }}
        >
          <div className="hd">{props.head}</div>
          {props.items.map((it, i) => (
            <Menu.Item key={`${i}:${it.text}`} asChild disabled={it.disabled} onSelect={() => it.run()}>
              <button type="button" style={it.depth ? { paddingLeft: `${10 + it.depth * 14}px` } : undefined}>
                {it.mark}
                <span className="nm">{it.text}</span>
                {it.note ? <span className="at">{it.note}</span> : null}
              </button>
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}
