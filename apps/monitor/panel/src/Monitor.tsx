// THE MONITOR, every actor full screen, from its view-model (model.ts): a column for each group that has actors, folded
// to a strip by its head, and in each a card for each actor -- who it is, its status, what it is doing (what it waits on
// the reader for, its error, what it runs now and its newest calls, what runs in the background, or once done, what it
// said last) and the files its latest turn worked on. A card is drawn again only when what it shows changes (its
// signature), so an actor at work goes on as it was -- its stage, its glyphs -- and each is watched while it is in sight
// (the panel reads what its turn did for those: app.ts).
import { memo, useCallback, type MouseEvent } from "react";
import { ago, compact, lasting, plural } from "@lighthouse/ui/format";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { AtWork } from "@lighthouse/ui/stage/Stage";
import { FILE_KINDS, permissionVerb, TASK_KINDS } from "@lighthouse/ui/words";
import { plainWords, type MonCardRow, type MonColumn, type MonitorModel } from "./model";
import { Face, FOLDER_ICON, SaveIcon } from "./parts";
import { GROUP_CLS, harnessName, titleOf, type Group, type MonCtx } from "./rules";
import type { Actor, Gatherer, MonData } from "./types";

/** What the monitor calls of what is around it (app.ts's: the page, through the panel's `lighthouse`). */
export interface MonitorHost {
  ctx: MonCtx;
  /** "⌘" on a Mac, else "Ctrl": what a click shows an actor beside the one shown with */
  besideKey: string;
  /** a card in sight, watched (its key); and not, once it is gone */
  observe(node: Element): void;
  unobserve(node: Element, key: string): void;
  /** a column folded, or opened */
  foldSection(name: string): void;
  /** a card pressed: the monitor left, its actor shown; right-clicked (or Ctrl+click on a Mac): beside the one shown */
  show(g: Gatherer, a: Actor, ev: MouseEvent): void;
  showBeside(g: Gatherer, a: Actor, ev: MouseEvent): void;
  /** how an actor at work is drawn: "acting" (its stage) or "simple" (the look's, as the page tells it) */
  avatarMode(): string;
}
const taskKind = (k: string | null | undefined): string => TASK_KINDS[k as string] || (k as string);
const fileKind = (kind: string): readonly [string, string] => FILE_KINDS[kind] || [kind, "var(--muted)"];

export function Monitor({ m, host }: { m: MonitorModel; host: MonitorHost }) {
  return (
    <>
      <div className="m-top">
        <h2>{m.head}</h2>
      </div>
      <div className="m-board">
        {m.columns.map((c) => (
          <Column key={c.name} c={c} host={host} />
        ))}
      </div>
    </>
  );
}

/** Each group's mark, as the list marks its actors. */
function GroupMark({ name }: { name: Group }) {
  if (name === "Saved") return <SaveIcon on />;
  return (
    <span className={`status ${GROUP_CLS[name]}`} aria-hidden="true">
      <i />
    </span>
  );
}

function Column({ c, host }: { c: MonColumn; host: MonitorHost }) {
  return (
    <section className={"m-col" + (c.open ? "" : " folded")} aria-label={c.name}>
      <button
        className="m-head"
        type="button"
        aria-expanded={c.open ? "true" : "false"}
        title={c.title}
        onClick={() => host.foldSection(c.name)}
      >
        <span className="caret">▶</span>
        <GroupMark name={c.name} />
        {c.name}
        <span className="n">{c.count}</span>
      </button>
      {c.open ? (
        <div className="m-body">
          {c.rows.map((r) =>
            r.kind === "folder" ? (
              <div key={r.key} className="m-folder">
                <span
                  className="folder-mark"
                  aria-hidden="true"
                  style={r.inFolder ? undefined : { visibility: "hidden" }}
                >
                  <StrokeIcon d={FOLDER_ICON} size={14} />
                </span>
                <span>{r.text}</span>
              </div>
            ) : (
              <Card key={r.key} r={r} host={host} />
            ),
          )}
        </div>
      ) : null}
    </section>
  );
}

