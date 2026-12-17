// Chat's host in its frame (chat/link.ts's ChatHost, the page's app/links/chat.ts as was): what Chat takes of what is
// around it -- here the frame's own, and the page's through the panel's `lighthouse` -- and of the pane's other views
// beside it, now code of the same app. And the History view's host (history/host.ts). Each part read as it is when Chat
// asks. Its three parts, as DESIGN.md's step 4a said they would become:
//
//   the page around Chat     the minimized form (mini.ts: ui.mode, ui.set_mode, ui.compact_height), the look (ui.theme's
//                            avatar), Chat's own setting (earlier turns: settings.get), every group's actors
//                            (ui.all_actors), the words and faces (words.ts), the page shim (say, appWords, appNotice:
//                            shim.ts)
//   the pane's other views   Details, the Terminal, History, Messages, the Transcript: this app's own
//   the page drawing Chat    the frame: one pane, drawing itself (main-view.ts, data.ts)
import { createElement } from "react";
import type { ChatView, ChatViewDef, FeedDef } from "../chat/views";
import { BackgroundNote } from "../chat/Background";
import { setChatHost, type ChatHost, type Pane } from "../chat/link";
import type { Actor } from "../chat/types";
import { lighthouse } from "../core/features";
import { el, svgEl } from "../core/page/dom";
import { ICONS } from "../core/page/icons";
import { harnessBadge, harnessLogo, harnessName } from "../core/page/harness";
import type { Pane as FramePane, PageActor } from "../core/page/types";
import { eventsOf, loadEvents } from "../details/events";
import {
  columnsNode,
  contextCardNode,
  contextItemNode,
  drawMessages,
  sizeCardNode,
  typeChipsNode,
} from "../details/mount";
import type { Item, Read } from "../details/types";
import { setHistHost, type Rec } from "../history/host";
import { viewOpened } from "../history/store";
import { fullscreenFor, termOf, type TermActor } from "../terminal/term";
import { PermissionCall, summary, type Call } from "../transcript/calls";
import { loadTranscript, txFeedOf } from "../transcript/data";
import type { TxItem } from "../transcript/blocks";
import { drawTranscript, foldedOutputNode, notesSwitchNode, transcriptBlockNodes } from "../transcript/mount";
import { fitBox } from "./box";
import { render } from "./data";
import { actorLogo } from "./head";
import { callsNow, platformCommand, DETAILS_TIP, drawPane, renderPane, setDetails } from "./main-view";
import { canMinimize, chatMin, ME_MARKS, MINI_VIEW, setChatMin } from "./mini";
import { allPanes, drawingPane, paneAt, paneInfo, paneKey, paneOf, paneWith } from "./pane";
import { appMessage, appNotice, appWords, say } from "./shim";
import { offeredIn } from "./offered";
import { contributionIcon } from "@lighthouse/ui/contribution-icons";
import { frameState } from "./ui";
import { crewFace, statusOf, turnStatus } from "./words";

const asFrame = (p: Pane | null | undefined) => p as unknown as FramePane;
const asChat = (p: FramePane | null) => p as unknown as Pane | null;
const asActor = (a: PageActor | null) => a as unknown as Actor | null;

/** What the views beside Chat draw from: the actor's events, a row each (details/events.ts), and each event's parts,
 * as the Transcript draws them (transcript/data.ts). */
const feeds: Record<string, FeedDef> = {
  history: {
    load: (p) => loadEvents(paneKey(asFrame(p))),
    data: (p) => {
      const f = eventsOf(paneKey(asFrame(p)));
      return f ? { items: f.items, pending: f.pending, earlier: false } : null;
    },
  },
  transcript: {
    load: (p) => loadTranscript(paneKey(asFrame(p))),
    loadEarlier: (p) => loadTranscript(paneKey(asFrame(p)), true),
    data: (p) => {
      const f = txFeedOf(paneKey(asFrame(p)));
      return f ? { items: f.items, pending: f.pending, earlier: f.earlier } : null;
    },
  },
};

/** The views beside Chat: Messages (details/) and the Transcript (transcript/), each drawing its frame itself. */
const otherViews = (): ChatViewDef[] => [
  {
    id: "messages",
    name: "Messages",
    feed: "history",
    frame: "ctx",
    icon: ICONS.list,
    more: true,
    readOnly: true,
    description: "The session's events, one row each, filtered by type.",
    queued: false,
    greets: true,
    tools: () => typeChipsNode(null),
    render: () => [],
    mount: ({ actor, data: d, queued, noneYet }) =>
      drawMessages(
        {
          key: actor,
          items: d.items as Item[],
          pending: d.pending as Item[],
          queued,
          noneYet,
        },
        "Messages",
      ),
  },
  {
    id: "transcript",
    name: "Transcript",
    feed: "transcript",
    frame: "term",
    icon: ICONS.page,
    more: true,
    readOnly: true,
    description: "The conversation as its harness's terminal shows it.",
    queued: false,
    greets: true,
    tools: () => notesSwitchNode(),
    render: () => [],
    mount: ({ actor, info, data: d, running, queued, noneYet, loadEarlier }) =>
      drawTranscript(
        {
          key: actor,
          items: d.items as TxItem[],
          pending: d.pending as TxItem[],
          earlier: !!d.earlier,
          running,
          failing: info.failing || null,
          last: info.last ?? null,
          cwd: info.cwd || "",
          background: createElement(BackgroundNote, { info, term: true }),
          queued,
          noneYet,
          loadEarlier,
        },
        "Transcript",
      ),
  },
];

const ctxCalls = () => callsNow() as Parameters<typeof contextCardNode>[0];

