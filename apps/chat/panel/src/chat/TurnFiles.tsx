// A turn's files and commands (files.py's `files`, fetched for the turn on demand: files.ts): its files in a panel at the
// left of the conversation, as one tree, once a click on its message shows them -- the kinds of file switched in their
// legend, a file clicked opening it beside the conversation; its commands among its messages, each a
// line saying how it went (the switch "Commands" on top of the conversation), opened to the files it touched, its call
// and its output. The latest turn's are the files feed's own (fetched again as the turns move on); an earlier turn's
// fetched once, when first shown: it is over.
import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { brief, firstLine, full, plural } from "@lighthouse/ui/format";
import { StrokeIcon } from "@lighthouse/ui/Icon";
import { useChat } from "./context";
import { previewRows } from "@lighthouse/ui/chat-style";
import { useChatStyle } from "./style";
import { cmdKind } from "./shown";
import {
  fetchFileList,
  fileListKey,
  filesClient,
  filesKey,
  filesSeq,
  keptFiles,
  loadFiles,
  wantLine,
  wantWhole,
  type FilesOf,
} from "./files";
import { CallLabel, CallView } from "./side/CallView";
import { addChanged, Changed, FILE_KINDS, GitMark, KindMark } from "./side/marks";
import { shownFiles } from "./side/Side";
import { useSideOf } from "./side/store";
import { Tree } from "./side/Tree";
import { foldsOf } from "./store";
import type { CallRun, ChatFeed, Command, FilesData, Reply, TurnFile } from "./types";
import { turnsOf } from "./view";

/** Which files are turn `n`'s: the latest's the files feed's (`turn` null), an earlier one's by its number and row. */
export function filesOfTurn(feed: Pick<ChatFeed, "key" | "gatherer" | "cwd" | "view" | "data">, n: number): FilesOf {
  const turns = turnsOf(feed as ChatFeed),
    latest = n >= turns.length - 1;
  return {
    gatherer: feed.gatherer,
    channel: feed.key.slice(feed.gatherer.length + 1),
    turn: latest ? null : n,
    row: latest ? null : (turns[n]?.row_id ?? null),
    cwd: feed.cwd,
  };
}

/** Turn `n`'s files and commands, as kept -- the latest's, the page's until they are (as ChatMain.tsx's useFiles) --
 * fetched once `on` if none are (drawn again as they come); and whether that fetch failed. */
