// The Chat view's frame, for the actor given (its key, the feed's): the conversation -- the bar of what it shows in the
// pane's head (Tools.tsx, Controls.tsx), on top of it only while a panel above the panes hides the head -- under it what
// runs in the background and what the agent made for the user to look at (Below.tsx, the session's artifacts drawn by
// artifacts/ArtifactList.tsx); a turn's files at its left once its message's files
// button shows them (TurnFiles.tsx: nothing there until then, nothing once closed), a file picked between them
// (side/FileView.tsx), over the conversation in a narrow pane; before the first turn is stored, the actor waving hello;
// before the stream's view of the conversation has come (the page paused: its files, the turns then theirs), "Loading…"
// -- not waiting for its files once the view is there (step 36: their first fetch took 1-1.7 s more), what of the
// conversation is drawn from them filling in as they come, never moving its text (Turn.tsx). What the agent waits on the user
// for, or the call it stopped on, under the conversation (asking/). It draws again by itself when what it shows
// changes -- the stream's view of the conversation (data.ts), the turn's files (files.ts), a fold, a file picked -- and as
// the page draws, with what the page hands it (its feed). A frame kept drawn while another actor's is on the page stays
// as it was: the turn list's state (store.ts) is that one's now.
import { lighthouse } from "../core/features";
import { parse as parseKey } from "../core/model/keys";
import { useQuery } from "@tanstack/react-query";
import { memo, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Cards } from "./asking/Cards";
import { ArtifactList } from "./artifacts/ArtifactList";
import { Below } from "./Below";
import { ChatContext, useChat, type Chat } from "./context";
import { useActorChat } from "./actors";
import { useChatData } from "./data";
import { escOver, INTERRUPTING_MS, interruptOver, isInterrupting } from "./esc";
import { feedOf } from "./feed";
import { filesClient, filesKey, knownHome, type FilesOf } from "./files";
import { Pending } from "./Pending";
import { drawn as pulled } from "./pull";
import { Paths } from "./side/CallView";
import { FileView } from "./side/FileView";
import { PaneActs } from "./side/PaneActs";
import { gitOnly, type Task } from "./side/Side";
import { NARROW_SIDE, useSideOf, useSide, type SideOf } from "./side/store";
import { foldsOf, useFoldsOf, useOnPage } from "./store";
import { Talk } from "./Talk";
import { Tools } from "./Tools";
import { filesOfTurn, TurnFiles, useFileList, useTurnFiles } from "./TurnFiles";
import type { ChatFeed, FilesData } from "./types";
import { currentOf, turnsOf } from "./view";

/** The pane this frame is in, as wide as the panel's room: less the Details panel when it is open beside the
 * conversation (chat.css's .drawer: 55%, at most 760px, in a pane over 930px; narrower, it lies over it). Too narrow
 * for a file beside the conversation, a file picked opens over it. */
