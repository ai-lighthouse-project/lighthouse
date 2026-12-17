"""(37.3b, DESIGN.md "Step 37") What the lighthouse app keeps of coordination, and its look: the watches agents asked
(agents_when) and the subagents it closes once each has answered -- each with its grant, the platform's record that
lets the app act for the agent once the asking call is over (lighthouse/platform/src/agents/grants.ts). When a watch or a
subagent is due, and what a watcher is told, are the agent layer's to say (coordinate's watches.look, watches.tell,
subagents.look, subagents.close: the agent service's own look and telling): this keeps them and asks.

    Keeper(ask, store)         `ask`: the system tier's calls (lighthouse_app.system); `store`: where it keeps each watch
                               and subagent as it is now (store.py: a file of its own folder, never the log)
    .read()                    what it keeps, as the store has it, at its start
    .handover()                the agent layer's waiting watches and open subagents taken over, each with its grant
                               (grants.handover), then said kept (grants.handed): once each
    .add_watch(...)/.watches_of(watcher)/.drop(watcher, n)   agents_when, agents_watches, agents_unwatch
    .add_subagent(id, by, grant)    a new subagent of its starter's, or one its starter's follow-up opened again
    .look()                    one look (every LOOK seconds, `run`): each open watch looked at (its group and whether
                               its target was seen at work kept), one due told -- its outcome kept as the agent
                               service's own kept it (told; due <status>: why, told at a later look; not told; moved)
                               -- and each subagent that has answered closed

A telling the platform says asked nothing of the agent layer (`retry`: the database not answering as its grant was
claimed or the watch looked at) leaves the watch open, asked again at the next look. One that may have reached its
watcher (the call failed, or its grant was not closed after it) ends the watch -- never told twice -- with `settle`
kept: the platform is asked to close its grant (the look's `ended`) until it says so, so Chat stops showing the watch
as waiting.

A record holds its grant's token: the app's alone to present, kept in its own folder alone (store.py) -- never in the
log, so no context build, history or Chat view can show it."""
import threading
import time
from typing import Any, Callable, Dict, List, Optional

LOOK = 3.0                     # how often it looks (the agent service's WATCH_CHECK: a watcher told 0-3 s after)
HANDOVER_EVERY = 60.0          # how often it takes over what the agent layer still keeps (one made there meanwhile)
NOTE_CHARS = 2000              # the longest note a watch keeps (the agent service's)
BUSY = ("running", "asking", "background")    # an actor at work (the agent service's watches.py BUSY)
DUE = "due "                   # a watch's outcome while its watcher's box could not take it (the agent service's)
# how a watch's outcome begins where a database outage ended it untold, its grant left open (before `settle`)
UNTOLD_BY_OUTAGE = ("not told: the database service ", "not told: the server's database service ")


