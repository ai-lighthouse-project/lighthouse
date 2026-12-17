// Under the Chat view's conversation, above what the agent asks: what runs in the background -- a section folded to its
// heading ("● 3 background tasks running"), opened by a click to its tasks, each a row as a command is: its dot, what
// kind it is and what it is for, opened to when it started, its last sign of life and the file it writes to; what it
// left running once its work was done (a server, a preview: `waited_on` false) a section of its own the same way, a
// ring for its mark ("○ 1 left running"), since it is no work the agent waits on -- and the
// actor's artifacts, a section folded to its heading ("3 artifacts") the same way, its list drawn by their own component
// (`artifacts`, `count` of them). Nothing while neither has anything.
import { useState, type ReactNode } from "react";
import { ago, firstLine, plural } from "@lighthouse/ui/format";
import { TASK_KINDS } from "./side/marks";
import { leftRunning, nextUpdate, notification, notificationKinds, type Task } from "./side/Side";
import { useSide } from "./side/store";

export function Below({
  tasks,
  artifacts = null,
  count = 0,
}: {
  tasks: Task[];
  /** the actor's artifacts, as their own component draws them; and how many */
  artifacts?: ReactNode;
  count?: number;
}) {
  if (!tasks.length && !count) return null;
  return (
    <div className="fl-below">
      <Background tasks={tasks} />
      {count ? <Artifacts count={count}>{artifacts}</Artifacts> : null}
    </div>
  );
}

function Artifacts({ count, children }: { count: number; children: ReactNode }) {
  const open = useSide((s) => s.artOpen);
  return (
    <section className={"fl-sec art-sec" + (open ? " open" : "")}>
      <button
        type="button"
        className="fl-h"
        aria-expanded={open ? "true" : "false"}
        title={open ? "Fold the artifacts" : "Show the artifacts"}
        onClick={() => useSide.getState().openArtifacts(!open)}
      >
        <span className="tw" aria-hidden="true">
          {open ? "▼" : "▶"}
        </span>
        <span>{plural(count, "artifact")}</span>
      </button>
      {open ? (
        <div className="fl-scroll" data-keep="files-art">
          {children}
        </div>
      ) : null}
    </section>
  );
}

function Background({ tasks }: { tasks: Task[] }) {
  const bgOpen = useSide((s) => s.bgOpen);
  const leftOpen = useSide((s) => s.leftOpen);
  const [noticeOpen, openNotices] = useState(false);
  const waited = tasks.filter((t) => !notification(t) && !leftRunning(t));
  const left = tasks.filter((t) => !notification(t) && leftRunning(t));
  const notices = tasks.filter(notification);
  return (
    <>
      {waited.length ? (
        <TaskSection
          tasks={waited}
          open={bgOpen}
          what="the background tasks"
          head={`${plural(waited.length, "background task")} running`}
          toggle={(open) => useSide.getState().openBackground(open)}
        />
      ) : null}
      {left.length ? (
        <TaskSection
          tasks={left}
          left
          open={leftOpen}
          what="what it left running"
          head={`${left.length} left running`}
          toggle={(open) => useSide.getState().openLeft(open)}
        />
      ) : null}
      {notices.length ? (
        <TaskSection
          tasks={notices}
          left
          open={noticeOpen}
          what="pending notifications"
          head={plural(notices.length, "pending notification")}
          toggle={openNotices}
          keep="files-notifications"
        />
      ) : null}
    </>
  );
}

/** A section of tasks: those it waits on (its Background dot), or those it left running once its work was done
 * (`left`: a ring, quieter -- up, but no work it waits on). */
function TaskSection({
  tasks,
  left = false,
  open,
  what,
  head: words,
  toggle,
  keep = left ? "files-left" : "files-bg",
}: {
  tasks: Task[];
  keep?: string;
  left?: boolean;
  open: boolean;
  what: string;
  head: string;
  toggle: (open: boolean) => void;
}) {
  const head = (
    <button
      type="button"
      className="fl-h"
      aria-expanded={open ? "true" : "false"}
      title={(open ? "Fold " : "Show ") + what}
      onClick={() => toggle(!open)}
    >
      <span className="tw" aria-hidden="true">
        {open ? "▼" : "▶"}
      </span>
      <span className="mark" aria-hidden="true" />
      <span>{words}</span>
    </button>
  );
  const cls = "fl-sec bg-sec" + (left ? " left-sec" : "");
  if (!open) return <section className={cls}>{head}</section>;
  return (
    <section className={cls + " open"}>
      {head}
      <div className="fl-scroll" data-keep={keep}>
        {tasks.map((t) => (
          <div key={t.id} className="fl-cmd">
            <span className={"g bg" + (left ? " left" : "")}>●</span>
            <details id={`fl-bg-${t.id}`}>
              <summary>
                <span className="kind">{notificationKinds[t.kind] || TASK_KINDS[t.kind] || t.kind}</span>
                {firstLine(t.label || t.id, 140)}
                {nextUpdate(t) ? <span className="fl-bg-meta"> · {nextUpdate(t)}</span> : null}
              </summary>
              <div className="fl-bg-meta">
                {"started "}
                <span data-ago={t.started || ""}>{ago(t.started)}</span>
                {t.active && t.active - (t.started || 0) > 2 && !t.event ? (
                  <span>
                    {" · active "}
                    <span data-ago={t.active}>{ago(t.active)}</span>
                  </span>
                ) : null}
              </div>
              {t.event ? (
                <div className="fl-bg-meta">
                  {"last event "}
                  <span data-ago={t.event_at || ""}>{ago(t.event_at)}</span>
                  {": "}
                  <span>{t.event}</span>
                </div>
              ) : null}
              {t.output ? (
                <div className="fl-bg-meta">
                  {"writes to "}
                  <span className="p">{t.output}</span>
                </div>
              ) : null}
            </details>
          </div>
        ))}
      </div>
    </section>
  );
}
