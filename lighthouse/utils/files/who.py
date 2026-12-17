"""Who changed which files lately, of the file records (`file_touched`) a reader has read: each actor's latest change of
each file, the latest first -- what the Files app lists beside each file, LaTeX's who-changed and `lighthouse actors who`
(the agents' view reads the records and hands them here: lighthouse/agents/knowledge/history/files.py's `writers`). A
change no call of an actor's names -- the file changed while its command ran -- is left out when another actor's call
that names the file made it (`_made_by_another`). Standard library only: knows nothing of agents.

    touched_lines(detail)                    the lines a change took out and put in, by its record's detail
    writers(found, prefixes, since)          {path from its folder: [{gatherer, channel, at, how}]}, `found` the changes
                                             read, by file: [{gatherer, channel, at, how, named, lines}]
    GUESS_SPAN                               how far back before `since` a reader reads the records (seconds)"""
from typing import Any, Dict, FrozenSet, List, Tuple

GUESS_SPAN = 600.0          # seconds: how far apart another actor's change, its call naming the file, may be from a
                            # change no call of an actor's names, to be taken as the one that made it (`_made_by_another`)


def writers(found: Dict[str, List[Dict[str, Any]]], prefixes: List[str], since: float) -> Dict[str, List[Dict[str, Any]]]:
    """The actors that changed each file under one of `prefixes` (folders, each ending "/") since `since`, by the file's
    path from its folder, in the paths' order (a file under folders one inside another is listed by its path from each:
    the same answer in every process, whatever order the folders came in): [{gatherer, channel, at, how}], each actor's
    latest change, the latest first."""
    out: Dict[str, Dict[tuple, dict]] = {}
    for path, changes in found.items():
        for c in changes:
            if c["at"] < since or _made_by_another(c, changes):
                continue
            key = (c["gatherer"], c["channel"])
            for prefix in prefixes:
                if path.startswith(prefix):
                    kept = out.setdefault(path[len(prefix):], {})
                    if key not in kept or c["at"] > kept[key]["at"]:
                        kept[key] = {"gatherer": c["gatherer"], "channel": c["channel"], "at": c["at"], "how": c["how"]}
    return {rel: sorted(by.values(), key=lambda w: -w["at"]) for rel, by in sorted(out.items())}


def touched_lines(detail: Any) -> Tuple[FrozenSet[str], FrozenSet[str]]:
    """The lines a change took out and put in, by its `file_touched` detail (a change's hunks, a file made's lines):
    each stripped, a blank one left out. Neither: not known (a file not seen before, not text)."""
    d = detail if isinstance(detail, dict) else {}
    out, put = set(), set()
    for h in d.get("hunks") or []:
        if isinstance(h, dict):
            out.update(s.strip() for s in h.get("old") or [] if isinstance(s, str) and s.strip())
            put.update(s.strip() for s in h.get("new") or [] if isinstance(s, str) and s.strip())
    put.update(s.strip() for s in d.get("lines") or [] if isinstance(s, str) and s.strip())
    return frozenset(out), frozenset(put)


def _guessed(c: dict) -> bool:
    """Whether change `c` is one no call of its actor's names: the file changed while its command ran (`named`
    false; None, an older record's: not known, taken as named)."""
    return c.get("named") is not None and not c["named"]


def _made_by_another(c: dict, changes: List[dict]) -> bool:
    """Whether change `c`, one no call of its actor's names (`_guessed`), was another actor's: one whose call names
    the file made the same kind of change (a deletion, or else a change) at most GUESS_SPAN seconds from it, its
    lines holding `c`'s -- every line `c` took out among those it took out, every line `c` put in among those it
    put in (taken together, when several made it). Lines not known, on either side: the same kind of change is
    enough. A revert of another actor's change is its own: its lines are the other way round."""
    if not _guessed(c):
        return False
    deleted = c["how"] == "deleted"
    others = [o for o in changes if not _guessed(o) and (o["gatherer"], o["channel"]) != (c["gatherer"], c["channel"])
              and (o["how"] == "deleted") == deleted and abs(o["at"] - c["at"]) <= GUESS_SPAN]
    if not others:
        return False
    out, put = c["lines"]
    if not (out or put) or any(not (o["lines"][0] or o["lines"][1]) for o in others):
        return True
    return out <= frozenset().union(*(o["lines"][0] for o in others)) and put <= frozenset().union(*(o["lines"][1] for o in others))