class Keeper:
    def __init__(self, ask: Any, store: Any, now: Callable[[], float] = time.time):
        self.ask, self.store, self.now = ask, store, now
        self.lock = threading.RLock()
        self.watches: Dict[int, Dict[str, Any]] = {}
        self.subagents: Dict[str, Dict[str, Any]] = {}
        self.next = 1
        self.handed_at = 0.0

    # -- what it keeps

    def read(self) -> None:
        """What the store keeps, as it is now; its numbers going on after the highest."""
        watches, subagents = self.store.load()
        with self.lock:
            for w in watches:
                outcome = w.get("outcome") or ""
                # Older platforms reported a database outage while checking a grant as a refusal.
                # Resume these watches so their grants can be checked and resolved normally.
                if w.get("done") and outcome.startswith(("grant refused: the database service at ",
                                                        "grant refused: the database service does not answer at ")):
                    w = {**w, "done": False, "outcome": None}
                    self._put_watch(w)
                # Ended untold during a database outage before grants were closed for such watches: not told now
                # (it may have been), its grant closed so it is no longer shown as waiting.
                elif w.get("done") and "settle" not in w and outcome.startswith(UNTOLD_BY_OUTAGE):
                    self._put_watch({**w, "settle": True})
                else:
                    self.watches[int(w["id"])] = w
                self.next = max(self.next, int(w["id"]) + 1)
            for sub in subagents:
                self.subagents[str(sub["id"])] = sub

    def _put_watch(self, w: Dict[str, Any]) -> None:
        self.store.put("watch", int(w["id"]), w)          # (kept first: one told is never one it forgets)
        with self.lock:
            self.watches[int(w["id"])] = w

    def _put_subagent(self, s: Dict[str, Any]) -> None:
        self.store.put("subagent", str(s["id"]), s)
        with self.lock:
            self.subagents[str(s["id"])] = s

    # -- the agent layer's, taken over

    def handover(self) -> Dict[str, int]:
        """What the agent layer still keeps, taken over -- its watches (their numbers, notes word for word) and its open
        subagents, each with the grant minted for it -- then said kept. -> how many of each."""
        got = self.ask.grants.handover()
        watches, subagents = got.get("watches") or [], got.get("subagents") or []
        with self.lock:
            self.next = max(self.next, int(got.get("next") or 1))
        for w in watches:
            self._put_watch({k: w.get(k) for k in ("id", "group", "watcher", "target", "note", "created",
                                                    "seen_running", "outcome", "grant")} | {"done": False})
        for s in subagents:
            self._put_subagent({"id": s["id"], "by": s["by"], "grant": s["grant"], "done": False})
        if watches or subagents:
            self.ask.grants.handed([int(w["id"]) for w in watches], [s["id"] for s in subagents])
        self.handed_at = self.now()
        return {"watches": len(watches), "subagents": len(subagents)}

    # -- what agents ask

    def add_watch(self, watcher: str, target: Dict[str, Any], note: str, grant: str) -> Dict[str, Any]:
        with self.lock:
            n = self.next
            self.next += 1
        w = {"id": n, "group": target.get("group") or "", "watcher": watcher, "target": target.get("id") or
             target.get("channel"), "note": (note or "").strip()[:NOTE_CHARS], "created": self.now(),
             "seen_running": target.get("status") in BUSY, "outcome": None, "grant": grant, "done": False}
        self._put_watch(w)
        return w

    def watches_of(self, watcher: str) -> List[Dict[str, Any]]:
        with self.lock:
            return [w for n, w in sorted(self.watches.items()) if w.get("watcher") == watcher and not w.get("done")]

    def watch_of(self, watcher: str, n: int) -> Optional[Dict[str, Any]]:
        with self.lock:
            w = self.watches.get(n)
            return w if w is not None and w.get("watcher") == watcher and not w.get("done") else None

    def end_watch(self, w: Dict[str, Any], outcome: str, settle: bool = False) -> None:
        """The watch `w` ended, `outcome` -- once: one ended already (dropped as it was being looked at) kept as it is.
        `settle`: its grant may still be open at the platform, which is asked to close it (the look's `ended`)."""
        with self.lock:
            now = self.watches.get(int(w["id"]))
            if now is not None and now.get("done"):
                return
            self._put_watch({**w, "outcome": outcome, "done": True, **({"settle": True} if settle else {})})

    def add_subagent(self, sid: str, by: str, grant: str) -> None:
        self._put_subagent({"id": sid, "by": by, "grant": grant, "done": False})

    # -- the look

    def look(self) -> None:
        if self.now() - self.handed_at >= HANDOVER_EVERY:
            try:
                self.handover()
            except Exception:  # noqa: BLE001 - asked again at the next look
                pass
        self._look_watches()
        self._look_subagents()

    def _look_watches(self) -> None:
        with self.lock:
            open_ = [dict(w) for w in self.watches.values() if not w.get("done")]
            ended = [dict(w) for w in self.watches.values() if w.get("done") and w.get("settle")]
        if not open_ and not ended:
            return
        got = self.ask.watches.look(open_ + [{**w, "ended": True} for w in ended])
        by = {int(w["id"]): w for w in open_}
        settling = {int(w["id"]): w for w in ended}
        for r in got.get("refused") or []:                # its grant revoked (unwatched, discarded): ended
            w = by.get(int(r["id"]))
            if w is not None:
                self.end_watch(w, f"grant refused: {r.get('why')}"[:300])
            elif int(r["id"]) in settling:                # an ended watch's grant closed (or closed already)
                self._put_watch({**settling[int(r["id"])], "settle": False})
        for look in got.get("looked") or []:
            w = by.get(int(look["id"]))
            if w is None:
                continue
            if look.get("group") != w.get("group") or bool(look.get("seen_running")) != bool(w.get("seen_running")):
                w = {**w, "group": look.get("group"), "seen_running": bool(look.get("seen_running"))}
                self._put_watch(w)
            if look.get("tell") or look.get("moved"):
                self._tell(w)

    def _tell(self, w: Dict[str, Any]) -> None:
        try:
            told = self.ask.watches.tell(w)
        except Exception as exc:  # noqa: BLE001 - delivery may have happened before the acknowledgement was lost
            self.end_watch(w, f"not told: {exc}"[:300], settle=True)
            return
        look = told.get("look") or {}
        unsettled = bool(told.get("unsettled"))
        if told.get("told"):
            self.end_watch(w, "moved" if look.get("moved") else "told", settle=unsettled)
        elif told.get("retry"):                           # nothing asked of the telling: open, asked at the next look
            return
        elif told.get("busy"):
            self._put_watch({**w, "outcome": f"{DUE}{look.get('tell')}: {told['busy']}"[:300]})
        elif told.get("failed"):
            self.end_watch(w, f"not told: {told['failed']}"[:300], settle=unsettled)

    def _look_subagents(self) -> None:
        with self.lock:
            open_ = [dict(s) for s in self.subagents.values() if not s.get("done")]
        if not open_:
            return
        got = self.ask.subagents.look(open_)
        by = {s["id"]: s for s in open_}
        for r in got.get("refused") or []:                # touched by the user, discarded: not the app's to close
            s = by.get(r["id"])
            if s is not None:
                self._put_subagent({**s, "done": True, "why": str(r.get("why"))[:300]})
        for look in got.get("looked") or []:
            s = by.get(look["id"])
            if s is None or not look.get("answered"):
                continue
            try:
                closed = self.ask.subagents.close(s["id"], s["by"], s["grant"])
            except Exception as exc:  # noqa: BLE001 - its grant refused meanwhile: not closed, said why
                self._put_subagent({**s, "done": True, "why": str(exc)[:300]})
                continue
            if closed.get("closed"):
                self._put_subagent({**s, "done": True, "why": "closed once it had answered"})

    def run(self, stopped: threading.Event) -> None:
        """Its look every LOOK seconds, until `stopped`: one look's trouble never stops the next."""
        while not stopped.wait(LOOK):
            try:
                self.look()
            except Exception:  # noqa: BLE001 - never stop looking
                pass