/** What the actor is doing, or waits on, in a line: its question, its error, its call under way or its thinking, what
 * runs in the background -- or, done, what it said last. None to say: null. */
interface NowLine {
  kind: string;
  lbl: string;
  text: string | null;
  since: number | null;
  /** the call it runs now (left out of its steps) */
  call?: string;
}
function nowLine(a: Actor, cls: string, d: MonData | null): NowLine | null {
  const line = (kind: string, lbl: string, text: string | null, since: number | null | undefined = null): NowLine => ({
    kind,
    lbl,
    text,
    since: since || null,
  });
  const ask = a.asking;
  if (cls === "asking" && ask)
    return line(
      "ask",
      "Waiting for you:",
      ask.kind === "permission"
        ? `Permission to ${permissionVerb(ask)}: ${ask.said || ask.tool}`
        : ask.kind === "dialog"
          ? `${ask.menu ? "Before it starts" : "In its terminal"}: ${[ask.title, ask.said].filter(Boolean).join(" · ")}`
          : ask.kind === "plan"
            ? "A plan to approve"
            : (ask.questions || [])
                .map((q) => q.question)
                .filter(Boolean)
                .join(" · ") || "A question",
      ask.at,
    );
  if (cls === "error" || cls === "failed")
    return line(
      "err",
      "Error:",
      (a.failing && a.failing.error) ||
        (a.stopped && a.stopped.text) ||
        (cls === "failed" ? "The agent failed to start" : "Stopped on an error"),
      (a.failing || a.stopped || {}).at,
    );
  if (cls === "running") {
    if (a.failing)
      return line(
        "err",
        "Retrying:",
        `${a.failing.error || "the model call failed"} (${plural(a.failing.attempts, "try")})`,
        a.failing.at,
      );
    const n = d && d.now;
    if (n && n.kind === "call") return { ...line("run", "Running:", n.text || "", a.last), call: n.text || undefined };
    return line("run", n && n.kind === "thinking" ? "Thinking…" : "Working…", null, a.last);
  }
  if (cls === "background" && (a.background || []).length)
    return line(
      "bg",
      "In the background:",
      a.background!.map((t) => `${taskKind(t.kind)}: ${t.label || t.id}`).join(" · "),
    );
  if (d && d.said) return line("said", "Said:", plainWords(d.said));
  return null;
}

const STEPPED = ["running", "asking", "error", "background", "building"];

