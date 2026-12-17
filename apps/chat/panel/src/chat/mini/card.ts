// A minimized pane's card (CardBody.tsx), opened from its lines (Lines.tsx): the whole conversation, over what is above
// the pane -- outside the panel's own frame, which is only as tall as its small form: a POPUP of Chat's own (protocol
// 1.3's ui.popup, the manifest's [panel] popups "lines"), its page this app's again (popup.tsx), which the page places
// above the lines and closes on Esc, a press away, or once the pointer has left both the lines and it a moment. Hovered
// a moment, a line opens it; another line hovered while it is open, the same card for that line. Made from the pane's
// data here and handed to the popup over the port the two frames share; what the reader does in it -- a turn, a
// command or a reply opened, an earlier turn's commands asked for, the chat shown again at a turn -- comes back the
// same way. Drawn again with its pane (`drawn`).
import { create } from "zustand";
import type { HarnessBlocks } from "@lighthouse/ui/md";
import { inkOf } from "@lighthouse/ui/stage/model";
import type { LighthousePopup } from "@lighthouse/kit/lighthouse";
import { lighthouse } from "../../core/features";
import { fetchEarlier, isBare, isStub, readTurn } from "../earlier";
import { isOutlined } from "../view";
import { filesClient, keptFiles, loadFiles, wantLine, wantWhole, type FilesOf } from "../files";
import { harnessFacts, harnessName } from "../harnesses";
import { P, paneActor, type Pane } from "../link";
import type { Command, FilesData, Turn } from "../types";
import { MINI_STEPS } from "./model";
import type { CardData } from "./CardBody";
import { miniOf, openAt, miniData, type KeyedActor } from "./parts";

/** The line the card is open for, by its pane and kind: drawn hot. */
export const useHot = create<{ pane: Pane | null; kind: string | null }>()(() => ({ pane: null, kind: null }));

/** What the card's page is handed (CardData, its functions left out: what they do comes back as a message), and what
 * it hands back. */
export type CardWire = Omit<CardData, "opened" | "fetched" | "toggle" | "fetchTurn" | "loadEarlier" | "openAt"> & {
  opened: string[];
  harnessBlocks: HarnessBlocks;
  /** each earlier turn's commands fetched: the list, or null while its fetch is under way */
  fetched: [string, readonly Command[] | null][];
  ink: string | null;
  /** opened just now: grown in, at its end (from the user's line, at their last message) */
  fresh: boolean;
  kind: string;
  scope: number;
};
export type CardAction =
  | { toggle: string; on: boolean }
  | { fetchTurn: Turn }
  | { loadEarlier: true }
  | { openAt: number | null; side: boolean };
export type CardSaid = CardAction & { scope: number };

let popup: LighthousePopup | null = null,
  opening: Promise<LighthousePopup | null> | null = null;
let anchor: HTMLElement | null = null,
  kind = "now",
  info: KeyedActor | null = null,
  pane: Pane | null = null,
  forKey: string | null = null;
let timer = 0,
  fresh = false;
/** What the reader opened in it (earlier turns, a command, a reply), for the actor it is open for. */
const opened = new Set<string>();
/** An earlier turn's commands, as Chat's files and commands have them (files.ts: fetched once, kept by the turn):
 * "<actor> <n>" -> whose they are once fetched (their lines and the commands opened fetched into what files.ts keeps),
 * or its fetch under way. */
const fetched = new Map<string, FilesOf | Promise<unknown>>();
let history = "";
let scope = 0;
let requestedPage = false;
let earlier: Promise<void> | null = null;

function resetPage(): void {
  scope++;
  requestedPage = false;
  earlier = null;
}

function setHistory(next: string): void {
  if (history === next) return;
  history = next;
  opened.clear();
  fetched.clear();
  resetPage();
}

/** The stubs before the contiguous set of turns the popup can show. */
function firstShown(turns: readonly Turn[]): number {
  let first = turns.length;
  while (first > 0 && !isStub(turns[first - 1])) first--;
  return first;
}

function loadEarlier(actor: string, before: number): void {
  if (earlier || before <= 0) return;
  requestedPage = true;
  const got = fetchEarlier(actor, before - 1, before);
  earlier = got;
  void got.finally(() => {
    if (earlier !== got) return;
    earlier = null;
    if (isOpen()) fill();
  });
}