function useNarrow(key: string, frame: Element, details: boolean, onPage: boolean) {
  useLayoutEffect(() => {
    if (!onPage) return;
    const pane = frame.closest(".pane");
    const measure = () => {
      const w = pane?.clientWidth || innerWidth;
      useSide.getState().setNarrow(key, (details && w > 930 ? w - Math.min(w * 0.55, 760) : w) < NARROW_SIDE);
    };
    measure();
    if (!pane || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(measure);
    watch.observe(pane);
    return () => watch.disconnect();
  }, [key, frame, details, onPage]);
}

/** The files of the turn shown, as kept (files.ts): those of its key once they come; the page's until then. */
function useFiles(feed: ChatFeed): FilesData | null {
  const which: FilesOf = {
    gatherer: feed.gatherer,
    channel: feed.key.slice(feed.gatherer.length + 1),
    turn: feed.picked,
    row: feed.picked === null ? null : (turnsOf(feed)[feed.picked]?.row_id ?? null),
    cwd: feed.cwd,
  };
  const kept = useQuery(
    {
      queryKey: filesKey(which),
      queryFn: () => filesClient.getQueryData<FilesData>(filesKey(which)) ?? feed.data!,
      enabled: false, // fetched as files.ts's loadFiles says: this reads what it kept
    },
    filesClient,
  ).data;
  return kept ?? feed.data;
}

/** Whether an Esc sent at `at` is still taken to be stopping the actor: drawn again once it no longer is. */
function useInterrupting(actor: string, at: number | null): boolean {
  const [, tick] = useState(0);
  const on = isInterrupting(actor, at);
  useEffect(() => {
    if (!on || at === null) return;
    const t = setTimeout(() => tick((n) => n + 1), Math.max(0, at + INTERRUPTING_MS - Date.now()) + 50);
    return () => clearTimeout(t);
  }, [on, at]);
  return on;
}

export function ChatMain({ frame }: { frame: HTMLElement }) {
  const { feed: drawn, host } = useChat();
  const onPage = useOnPage((s) => s.keys.has(drawn.key));
  // the stream's view as it comes, and what Chat keeps of the actor (what was sent from here, the turn picked, the Esc
  // sent), as they change -- not only as the page last drew them
  const taken = useChatData((s) => s.views.get(drawn.key));
  // The actor and harness metadata can arrive after the conversation. Read them from their streams
  // so a turn can update even while the pane still holds its previous feed.
  const home = useChatData((s) => (s.harnesses === undefined ? drawn.home : s.harnesses));
  const record = useChatData((s) => s.records.get(drawn.key)?.actor);
  const info = record ?? drawn.info;
  const own = useActorChat(drawn.key);
  const view = taken && taken.view !== drawn.view ? taken.view : drawn.view;
  const feed = feedOf({ ...drawn, view, home, info }, own, useInterrupting(drawn.key, own.interrupting));
  const folds = useFoldsOf(drawn.key);
  const side = useSideOf(drawn.key);
  const d = useFiles(feed);
  useNarrow(drawn.key, frame, feed.details, onPage);
  // what its pane shows now, for the pulls and the turn kept in place as it is picked (pull.ts)
  useLayoutEffect(() => {
    if (onPage) pulled.set(feed.key, { ...feed, data: d ?? feed.data });
  });
  // the Esc sent is over once the turn it was sent for is (opening, at work or asking: an Esc stops it), or a later
  // one has begun (a message queued, sent at once)
  const cur = currentOf(feed);
  const interrupting = feed.interrupting && !escOver(cur, own.interruptingTurn);
  useEffect(() => {
    if (onPage && feed.interrupting && !interrupting) interruptOver(feed.key);
  }, [onPage, feed.interrupting, interrupting, feed.key]);
  return (
    <>
      {onPage && record?.initial_filing && (
        <div className="desc" role="status" style={{ padding: "4px 16px" }}>
          {record.initial_filing === "pending" ? "Folder placement pending" : "Couldn’t confirm folder placement"}
        </div>
      )}
      <Frame onPage={onPage} frame={frame} chat={{ feed, host, folds }} side={side} d={d} interrupting={interrupting} />
    </>
  );
}

interface FrameProps {
  onPage: boolean;
  frame: HTMLElement;
  chat: Chat;
  side: SideOf;
  d: FilesData | null;
  interrupting: boolean;
}

/** The frame's content, drawn from what ChatMain read -- not again while another actor's frame is on the page. */
const Frame = memo(FrameView, (_was, now) => !now.onPage);

function FrameView({ chat, side, d, interrupting, onPage }: FrameProps) {
  const { feed, host } = chat;
  const talk = useRef<HTMLDivElement>(null);
  const turns = turnsOf({ ...feed, data: d ?? feed.data });
  // drawn once -- the page's stream live -- its view has come: the turns with what they are at, not the turns first and
  // that a moment later (the actor done under the latest popping in, the conversation moved under the reader); its files
  // not waited for (what is drawn of them fills in as they come: Turn.tsx's commands, the home its paths are shown from,
  // knownHome). The page paused, its files: the turns theirs then.
  const waits = feed.streaming ? !feed.view : !d;
  const pending = feed.streaming && waits && feed.mine.length > 0;
  const hello = !waits && !turns.length && !feed.view?.opening && !feed.mine.length;
  const ready = onPage && (pending || (!waits && (!hello || !!feed.view?.waiting.length)));
  useLayoutEffect(() => {
    if (!ready) return;
    const { group, id } = parseKey(feed.key);
    if (!id || !lighthouse.system?.ui.paneReady) return;
    // Give the panel a paint before the compositor lifts the Launcher above it.
    let second = 0;
    const first = requestAnimationFrame(() => {
      second = requestAnimationFrame(() => void lighthouse.system.ui.paneReady(group, id).catch(() => {}));
    });
    return () => {
      cancelAnimationFrame(first);
      cancelAnimationFrame(second);
    };
  }, [ready, feed.key]);
  // what the agent waits on the user for, or the call it stopped on: after the conversation, at the right of the grid,
  // else in the frame
  const cards = (
    <Cards
      info={feed.info}
      group={feed.gatherer}
      home={feed.home}
      answerable
      snapshot={feed.snapshot}
      terminalView={feed.terminalView}
      host={host}
    />
  );
  if (waits)
    return (
      <>
        <div className="desc" style={{ padding: "10px 16px" }}>
          {feed.snapshot ? "A snapshot has no files. Run `lighthouse` live to see them." : "Loading…"}
        </div>
        {pending && (
          <div className="fl-talk">
            <Pending w={{ texts: feed.mine.map((message) => message.text), senders: [] }} />
          </div>
        )}
        {cards}
      </>
    );
  const conversation = (
    <ChatContext value={chat}>
      <Talk ref={talk} interrupting={interrupting} />
    </ChatContext>
  );
  if (hello)
    return (
      <>
        {conversation}
        {cards}
      </>
    );
  return <Grid chat={chat} side={side} d={d} conversation={conversation} cards={cards} />;
}

function Grid({
  chat,
  side,
  d,
  conversation,
  cards,
}: {
  chat: Chat;
  side: SideOf;
  /** the latest turn's files: none yet, at first (their home the one known before: knownHome) */
  d: FilesData | null;
  conversation: ReactNode;
  cards: ReactNode;
}) {
  const { feed, host, folds } = chat;
  const { showGit } = side;
  // the file picked, among its turn's files (fetched for it if they are not kept: picked from a command, say)
  const picked = folds.sel;
  const of = useTurnFiles(feed, picked ? picked.n : null, !!picked).d;
  const ofList = useFileList(
    feed,
    picked ? picked.n : null,
    !!picked,
    of && picked && of.turn === picked.n ? of : null,
  ).files;
  const sel = picked && ofList ? ofList.find((f) => f.path === picked.path && (showGit || !gitOnly(f))) || null : null;
  const cwd = (feed.info.cwd || "").replace(/\/$/, ""),
    home = ((of || d)?.home || knownHome()).replace(/\/$/, "");
  const rel = (p: string) =>
    cwd && p.startsWith(cwd + "/")
      ? p.slice(cwd.length + 1)
      : home && (p === home || p.startsWith(home + "/"))
        ? "~" + p.slice(home.length)
        : p;
  const background = (feed.info.background || []) as Task[];
  const arts = feed.view?.artifacts ?? []; // the session's, the latest said first (the view's)
  const acts = host.paneActs(feed.key);
  // the turn whose files show at the left (its message's files button), fetched for it if they are not kept
  const at = folds.filesAt;
  const shown = useTurnFiles(feed, at, at !== null);
  const shownList = useFileList(feed, at, at !== null, shown.d && shown.d.turn === at ? shown.d : null);
  const latest = at !== null && at === turnsOf(feed).length - 1;
  const panel =
    at === null ? null : (
      <ChatContext value={chat}>
        <TurnFiles
          n={at}
          d={shown.d && shown.d.turn === at ? shown.d : null}
          list={shownList.files}
          failed={shown.failed || shownList.failed}
          live={latest && feed.running}
        />
      </ChatContext>
    );
  return (
    <Paths value={{ cwd: feed.info.cwd || "", home: (of || d)?.home || knownHome() }}>
      <div className={"fl-grid" + (panel ? " side" : "") + (sel ? " open" : "") + (side.narrow ? " narrow" : "")}>
        {panel}
        {/* the file view only while a file is picked: the conversation has the page until then */}
        {sel && picked && of && ofList ? (
          <div className="fl-pane" data-keep="files-pane">
            <FileView
              f={sel}
              path={rel(sel.path)}
              id={`fl-${picked.n}-${ofList.indexOf(sel)}`}
              gatherer={feed.gatherer}
              showGit={showGit}
              close={() => foldsOf(feed.key).getState().pick(null)}
              icons={host.icons}
              which={filesOfTurn(feed, picked.n)}
            />
          </div>
        ) : null}
        <div className="fl-right">
          {/* the bar of what it shows: in the pane's head (Controls.tsx); here only while the head is hidden */}
          {acts ? <Tools actor={feed.key} acts={<PaneActs icons={host.icons} {...acts} />} /> : null}
          {conversation}
          <Below
            tasks={background}
            count={arts.length}
            artifacts={<ArtifactList artifacts={arts} actor={feed.key} />}
          />
          {cards}
        </div>
      </div>
    </Paths>
  );
}