export function useTurnFiles(feed: ChatFeed, n: number | null, on: boolean): { d: FilesData | null; failed: boolean } {
  const which = n === null ? null : filesOfTurn(feed, n);
  const id = which ? filesKey(which) : (["files", "none"] as const);
  const d =
    useQuery<FilesData | null>(
      {
        queryKey: id,
        queryFn: () => (which ? (keptFiles(which) ?? null) : null),
        enabled: false, // fetched below, as files.ts's loadFiles says: this reads what it kept
      },
      filesClient,
    ).data ?? null;
  const page = which && which.turn === null && feed.picked === null ? feed.data : null;
  const loaded = d ?? page;
  const row = n === null ? null : (turnsOf(feed)[n]?.row_id ?? null);
  // The same turn moves from the "latest" query to its numbered query. Keep the last data shown for that row while
  // the numbered query fetches, without mistaking another turn at the same index (after Esc) for it.
  const [previous, setPrevious] = useState<{ actor: string; cwd: string; row: number; d: FilesData } | null>(null);
  if (which?.turn === null && row !== null && loaded && loaded.turn === n && previous?.d !== loaded)
    setPrevious({ actor: feed.key, cwd: feed.cwd, row, d: loaded });
  const carried =
    which?.turn != null &&
    previous?.actor === feed.key &&
    previous.cwd === feed.cwd &&
    previous.row === row &&
    previous.d.turn === n
      ? previous.d
      : null;
  const [failed, setFailed] = useState<string | null>(null);
  const key = id.join("\u0000");
  useEffect(() => {
    if (!on || !which || keptFiles(which) || page) return;
    let gone = false;
    loadFiles(which).then(
      () => (gone ? undefined : setFailed(null)),
      () => (gone ? undefined : setFailed(key)),
    );
    return () => {
      gone = true;
    };
    // (`which` is made anew each draw: its key says when it is another)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on, key, !page]);
  return { d: loaded ?? carried, failed: failed === key };
}

/** Turn `n`'s files (without their lines), which the head of its files and commands leaves out: fetched once `on` and
 * its head (`d`) has come -- the latest turn's again as its head is -- the list before kept shown meanwhile; and whether
 * that fetch failed. Files data that hold them (every part asked for) give them at once. */
export function useFileList(
  feed: ChatFeed,
  n: number | null,
  on: boolean,
  d: FilesData | null,
): { files: TurnFile[] | null; failed: boolean } {
  const which = n === null ? null : filesOfTurn(feed, n);
  const key = which ? fileListKey(which, filesSeq(d)) : (["files", "none", "list"] as const);
  const turnKey = JSON.stringify(key.slice(0, -1));
  const q = useQuery<TurnFile[]>(
    {
      queryKey: key,
      queryFn: () => fetchFileList(which!),
      enabled: on && !!which && !!d && !d.files,
      // (the latest turn's, as its head is fetched again: the list it had, until the new one comes)
      placeholderData: (prev, was) => (was && JSON.stringify(was.queryKey.slice(0, -1)) === turnKey ? prev : undefined),
    },
    filesClient,
  );
  return { files: d?.files ?? q.data ?? null, failed: q.isError };
}

/** A turn's files, in the panel at the left of the conversation (once a click on its message shows them): their count,
 * the files in temporary folders shown or not, a button closing the panel; the session's directory; the files as one
 * tree, one clicked opened beside the conversation (again: closed); under them the kinds of file switched on and off,
 * and git's. No bar is left when it closes. */
export function TurnFiles({
  n,
  d,
  list,
  failed,
  live,
}: {
  n: number;
  d: FilesData | null;
  /** its files (useFileList): null until they come */
  list: TurnFile[] | null;
  failed: boolean;
  live: boolean;
}) {
  const { feed, folds, host } = useChat();
  const side = useSideOf(feed.key);
  const { hiddenKinds, showTmp, showGit, switchKind, setTmp, setGit } = side;
  const close = (
    <button
      type="button"
      className="fold"
      title="Close this turn's files"
      aria-label="Close this turn's files"
      onClick={() => foldsOf(feed.key).getState().showFiles(n, false)}
    >
      <StrokeIcon d={host.icons.x} size={14} />
    </button>
  );
  if (!d || !list)
    return (
      <div className="fl-side" data-turn={n}>
        <section className="fl-sec files-sec">
          <div className="fl-h">
            <span>Files</span>
            {close}
          </div>
          <div className="fv-note">{failed ? "Couldn't load this turn's files." : "Loading files…"}</div>
        </section>
      </div>
    );
  const cwd = (feed.info.cwd || "").replace(/\/$/, ""),
    home = (d.home || "").replace(/\/$/, "");
  const { files, kindHidden, gitHidden, tmpFiles, gitFiles } = shownFiles(list, hiddenKinds, showTmp, showGit);
  const sel = folds.sel && folds.sel.n === n ? (files.find((f) => f.path === folds.sel!.path) ?? null) : null;
  const pick = (path: string | null) =>
    foldsOf(feed.key)
      .getState()
      .pick(path === null ? null : { n, path });
  return (
    <div className="fl-side" data-turn={n}>
      <section className="fl-sec files-sec">
        <div className="fl-h">
          <span>{files.length ? plural(files.length, "file") : "No files"}</span>
          {tmpFiles ? (
            <label className="tmp" title="Show files in temporary folders (/tmp, $TMPDIR)">
              <input type="checkbox" checked={showTmp} onChange={(ev) => setTmp(ev.currentTarget.checked)} />
              {`tmp (${tmpFiles})`}
            </label>
          ) : null}
          {close}
        </div>
        {cwd ? (
          <div className="fl-wd" title={cwd}>
            <span>Working directory</span>
            <span className="p">
              {home && (cwd === home || cwd.startsWith(home + "/")) ? "~" + cwd.slice(home.length) : cwd}
            </span>
          </div>
        ) : null}
        <div className="fl-scroll" data-keep={`files-tree-${n}`}>
          {files.length ? (
            <Tree
              files={files}
              cwd={cwd}
              home={home}
              sel={sel}
              showGit={showGit}
              folded={folds.dirs}
              harnesses={feed.home?.harness_info || {}}
              pick={pick}
              fold={(p) => foldsOf(feed.key).getState().foldDir(p)}
            />
          ) : (
            <div className="fv-note">
              {kindHidden
                ? `Only ${plural(kindHidden, "file")} of the kinds turned off below.`
                : gitHidden
                  ? `Only ${plural(gitHidden, "file")} git changed.`
                  : tmpFiles
                    ? `Only ${plural(tmpFiles, "file")} in temporary folders.`
                    : live
                      ? "No files yet in this turn."
                      : "The agent touched no files in this turn."}
            </div>
          )}
        </div>
        {/* the kinds' switches, for files to switch: none for a turn that touched none */}
        {list.length ? (
          <div className="fl-legend fl-kinds">
            {Object.entries(FILE_KINDS).map(([k, [name]]) => {
              const on = !hiddenKinds.has(k);
              return (
                <button
                  key={k}
                  type="button"
                  className={"kind" + (on ? "" : " off")}
                  aria-pressed={on ? "true" : "false"}
                  title={`${on ? "Hide" : "Show"} ${name} files`}
                  onClick={() => switchKind(k)}
                >
                  <KindMark kind={k} size={12} title="" />
                  {name}
                </button>
              );
            })}
            {gitFiles ? (
              <button
                type="button"
                className={"kind" + (showGit ? "" : " off")}
                aria-pressed={showGit ? "true" : "false"}
                title={`${showGit ? "Hide" : "Show"} ${plural(gitFiles, "file")} changed by git (pulls, merges, checkouts)`}
                onClick={() => setGit(!showGit)}
              >
                <KindMark kind="git" size={12} title="" />
                {`by git (${full(gitFiles)})`}
              </button>
            ) : null}
          </div>
        ) : null}
      </section>
    </div>
  );
}

/** A turn's files button, at its message's right (shown while the pointer is on the message, or its files are open):
 * the lines its files gained and lost, each number short ("21k": brief) -- the files' mark alone where none changed,
 * or before they are fetched; in its title, in full, the files of each kind (a file of two kinds counted in both; the
 * kinds switched off, temporary folders' and git's left out, as the panel has them) and the lines. A click opens the
 * turn's files in the panel at the left, or closes it. */
export function FilesButton({ list, on, open }: { list: TurnFile[] | null; on: boolean; open: () => void }) {
  const { feed, host } = useChat();
  const { hiddenKinds, showTmp, showGit } = useSideOf(feed.key);
  const files = list ? shownFiles(list, hiddenKinds, showTmp, showGit).files : null;
  const kinds = Object.entries(FILE_KINDS)
    .map(([k, [name]]) => [files ? files.filter((f) => f.kinds.includes(k)).length : 0, k, name] as const)
    .filter(([c]) => c);
  const changed = files ? addChanged(files.map((f) => f.changed)) : null;
  const said = !files
    ? "This turn's files"
    : files.length
      ? plural(files.length, "file") +
        (kinds.length ? ": " + kinds.map(([c, , w]) => `${full(c)} ${w}`).join(", ") : "") +
        (changed ? `; ${plural(changed[0], "line")} added, ${full(changed[1])} removed` : "")
      : "No files in this turn";
  const tip = `${said}. ${on ? "Close them" : "Show them at the left"}`;
  return (
    <button
      type="button"
      className="fl-files-btn"
      aria-pressed={on ? "true" : "false"}
      title={tip}
      aria-label={tip}
      onClick={open}
    >
      {changed && (changed[0] || changed[1]) ? (
        <>
          <span className="chg-a">{`+${brief(changed[0])}`}</span>
          <span className="chg-r">{`−${brief(changed[1])}`}</span>
        </>
      ) : (
        <StrokeIcon d={host.icons.page} size={13} />
      )}
    </button>
  );
}

/** Which lighthouse_exec program a command is of (the agent layer's calls.py `opened`): its row's line, how many calls it
 * made, whether it failed -- and, its first command whole, its code and what it printed. */
export type Program = NonNullable<Command["program"]>;

/** A step of a turn, in the order it came: one of its replies (by its index among them), one of its commands, or a
 * lighthouse_exec program -- its row, and under it its commands (`cs`), each by its place among all of them; `first`, its
 * first command's place (`head`: that command, as fetched -- whole, its code and what it printed). */
export type Step =
  | { r: Reply; i: number }
  | { c: Command; ci: number }
  | { g: Program; first: number; head: Command | undefined; cs: { c: Command; ci: number }[] };

/** Only contiguous completed reads and searches share an exploration row. */
export function explorationOf(step: Step | undefined): step is Extract<Step, { c: Command }> {
  if (!step || !("c" in step) || step.c.running || step.c.error) return false;
  const kind = cmdKind(step.c);
  return kind === "read" || kind === "search";
}

export function ExplorationSteps({ steps, draw }: { steps: Step[]; draw: (step: Step) => ReactNode }) {
  const reads = steps.filter((step) => explorationOf(step) && cmdKind(step.c) === "read").length;
  const searches = steps.length - reads;
  const labels = [
    reads ? plural(reads, "read") : "",
    searches ? `${searches} ${searches === 1 ? "search" : "searches"}` : "",
  ];
  return (
    <details className="fl-explored">
      <summary>Explored · {labels.filter(Boolean).join(", ")}</summary>
      <div>{steps.map(draw)}</div>
    </details>
  );
}

/** A turn's latest call as its view has it (Reply.tsx's useLastCall), one of its commands: drawn among them before they
 * are fetched with it. */
export const commandOf = (c: CallRun): Command => ({
  text: c.text,
  call: c.call,
  running: c.running,
  error: c.error,
  output: c.output,
  exit: c.exit ?? null,
  took: c.took ?? null,
  files: [],
});

/** A turn's replies shown, among its commands: each reply after as many commands as its `after` says, the commands
 * after the last reply at the end -- those `keep` says (the kinds shown), each by its place among all of them; a
 * lighthouse_exec program's together, under its row (a step of its own). `cmds` null: no commands among them. */
export function stepsOf(
  replies: [Reply, number][],
  cmds: readonly Command[] | null,
  keep: (c: Command) => boolean = () => true,
): Step[] {
  const out: Step[] = [];
  const programs = new Map<number, Extract<Step, { g: Program }>>();
  let ci = 0;
  const put = (c: Command, at: number) => {
    const p = c.program;
    if (!p) return void out.push({ c, ci: at });
    const first = at - p.n;
    const group = programs.get(first);
    if (group) group.cs.push({ c, ci: at });
    else {
      const step = { g: p, first, head: cmds![first], cs: [{ c, ci: at }] };
      programs.set(first, step);
      out.push(step);
    }
  };
  const upTo = (n: number) => {
    for (; ci < n; ci++) if (keep(cmds![ci])) put(cmds![ci], ci);
  };
  for (const [r, i] of replies) {
    if (cmds) upTo(Math.min(typeof r.after === "number" ? r.after : ci, cmds.length));
    out.push({ r, i });
  }
  if (cmds) upTo(cmds.length);
  return out;
}

/** A command among a turn's messages: how it went and what it was, as the turn's latest call is drawn (Reply.tsx's
 * LastCall); opened, the files it touched (a click opens one beside the conversation), its call and its output. */
export function CommandStep({
  c,
  ci,
  n,
  running,
  which,
}: {
  c: Command;
  ci: number;
  n: number;
  running: boolean;
  /** whose turn's commands they are: where what the list left out of it is fetched (files.ts's wantLine, wantWhole) */
  which?: FilesOf | null;
}) {
  const { feed } = useChat();
  const { showGit } = useSideOf(feed.key);
  const style = useChatStyle((s) => s.style);
  const previewSize = style.outputPreview;
  const preview = previewRows(c.output, previewSize);
  const whichKey = which ? filesKey(which).join("\u0000") : "";
  // drawn with its kind alone: its line fetched (with the others drawn at the same moment)
  useEffect(() => {
    if (which && c.have === "kind") wantLine(which, ci);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [whichKey, ci, c.have]);
  const kind = cmdKind(c);
  const edited = style.layout === "transcript" && kind === "edit";
  const [cls, word] = c.error
    ? ["err", "Failed:"]
    : c.running && running
      ? ["run", "Running:"]
      : ["ok", edited ? "Edited:" : "Ran:"];
  // the files it touched -- those only git changed as it ran, when shown
  const touched = (c.files || []).filter((f) => showGit || (c.did || {})[f] || !(c.git || {})[f]);
  const cwd = (feed.info.cwd || "").replace(/\/$/, "");
  const rel = (p: string) => (cwd && p.startsWith(cwd + "/") ? p.slice(cwd.length + 1) : p);
  return (
    <details
      className="fl-reply call fl-step"
      id={`fl-cmd-${n}-${ci}`}
      onToggle={(ev) => {
        // opened with its line alone: the rest of it -- its call, its output, its files -- fetched
        if (ev.currentTarget.open && c.have && which) void wantWhole(which, ci);
      }}
    >
      <summary title="Show or fold">
        <span className={"dot " + (c.have === "kind" ? "" : cls)}>●</span>
        {c.have === "kind" ? (
          // (its line on its way: openable all the same, its whole fetched)
          <span className="first fl-loading">…</span>
        ) : (
          <>
            <span className={"lbl " + cls}>{word}</span>
            <span className="first">
              <CallLabel c={c} n={200} />
            </span>
          </>
        )}
        <Changed ch={c.changed} />
        {preview ? <span className="fl-tool-preview">{preview}</span> : null}
      </summary>
      {touched.length ? (
        <div className="fl-cmd-files">
          {touched.map((f) => (
            <button key={f} type="button" title={f} onClick={() => foldsOf(feed.key).getState().pick({ n, path: f })}>
              {((c.did || {})[f] || []).map((k, j) => (
                <KindMark key={j} kind={k} size={11} />
              ))}
              {showGit && (c.git || {})[f] ? <GitMark kinds={c.git![f]} size={11} /> : null}
              {rel(f).split("/").pop()}
            </button>
          ))}
        </div>
      ) : null}
      {c.have ? <div className="fv-note">Loading…</div> : <CallView call={c.call} ran={c} />}
    </details>
  );
}

/** A lighthouse_exec program among a turn's messages: a row of its own -- how it went, its line (the description the agent
 * gave it), how many calls it made -- opened, its code and what it printed (its first command's, fetched whole as it
 * opens); under it its calls, each a command as any other (a lighthouse.say among them, in its place). */
export function ProgramStep({
  g,
  first,
  head,
  cs,
  n,
  running,
  which,
}: {
  g: Program;
  first: number;
  head: Command | undefined;
  cs: { c: Command; ci: number }[];
  n: number;
  running: boolean;
  which?: FilesOf | null;
}) {
  const [cls, word] = g.error
    ? ["err", "Failed:"]
    : running && (g.running || cs.some((x) => x.c.running))
      ? ["run", "Running:"]
      : ["ok", "Ran:"];
  const whole = head && !head.have ? head.program : undefined;
  const [expanded, setExpanded] = useState(false);
  const whichKey = which ? filesKey(which).join("\u0000") : "";
  useEffect(() => {
    if (expanded && !whole && which) void wantWhole(which, first);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded, whole, whichKey, first]);
  return (
    <div className="fl-prog" id={`fl-prog-${n}-${first}`}>
      <details className="fl-reply call fl-step fl-prog-row" onToggle={(ev) => setExpanded(ev.currentTarget.open)}>
        <summary title="Show or fold">
          <span className={"dot " + cls}>●</span>
          <span className={"lbl " + cls}>{word}</span>
          <span className="first">{firstLine(g.text, 200)}</span>
          <span className="fl-prog-n">{plural(g.of, "call")}</span>
        </summary>
        {whole ? (
          <CallView
            call={{ name: "lighthouse_exec", view: { shape: "script", code: whole.code ?? "", lang: "python" } }}
            ran={{ output: whole.output ?? undefined, error: g.error }}
          />
        ) : (
          <div className="fv-note">Loading…</div>
        )}
      </details>
      <div className="fl-prog-calls">
        {g.of > 0 &&
          cs.map((x) => <CommandStep key={`c${x.ci}`} c={x.c} ci={x.ci} n={n} running={running} which={which} />)}
      </div>
    </div>
  );
}