/** The session's directory, as the files of its turns are read from it. */
const cwdOf = (a: KeyedActor | null) => (a && (a.cwd || (a.session as { cwd?: string } | null)?.cwd)) || "";

/** Commands the card draws, of turn `n` of `which`: the lines of those it has by their kind alone fetched (files.ts's
 * wantLine), and each one opened in it whole (wantWhole) -- `from` on, the latest turn's last MINI_STEPS, unless opened. */
function wanted(which: FilesOf, n: number, cmds: readonly Command[], from: number): void {
  cmds.forEach((c, i) => {
    if (i >= from && c.have === "kind") wantLine(which, i);
    if (c.have && opened.has(`c${n}-${i}`)) void wantWhole(which, i);
  });
}

/** Drawn again once what files.ts keeps changes -- a command's line or its whole come -- while the card is open. */
let refill = 0,
  watching = false;
function watchKept(): void {
  if (watching) return;
  watching = true;
  filesClient.getQueryCache().subscribe((ev) => {
    if (ev.type !== "updated" || !isOpen() || refill) return;
    refill = window.setTimeout(() => {
      refill = 0;
      if (isOpen()) fill();
    }, 40);
  });
}

const isOpen = (): boolean => !!popup && !popup.closed;
const linesIn = (p: Pane): HTMLElement[] => [...p.main.querySelectorAll<HTMLElement>(".chat.mini .mh-row")];

function shut(): void {
  clearTimeout(timer);
  popup?.close();
  popup = null;
  anchor = null;
  resetPage();
  useHot.setState({ pane: null, kind: null });
}

function hover(r: HTMLElement): void {
  if (isOpen()) {
    open(r, false); // open: another line's at once
    return;
  }
  clearTimeout(timer);
  const from = P().paneAt(r); // (its pane, should the line be drawn anew meanwhile)
  timer = window.setTimeout(() => open(r, true, from), 140);
}

/** The pointer off a line: the page closes the card once it is off both the lines and the card a moment. */
function leave(): void {
  clearTimeout(timer);
}

/** Where the card hangs from: the lines' box, in the panel's own coordinates. */
function anchorRect(r: HTMLElement): { x: number; y: number; w: number; h: number } {
  const box = (r.closest(".mini-hist") as HTMLElement | null) || r;
  const b = box.getBoundingClientRect();
  return { x: b.left, y: b.top, w: b.width, h: b.height };
}

function open(r: HTMLElement, grow: boolean, from: Pane | null = null): void {
  if (!r.isConnected) {
    // drawn anew since the pointer came onto it (a view came meanwhile): its pane's line of its kind there now
    const k = r.dataset.kind;
    const now = from && from.main ? linesIn(from).find((x) => x.dataset.kind === k) : null;
    if (!now) return;
    r = now;
  }
  const page = P(),
    p = page.paneAt(r),
    k = page.paneKey(p);
  if (!p || !k) return;
  if (forKey !== k) {
    opened.clear();
    forKey = k;
    info = null;
  }
  const again = isOpen() && kind === r.dataset.kind && pane === p;
  anchor = r;
  kind = r.dataset.kind || "now";
  pane = p;
  useHot.setState({ pane: p, kind });
  if (!info) info = paneActor(p);
  fresh = grow && !again;
  if (isOpen()) {
    fill();
    return;
  }
  if (opening) return;
  const box = anchorRect(r);
  const w = Math.max(420, Math.min(640, box.w + 80)); // (the page keeps it within its own width)
  opening = lighthouse.ui
    .popup("lines", { anchor: box, place: "above", width: w, height: [120, 640], close: "hover" })
    .then(
      (got) => {
        opening = null;
        popup = got;
        got.onMessage((m) => said(m as CardSaid));
        got.onClose(() => {
          if (popup === got) {
            popup = null;
            anchor = null;
            resetPage();
            useHot.setState({ pane: null, kind: null });
          }
        });
        if (!anchor) got.close();
        else fill();
        return got;
      },
      (e: unknown) => {
        opening = null;
        console.error(`the conversation's card: ${(e as Error).message || e}`);
        return null;
      },
    );
}

