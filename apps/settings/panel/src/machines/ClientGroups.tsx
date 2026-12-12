import { useId, useState } from "react";
import { useMachines } from "./store";

export function useClientGroups(canSelect: boolean) {
  const groups = useMachines((s) => s.groups);
  const radioName = useId();
  const [mode, setMode] = useState<"all" | "selected" | null>(null);
  const [checked, setChecked] = useState<string[]>([]);
  const selected = groups.filter((group) => checked.includes(group.name)).map((group) => group.name);
  const ready = mode === "all" || (mode === "selected" && canSelect && selected.length > 0);

  return {
    ready,
    selected: mode === "selected" ? selected : null,
    field: (
      <fieldset className="mc-client-groups">
        <legend>Groups to share</legend>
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
        {mode === "selected" &&
          (canSelect ? (
            groups.length ? (
              <div className="mc-client-group-list" role="group" aria-label="Choose groups to share">
                {groups.map(({ name, title }) => (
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