export function linkChat(): void {
  const host: ChatHost = {
    snapshot: false,
    live: () => true,
    pageHarnesses: () => null,
    here: () => asChat(allPanes()[0] || null)!,
    panes: () => allPanes() as unknown as Pane[],
    shownActors: () =>
      allPanes()
        .map(paneKey)
        .filter((k): k is string => !!k),
    paneKey: (p) => paneKey(asFrame(p)),
    paneInfo: (p) => asActor(paneInfo(asFrame(p))),
    paneOf: (g, c) => asChat(paneOf(g, c)),
    paneWith: (c) => asChat(paneWith(c)),
    paneAt: (n) => asChat(paneAt(n)),
    drawPane: (p, end) => drawPane(asFrame(p), end),
    renderPane: (p) => renderPane(asFrame(p)),
    redraw: () => render(),
    // the view picked kept with the pane by the page's layout
    savePanes: () => {
      const p = allPanes()[0];
      if (!p) return;
      frameState.viewAsked = p.view;
      void lighthouse.system.ui.setView(p.view).catch(() => {
        if (frameState.viewAsked === p.view) frameState.viewAsked = null;
      });
    },
    detailsTip: DETAILS_TIP,
    setDetails: (p, open, part) => setDetails(asFrame(p), open, part),
    platformCommand: (text, p) => platformCommand(text, asFrame(p)),
    chatMin: (p) => chatMin(asFrame(p)),
    canMinimize: (p) => canMinimize(asFrame(p)),
    setChatMin: (p, on) => setChatMin(asFrame(p), on),
    miniView: MINI_VIEW as unknown as ChatView,
    topShown: () => !!frameState.pane?.top, // (an app's panel above the panes: the head in the files bar)
    meMarks: ME_MARKS,
    fitBox,
    say,
    earlierTurns: () => frameState.earlier,
    avatarMode: () => frameState.avatar,
    icons: ICONS,
    statusOf: (a) => statusOf(a as unknown as PageActor),
    turnStatus: (a) => turnStatus(a as unknown as PageActor),
    crewFace: (a) => crewFace(a as unknown as PageActor),
    actors: (group) =>
      (frameState.actors?.gatherers ?? [])
        .filter((g) => group === null || g.name === group)
        .flatMap((g) => g.agents as unknown as Actor[]),
    appWords,
    appNotice,
    appMessage,
    historyOpened: (actor) => viewOpened(actor),
    terminalOpens: (info) => {
      const t = termOf(info.channel);
      return {
        fullscreen: fullscreenFor(frameState.home() as never, info as TermActor),
        ...(t && t.opened ? { cols: t.xterm.cols, rows: t.xterm.rows } : {}),
      };
    },
    PermissionCall: ({ ask, id }) =>
      createElement(PermissionCall, {
        ask: { ...ask, tool: ask.tool ?? undefined },
        id,
      }),
    callTitle: (ask) => summary({ name: ask.tool, input: ask.input, view: ask.view } as Call).title,
    feeds,
    otherViews,
    reader: {
      el: (tag, attrs, ...kids) => el(tag, attrs as Parameters<typeof el>[1], ...(kids as never[])),
      svgEl: (tag, attrs) => svgEl(tag, attrs),
      contextItem: (it) => contextItemNode(it as Item),
      columns: () => columnsNode(),
      typeChips: (counts) => typeChipsNode(counts),
      transcriptBlocks: (items, running) =>
        transcriptBlockNodes(items as TxItem[], running, paneInfo(drawingPane())?.cwd || ""),
      foldedOutput: (text, id, cls) => foldedOutputNode(text, id, cls),
      notesSwitch: () => notesSwitchNode(),
      sizeCard: (reads, hasReal) => sizeCardNode(ctxCalls(), reads as Read[], hasReal),
      contextCard: () => contextCardNode(ctxCalls()),
      statusOf: (a) => statusOf(a as unknown as PageActor),
      harnessName: (h) => harnessName(h),
      harnessLogo: (h) => harnessLogo(h),
      harnessBadge: (h) => harnessBadge(h),
      actorLogo: (a) => actorLogo(a as unknown as PageActor),
    },
    // the reader's own views: Chat's backend's (its data folder's views/), each a script from its origin
    ownViews: () => lighthouse.request<string[]>("views"),
    loadOwnView,
    offered: (p) => offeredIn(asFrame(p)),
    contributionIcon: (name, size) => contributionIcon(name, size),
  };
  setChatHost(host);
}

const enc = encodeURIComponent;

/** One of the reader's own chat views run in the panel: its script, from Chat's backend (`views/<name>`). */
function loadOwnView(name: string): Promise<void> {
  return new Promise<void>((done, fail) => {
    const tag = document.createElement("script");
    tag.src = lighthouse.url(`views/${enc(name)}`);
    tag.onload = () => done();
    tag.onerror = () => fail(new Error(`${name}: not loaded`));
    document.head.append(tag);
  });
}

/** The History view's host: shown in the pane, whole; never paused (the frame's streams are its own); the home as the
 * frame knows it; its records Chat's backend's (`records`, `records/<id>`). */
export function linkViews(isHistoryShown: () => boolean): void {
  setHistHost({
    shown: isHistoryShown,
    paused: () => false,
    home: () => frameState.home() as never,
    records: {
      list: (group) => lighthouse.request<Rec[]>("records", undefined, { query: { group } }),
      get: (id) => lighthouse.request<Rec | null>(`records/${enc(id)}`),
      delete: async (id) => {
        await lighthouse.request(`records/${enc(id)}`, undefined, { method: "DELETE" }); // (its job History's to stop)
      },
      save: (rec) => lighthouse.request<Rec>("records", { record: rec }),
    },
  });
}