/** What the reader did in the card. */
function said(m: CardSaid): void {
  const p = pane,
    a = info || (p && paneActor(p));
  if (!p || !a || m.scope !== scope) return;
  if ("loadEarlier" in m) {
    const mini = miniOf(p, a, !!a.running);
    const actor = P().paneKey(p);
    if (actor && mini.view) loadEarlier(actor, firstShown(mini.turns));
    fill();
  } else if ("toggle" in m) {
    if (m.on) opened.add(m.toggle);
    else opened.delete(m.toggle);
    fill();
  } else if ("fetchTurn" in m) fetchTurn(p, a, m.fetchTurn, `${P().paneKey(p) || ""} ${m.fetchTurn.n}`);
  else if ("openAt" in m) {
    shut();
    openAt(p, m.openAt, m.side);
  }
}

/** The pane drawn again: the card, if open, with it -- for its line of the same kind. */
function drawn(p: Pane, a: KeyedActor): void {
  if (p !== pane) return; // (another pane's lines)
  info = a;
  if (!isOpen()) return;
  if (P().paneKey(p) !== forKey) {
    shut();
    return;
  }
  queueMicrotask(() => {
    if (!isOpen()) return;
    const lines = linesIn(p);
    const now = lines.find((x) => x.dataset.kind === kind) || lines[lines.length - 1];
    if (!now || !P().chatMin(p)) {
      shut();
      return;
    }
    anchor = now;
    useHot.setState({ pane: p, kind: now.dataset.kind || kind });
    fill();
  });
}

/** An earlier turn's commands fetched, once: the card drawn again once they come -- and, held by its message alone
 * (step 36), the turn read whole, its messages among them. */
function fetchTurn(p: Pane, a: KeyedActor, t: Turn, k: string): void {
  if (isBare(t)) void readTurn(P().paneKey(p) || "", t.n);
  if (fetched.has(k)) return;
  const which: FilesOf = { gatherer: p.g!, channel: p.c!, turn: t.n, row: t.row_id ?? null, cwd: cwdOf(a) };
  const got = loadFiles(which, { fresh: true }).then(
    () => {
      if (fetched.get(k) !== got) return;
      fetched.set(k, which);
      if (isOpen()) fill();
    },
    () => {
      if (fetched.get(k) === got) fetched.delete(k);
    },
  );
  fetched.set(k, got);
  if (isOpen()) fill();
}

/** The card handed what it draws now. */
function fill(): void {
  const p = pane;
  const a: KeyedActor | null = info || (p && paneActor(p));
  const actor = p && P().paneKey(p);
  if (!popup || !p || !actor || !a || (a.key && a.key !== actor)) return;
  watchKept();
  const mini = miniOf(p, a, !!a.running);
  setHistory(JSON.stringify([actor, mini.view?.source, mini.view?.history_revision]));
  const before = firstShown(mini.turns);
  if (!requestedPage && mini.view && before) loadEarlier(actor, before);
  // the latest turn's commands as files.ts keeps them -- their lines, and those opened, fetched since -- where it has
  // that turn's; what of them the card draws filled in
  const latest: FilesOf = { gatherer: p.g!, channel: p.c!, turn: null, cwd: cwdOf(a) };
  const kept = keptFiles(latest);
  if (kept && mini.files && kept.turn === mini.files.turn) mini.files = kept as FilesData;
  if (mini.files && mini.files.turn !== null) {
    const n = mini.files.turn,
      cmds = mini.files.commands;
    wanted(latest, n, cmds, opened.has(`t${n}`) ? 0 : Math.max(0, cmds.length - MINI_STEPS));
    // its steps opened past the latest, some sent outlined (step 36's (B)): the turn read whole
    if (opened.has(`t${n}`) && isOutlined(mini.turns[n])) void readTurn(P().paneKey(p) || "", n);
  }
  const earlierCommands: [string, readonly Command[] | null][] = [...fetched].map(([k, v]) => {
    if (v instanceof Promise) return [k, null];
    const cmds = keptFiles(v)?.commands ?? null;
    if (cmds) wanted(v, v.turn!, cmds, 0);
    return [k, cmds];
  });
  const wire: CardWire = {
    actor,
    scope,
    before,
    loadingEarlier: earlier !== null,
    info: a,
    mini,
    harnessName: harnessName(a.harness),
    harnessBlocks: harnessFacts()?.harness_info || {},
    opened: [...opened],
    fetched: earlierCommands,
    paths: { cwd: paneActor(p)?.cwd || "", home: miniData(p)?.home || "" },
    ink: inkOf(a) || null,
    fresh,
    kind,
  };
  fresh = false;
  popup.post(wire);
}

/** The card, as the lines and the layout call it. */
export const miniCard = { hover, leave, open, shut, drawn, isOpen };