/** A card: drawn again only when what it shows changed (its signature). */
const Card = memo(
  function Card({ r, host }: { r: MonCardRow; host: MonitorHost }) {
    const { g, a, d, key: k } = r,
      [cls, label] = r.status,
      live = cls === "running";
    const seen = useCallback(
      (n: HTMLButtonElement | null) => {
        if (!n) return;
        host.observe(n);
        return () => host.unobserve(n, k);
      },
      [host, k],
    );
    const named = a.name && a.name.text,
      words = a.last_user_message;
    const size = a.real_tokens ?? a.sent_tokens;
    const now = nowLine(a, cls, d);
    // not what the line above says
    const steps =
      d && d.steps && STEPPED.includes(cls)
        ? d.steps.filter((s) => !(s.running && (cls === "asking" || (now && now.call && s.text === now.call))))
        : [];
    const earlier = d && steps.length ? (d.calls || 0) - d.steps!.length : 0;
    const said = d && d.said && !(now && now.kind === "said");
    const kinds = d && d.files ? Object.entries(d.files) : [];
    return (
      <button
        ref={seen}
        className={`m-card ${cls}`}
        type="button"
        aria-current={r.current ? "true" : "false"}
        data-open={r.open ? "true" : undefined}
        data-key={k}
        title={`${harnessName(host.ctx.home, a.harness)} · ${g.name} · ${a.channel}${a.cwd ? "\n" + a.cwd : ""}\nClick to show it · ${host.besideKey}+click to open side by side`}
        onClick={(ev) => host.show(g, a, ev)}
        onContextMenu={(ev) => host.showBeside(g, a, ev)}
      >
        <div className="c-head">
          {live ? (
            <div className="c-pic acting" aria-hidden="true">
              {/* its own stage, apart from Chat's for the same actor (its channel's record) */}
              <AtWork
                info={{ ...a, channel: `monitor ${a.channel}` }}
                work={(d && d.work) || {}}
                mode={host.avatarMode()}
              />
            </div>
          ) : (
            <div className="c-pic">
              <Face home={host.ctx.home} a={a} />
            </div>
          )}
          <div className="c-who">
            {named ? <div className="c-name">{named}</div> : null}
            <div className={"c-asked" + (words ? "" : " none")}>{words || "No message yet"}</div>
            <div className="c-meta">
              <span className={`status ${cls}`}>
                <i aria-hidden="true" />
                {label}
              </span>
              {live && d && d.at ? (
                <span title="This turn so far">
                  {"for "}
                  <span data-lasting={d.at}>{lasting(d.at)}</span>
                </span>
              ) : (
                <span data-ago={a.last || ""}>{ago(a.last)}</span>
              )}
              {size !== null && size !== undefined ? <span>{`${compact(size)} tokens`}</span> : null}
              {r.many ? <span className="gname">{titleOf(g)}</span> : null}
            </div>
          </div>
        </div>
        {now ? (
          <div className={`c-now ${now.kind}`}>
            <span className="lbl">{now.lbl}</span>
            {now.text ? <span className="tx">{now.text}</span> : null}
            {now.since ? (
              <span className="tm" aria-hidden="true" data-ago={now.since}>
                {ago(now.since)}
              </span>
            ) : null}
          </div>
        ) : null}
        {steps.length ? (
          <div className="c-steps">
            {earlier > 0 ? <div className="c-step more">{plural(earlier, "earlier call")}</div> : null}
            {steps.map((s, i) => {
              const [gc, word] = s.error
                ? ["err", "failed"]
                : !s.running
                  ? ["ok", "ran"]
                  : live
                    ? ["run", "running"]
                    : cls === "asking"
                      ? ["run", "waiting"]
                      : ["stop", "stopped"];
              return (
                <div key={i} className="c-step" title={`${word}: ${s.text}`}>
                  <span className={`g ${gc}`} aria-label={word}>
                    ●
                  </span>
                  <span className="t">{s.text}</span>
                </div>
              );
            })}
          </div>
        ) : null}
        {said ? (
          <div className="c-now said">
            <span className="lbl">Said:</span>
            <span className="tx">{plainWords(d!.said)}</span>
          </div>
        ) : null}
        {a.recap && a.recap.text && !live ? (
          <div className="c-recap" title={`Recap, ${ago(a.recap.at)}:\n${a.recap.text}`}>
            <span className="lbl">Recap</span>
            {a.recap.text}
          </div>
        ) : null}
        {d && (kinds.length || d.calls) ? (
          <div className="c-foot">
            {kinds.map(([kind, n]) => (
              <span key={kind} className="fk">
                <i style={{ background: fileKind(kind)[1] }} />
                {`${n} ${fileKind(kind)[0]}`}
              </span>
            ))}
            {d.calls ? <span>{plural(d.calls, "call")}</span> : null}
            {d.turns && d.turns > 1 ? <span>{`turn ${d.turns}`}</span> : null}
          </div>
        ) : null}
        {!d && !r.read ? (
          <div className="c-wait" aria-hidden="true">
            …
          </div>
        ) : null}
      </button>
    );
  },
  (p, n) => p.r.sig === n.r.sig && p.host === n.host,
);
