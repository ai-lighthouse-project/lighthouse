import * as Popover from "@radix-ui/react-popover";
import { useState, type ReactNode } from "react";
import { LOCAL } from "@lighthouse/ui/home/executors";
import type { InstanceOffered } from "@lighthouse/ui/home/instances";
import { openApp } from "./actions";
import type { AppFound } from "./store";

export function FilesPicker({
  app,
  machines,
  cwd,
  disabled,
  title,
  children,
}: {
  app: AppFound;
  machines: InstanceOffered[];
  cwd: string;
  disabled: boolean;
  title: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [machine, setMachine] = useState(LOCAL);
  const [folder, setFolder] = useState(cwd);
  return (
    <Popover.Root
      open={open}
      onOpenChange={(shown) => {
        if (shown) {
          setMachine(LOCAL);
          setFolder(cwd);
        }
        setOpen(shown);
      }}
    >
      <Popover.Trigger asChild>
        <button type="button" className="nt-app" disabled={disabled} title={title || "Choose a machine and folder"}>
          <span className="nt-ico">{children}</span>
          <span className="nm">{app.label}</span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="pop-box" align="start" sideOffset={4} aria-label="Open Files">
          <form
            className="start-box"
            onSubmit={(event) => {
              event.preventDefault();
              if (!folder.trim() || !machines.some((choice) => choice.name === machine && !choice.trouble)) return;
              setOpen(false);
              void openApp(app, { machine, folder: folder.trim() });
            }}
          >
            <label>
              Machine
              <select
                value={machine}
                onChange={(event) => {
                  const next = event.target.value;
                  setMachine(next);
                  setFolder(next === LOCAL ? cwd : "~");
                }}
              >
                {machines.map((choice) => (
                  <option key={choice.name} value={choice.name} disabled={!!choice.trouble}>
                    {choice.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Folder
              <input value={folder} required spellCheck={false} onChange={(event) => setFolder(event.target.value)} />
            </label>
            <div className="on">
              <button type="submit" className="go">
                Open Files
              </button>
            </div>
          </form>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
