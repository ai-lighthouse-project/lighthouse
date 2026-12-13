import { useId, useState } from "react";
import { useMachines } from "./store";

export function useClientGroups(canSelect: boolean, existing?: string[]) {
  const groups = useMachines((s) => s.groups);
  const radioName = useId();
  const [mode, setMode] = useState<"all" | "selected" | null>(null);
  const [checked, setChecked] = useState<string[]>([]);
  const choices = groups.filter((group) => !existing?.includes(group.name));
  const selected = choices.filter((group) => checked.includes(group.name)).map((group) => group.name);
  const selecting = !!existing || mode === "selected";
  const ready = (!existing && mode === "all") || (selecting && canSelect && selected.length > 0);

  return {
    ready,
    selected: selecting ? selected : null,
    available: choices.length > 0,
    field: (
      <fieldset className="mc-client-groups">
        <legend>{existing ? "Additional groups to share" : "Groups to share"}</legend>
        {!existing && (
          <div className="mc-client-group-modes">
            <label>
              <input type="radio" name={radioName} checked={mode === "all"} onChange={() => setMode("all")} />
              All groups
            </label>
            <label>
              <input type="radio" name={radioName} checked={mode === "selected"} onChange={() => setMode("selected")} />
              Selected groups
            </label>
          </div>
        )}
        {selecting &&
          (canSelect ? (
            choices.length ? (
              <div className="mc-client-group-list" role="group" aria-label="Choose groups to share">
                {choices.map(({ name, title }) => (
                  <label key={name}>
                    <input
                      type="checkbox"
                      checked={checked.includes(name)}
                      onChange={(e) => {
                        const on = e.currentTarget.checked;
                        setChecked((old) => (on ? [...old, name] : old.filter((picked) => picked !== name)));
                      }}
                    />
                    {title || name}
                  </label>
                ))}
              </div>
            ) : (
              <p className="mc-quiet">No groups are available to share.</p>
            )
          ) : (
            <p className="mc-quiet">
              To share selected groups, create the client from Settings on a split data server.
            </p>
          ))}
      </fieldset>
    ),
  };
}
