// A TASK'S STRIP -- the head of its card -- as React draws it (step 12, phase 6), into the strip work.ts places over
// the task's panels (tasks.ts's drawStrip: a mount of the page's root in it): a grip, its faces, its name and what is in
// it; its tabs, if it has two or more, as a switch -- each pressed to be shown, double-clicked to be named in place,
// closed by its × -- a "+" for another tab, and the task's × (closed here). Each tab drawn by its id: the same element
// as the strip is drawn again (work.ts reads where each is, for a panel dropped on its name).
import { Html } from "../../core/ui/PageNode";
import { GlyphIcon } from "@lighthouse/ui/Icon";
import { useLayoutEffect, useRef, useState } from "react";
import type { StripHead, StripHooks, TaskTab } from "./tasks";

export function TaskStrip({
  head,
  tabs,
  hooks,
}: {
  head: StripHead;
  tabs: { tabs: TaskTab[]; shown: string } | null;
  hooks: StripHooks;
}) {
  const [naming, setNaming] = useState<string | null>(null);
  return (
    <>
      <span className="lay-grip" aria-hidden="true">
        ⋮⋮
      </span>
      {head.faces.length ? (
        <span className="lay-faces" aria-hidden="true">
          {head.faces.map((f, i) => (
            <Html key={i} node={f} />
          ))}
        </span>
      ) : null}
      <span className="lay-sname">{head.name}</span>
      {head.about ? <span className="lay-sabout">{head.about}</span> : null}
      <span className="lay-sright">
        {tabs ? (
          <span className="lay-ttabs" role="tablist" aria-label={`${head.name} tabs`}>
            {tabs.tabs.map((t) => (
              <span
                key={t.id}
                className="lay-ttab"
                data-tab={t.id}
                role="tab"
                aria-selected={t.id === tabs.shown ? "true" : "false"}
                title={`${t.name} · double-click to rename · drop a panel here to move it (⌥ to copy)`}
                onClick={(ev) => {
                  ev.stopPropagation();
                  hooks.show(t.id);
                }}
                onDoubleClick={(ev) => {
                  ev.stopPropagation();
                  setNaming(t.id);
                }}
              >
                {naming === t.id ? (
                  <NameBox
                    was={t.name}
                    done={(name) => {
                      setNaming(null);
                      if (name !== null && name.trim()) hooks.rename(t.id, name);
                    }}
                  />
                ) : (
                  <span className="">{t.name}</span>
                )}
                <button
                  type="button"
                  className="lay-tclose"
                  title={`Close ${t.name} (panels stay in the task)`}
                  aria-label={`Close ${t.name} (panels stay in the task)`}
                  onClick={(ev) => {
                    ev.stopPropagation();
                    hooks.close(t.id);
                  }}
                >
                  <GlyphIcon name="x" size={12} />
                </button>
              </span>
            ))}
          </span>
        ) : null}
        {hooks.add ? (
          <button
            type="button"
            className="lay-tadd"
            title="New tab for this task"
            aria-label="New tab for this task"
            onClick={(ev) => {
              ev.stopPropagation();
              hooks.add!();
            }}
          >
            <GlyphIcon name="plus" size={16} />
          </button>
        ) : null}
        {hooks.closeTask ? (
          <button
            type="button"
            className="lay-sclose"
            title={`Close ${head.name} here (agents keep running)`}
            aria-label={`Close ${head.name} here (agents keep running)`}
            onClick={(ev) => {
              ev.stopPropagation();
              hooks.closeTask!();
            }}
          >
            <GlyphIcon name="x" size={16} />
          </button>
        ) : null}
      </span>
    </>
  );
}

/** A tab's name typed in place: Enter or leaving the box keeps it, Esc leaves it as it was. */
function NameBox({ was, done }: { was: string; done: (name: string | null) => void }) {
  const box = useRef<HTMLInputElement>(null);
  const over = useRef(false);
  useLayoutEffect(() => {
    box.current?.focus();
    box.current?.select();
  }, []);
  const stop = (keep: boolean) => {
    if (over.current) return;
    over.current = true;
    done(keep ? (box.current?.value ?? "") : null);
  };
  return (
    <input
      ref={box}
      className="lay-naming"
      defaultValue={was}
      onKeyDown={(ev) => {
        ev.stopPropagation();
        if (ev.key === "Enter") stop(true);
        else if (ev.key === "Escape") stop(false);
      }}
      onBlur={() => stop(true)}
      onClick={(ev) => ev.stopPropagation()}
    />
  );
}
