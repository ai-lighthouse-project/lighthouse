"""The whole comparison on a home's clones (DESIGN.md, "Step 15", phase 15.10): clones.py's reads and more, each server
on a clone of its own, several passes; and memory, a page's wait and the event loop under the home's load.

    cd tests && PYTHONPATH=.. python -m platform_conformance.side_by_side --snapshot DIR --out DIR
        [--platform ts ...] [--agents N] [--passes P] [--busy SECONDS] [--clients K] [--keep]

Each side: clones.py's clone of the snapshot (never written); the harness's Platform on it -- its agent service with
live updates (the agent layer following the log and keeping what it read: warm, as anyone's is) and the server under
test without them (no actor adopted, no schedule run, no backend started of its own), the stub in every harness's
place. Then, in one order:

  the reads, `passes` times over (pass 1 cold, the others warm), each normalised and timed -- clones.py's (the home,
    home.read, home.watch per field, apps.list, the catalog, the requests, config.read; each group's apps, events and
    tasks; each sampled agent's state, detail, transcript, history, events and tasks; platform_ls and `lighthouse actors
    folders` of those the platform runs) and the page's and panels' calls beside them: ui.all_actors; each sampled
    agent's agents.view (its first three items: the agent as the home lists it, its harness's facts, its
    detail), agents.now and agents.watch_events (their first items), its MCP tools/list (/mcp/<actor>, as
    a harness lists its tools), docs.listing of its folder; the Monitor's cards of the sample (its backend's `cards`,
    six actors a request, as its panel asks); each app instance the home has open, through a panel of its own
    (instances.list, settings.get, data.folder), where its app is here
  its process the while: resident memory (ps, every second); a page's wait -- a cheap request's time, GET
    /manifest.webmanifest every 200 ms, what a page waits on while the platform works; and, the TypeScript platform's
    own, its event loop's delay (GET /_test/process, the control route)
  busy (--busy S): S seconds of `clients` pages at once, each asking home.read, apps.list and a sampled agent's state
    and events over and over -- each call's time, and the same measures

-> <out>/<platform>-<n>.jsonl (each read: key, kind, pass, seconds, answer) and <out>/<platform>-<n>-process.json;
compared, the first run with each other one, pass by pass -> <out>/compare.txt: the reads whose answers differ, each
kind's cold and warm median and 95th percentile side by side, the process measures. The answers hold the home's data:
each .jsonl is removed once compared (--keep: kept). Exit 1 if any answer differs."""

import argparse
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import threading
import time
import types
import urllib.request
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .clones import Read, _Page, _first, clone, reads as clone_reads, sample
from .normalise import Norm, same
from .session import PLATFORMS, platform_named

MONITOR_BATCH = 6       # the Monitor's panel asks its backend for six actors' cards at a time (app.tsx's BATCH)


def reads(d: Any, page: Any, agents: List[Tuple[str, str, bool]], home: dict, passes_rounds: int) -> Iterator[Read]:
    """Every read of a pass (module doc), in one order."""
    yield from clone_reads(d, page, agents, passes_rounds)
    yield "ui.all_actors", "ui.all_actors", lambda: _first(page, "ui.all_actors", {})
    cwd = {a["channel"]: a.get("cwd") or "" for g in home.get("gatherers") or [] for a in g.get("agents") or []}
    for g, c, _ in agents:
        of = {"group": g, "channel": c}
        yield f"agent/{c}/view", "agents.view", \
            lambda of=of: _items(page, "agents.view", {**of, "actor": True, "detail": True}, 3)
        yield f"agent/{c}/now", "agents.now", lambda c=c: _first(page, "agents.now", {"channel": c})
        yield f"agent/{c}/watch_events", "agents.watch_events", \
            lambda of=of: _first(page, "agents.watch_events", {**of, "limit": 200})
        yield f"agent/{c}/mcp", "mcp tools/list", lambda c=c: _mcp(d, c)
        if cwd.get(c):
            yield f"agent/{c}/docs", "docs.listing", \
                lambda c=c: page.call("docs.listing", {"dir": cwd[c], "root": cwd[c]})
    asks = [[g, c, cwd.get(c) or None] for g, c, _ in agents]
    for i in range(0, len(asks), MONITOR_BATCH):
        batch = asks[i:i + MONITOR_BATCH]
        yield f"monitor/cards/{i // MONITOR_BATCH}", "the Monitor's cards", \
            lambda batch=batch: d.app_ask("monitor", None, "POST", "cards", {"actors": batch})[1]
    apps_here = {a["name"] for a in d.get("/api/apps").get("apps") or []}
    for iid, inst in sorted((home.get("instances") or {}).items()):
        app = (inst or {}).get("app")
        if app not in apps_here:
            continue
        one = types.SimpleNamespace(app=app, gatherer=inst.get("gatherer") or "", id=iid)
        yield f"instance/{iid}/panel", "a panel's calls", lambda one=one: _panel_calls(d, one)


def _items(page: Any, call: str, args: dict, n: int, wait: float = 10.0) -> Any:
    """A stream's first `n` items (fewer where no more come in `wait` seconds), then cancelled."""
    got = page.call(call, args)
    if "stream" not in got:
        return got
    panel = page.panel
    was, panel.timeout = panel.timeout, wait
    out = []
    try:
        for _ in range(n):
            try:
                out.append(page.item(got["stream"]))
            except AssertionError:
                break
    finally:
        panel.timeout = was
    panel.say({"cancel": got["stream"]})
    return out


def _mcp(d: Any, actor: str) -> Any:
    """MCP's tools/list at /mcp/<actor>, as a harness lists its tools (after its initialize)."""
    accept = {"Accept": "application/json, text/event-stream"}
    d.ask("POST", f"/mcp/{actor}", {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "compare", "version": "1"}}},
        headers=accept)
    status, got, _ = d.ask("POST", f"/mcp/{actor}", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                           headers=accept)
    return [status, got]


def _panel_calls(d: Any, inst: Any) -> Any:
    """A panel of the instance's app, its calls on opening: instances.list, settings.get, data.folder."""
    from lighthouse.testing import Panel
    p = Panel(d, inst.app, inst, timeout=60)
    try:
        return {call: p.call(call, {}) for call in ("instances.list", "settings.get", "data.folder")}
    finally:
        p.close()


# -- its process the while

class Watch:
    """The server's process measured while it works (module doc): its memory, a page's wait, its event loop's delay --
    each said by phase."""

    def __init__(self, d: Any, platform: str):
        self.d, self.platform = d, platform
        self.phase = "start"
        self.rss: Dict[str, List[int]] = {}
        self.waits: Dict[str, List[float]] = {}
        self.loop: Dict[str, Any] = {}
        self.done = threading.Event()
        self.threads = [threading.Thread(target=self._memory, daemon=True),
                        threading.Thread(target=self._wait, daemon=True)]
        for t in self.threads:
            t.start()

    def _memory(self) -> None:
        while not self.done.is_set():
            try:
                kb = int(subprocess.run(["ps", "-o", "rss=", "-p", str(self.d.pid)], capture_output=True,
                                        text=True, timeout=10).stdout.strip() or 0)
                if kb:
                    self.rss.setdefault(self.phase, []).append(kb)
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            self.done.wait(1.0)

    def _wait(self) -> None:
        url = self.d.url.rstrip("/") + "/manifest.webmanifest"
        while not self.done.is_set():
            t = time.perf_counter()
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    r.read()
                self.waits.setdefault(self.phase, []).append(time.perf_counter() - t)
            except OSError:
                pass
            self.done.wait(0.2)

    def loop_now(self, reset: bool = True) -> Optional[dict]:
        """The TypeScript platform's event loop's delay since it was last reset (its control route), or None."""
        if self.platform != "ts":
            return None
        try:
            return self.d.get("/_test/process" + ("?reset=1" if reset else ""))
        except (OSError, AssertionError, ValueError):
            return None

    def enter(self, phase: str) -> None:
        got = self.loop_now()
        if got is not None:
            self.loop[self.phase] = got
        self.phase = phase

    def close(self) -> dict:
        self.enter("end")
        self.done.set()
        for t in self.threads:
            t.join(5)
        return {"rss_mb": {p: _q([kb / 1024 for kb in xs]) for p, xs in self.rss.items()},
                "wait_ms": {p: _q([s * 1000 for s in xs]) for p, xs in self.waits.items()},
                "loop": self.loop}


def _q(xs: List[float]) -> Optional[dict]:
    if not xs:
        return None
    xs = sorted(xs)
    p95 = xs[min(len(xs) - 1, int(len(xs) * .95))]
    return {"n": len(xs), "median": round(xs[len(xs) // 2], 2), "p95": round(p95, 2), "max": round(xs[-1], 2),
            "mean": round(statistics.fmean(xs), 2)}


def busy(d: Any, agents: List[Tuple[str, str, bool]], seconds: float, clients: int) -> Dict[str, Any]:
    """`clients` pages at once for `seconds`, each asking over and over (module doc) -> each call's times, by kind."""
    took: Dict[str, List[float]] = {}
    failed: Dict[str, int] = {}
    lock = threading.Lock()
    end = time.time() + seconds

    def one(k: int) -> None:
        rng = random.Random(k)
        page = _Page(d.port, d.url)
        try:
            while time.time() < end:
                g, c, _ = rng.choice(agents)
                kind, make = rng.choice([
                    ("home.read", lambda: page.value("home.read", {})),
                    ("apps.list", lambda: page.value("apps.list", {})),
                    ("agents.state", lambda c=c: page.call("agents.state", {"channel": c})),
                    ("agents.events", lambda g=g, c=c: page.call("agents.events", {"group": g, "channel": c,
                                                                                   "limit": 200}))])
                t = time.perf_counter()
                try:
                    make()
                except Exception:  # noqa: BLE001 - counted
                    with lock:
                        failed[kind] = failed.get(kind, 0) + 1
                    continue
                with lock:
                    took.setdefault(kind, []).append(time.perf_counter() - t)
        finally:
            page.close()
    threads = [threading.Thread(target=one, args=(k,), daemon=True) for k in range(clients)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(seconds + 600)
    return {"calls_ms": {k: _q([s * 1000 for s in xs]) for k, xs in took.items()}, "failed": failed}


def side(snapshot: str, out: str, platform: str, n: int, agents_n: Optional[int], passes: int, busy_s: float,
         clients: int) -> Tuple[str, str]:
    """One server on a clone of its own (module doc) -> (its reads' .jsonl, its process's .json)."""
    from lighthouse.testing import Platform
    home = clone(snapshot, os.path.join(out, f"home-{platform}-{n}"))
    scratch = os.path.join(out, f"scratch-{platform}-{n}")
    os.makedirs(scratch, exist_ok=True)
    keep = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", "LIGHTHOUSE_TEST_SERVER", "LIGHTHOUSE_STUB_HARNESS",
                                           "CLAUDE_CONFIG_DIR", "CODEX_HOME", "LIGHTHOUSE_APPS_INDEX")}
    os.environ.update({"LIGHTHOUSE_HOME": home, "LIGHTHOUSE_STUB_HARNESS": "1", "LIGHTHOUSE_APPS_INDEX": "",
                       "CLAUDE_CONFIG_DIR": os.path.join(scratch, "claude"),
                       "CODEX_HOME": os.path.join(scratch, "codex")})
    for k in ("LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_LOG_SOCKET", "LIGHTHOUSE_CONTEXT_SOCKET", "LIGHTHOUSE_SUPERVISOR",
              "LIGHTHOUSE_SUPERVISOR_TOKEN", "ANTHROPIC_BASE_URL"):
        os.environ.pop(k, None)
    command = PLATFORMS[platform]
    if command:
        import shlex
        os.environ["LIGHTHOUSE_TEST_SERVER"] = shlex.join(command)
    else:
        os.environ.pop("LIGHTHOUSE_TEST_SERVER", None)
    path = os.path.join(out, f"{platform}-{n}.jsonl")
    process_path = os.path.join(out, f"{platform}-{n}-process.json")
    started = time.time()
    d = Platform(live_updates=False, agents_live=True, home=home)
    watch = Watch(d, platform)
    measured: Dict[str, Any] = {"platform": platform, "listening_seconds": round(time.time() - started, 2)}
    try:
        norm = Norm({home: "<home>", os.path.realpath(home): "<home>"})
        page = _Page(d.port, d.url)
        t = time.perf_counter()
        whole = d.get("/api/home")
        measured["first_home_seconds"] = round(time.perf_counter() - t, 2)
        picked = sample(whole, agents_n)
        measured.update(agents=len(picked), groups=len(whole.get("gatherers") or []),
                        actors=sum(len(g.get("agents") or []) for g in whole.get("gatherers") or []),
                        instances=len(whole.get("instances") or {}))
        with open(path, "w", encoding="utf-8") as fh:
            for p in range(1, passes + 1):
                watch.enter(f"pass {p}")
                t0 = time.time()
                for key, kind, make in reads(d, page, picked, whole, 1):
                    t = time.perf_counter()
                    try:
                        got = make()
                    except Exception as exc:  # noqa: BLE001 - said as its answer
                        got = {"raised": f"{type(exc).__name__}: {exc}"[:300]}
                    took = time.perf_counter() - t
                    fh.write(json.dumps({"key": key, "kind": kind, "pass": p, "seconds": round(took, 5),
                                         "answer": norm.value(got)}, ensure_ascii=False) + "\n")
                measured[f"pass {p} seconds"] = round(time.time() - t0, 1)
        page.close()
        if busy_s > 0:
            watch.enter("busy")
            measured["busy"] = busy(d, picked, busy_s, clients)
        measured["process"] = watch.close()
    finally:
        if not watch.done.is_set():
            watch.done.set()
        d.close()
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        subprocess.run(["chmod", "-R", "u+w", home], check=False)
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)
    with open(process_path, "w", encoding="utf-8") as fh:
        json.dump(measured, fh, indent=1)
    return path, process_path


def _load(path: str) -> Dict[Tuple[int, str], dict]:
    with open(path, encoding="utf-8") as fh:
        return {(x["pass"], x["key"]): x for x in (json.loads(line) for line in fh if line.strip())}


def compare(first: str, other: str) -> Tuple[List[str], List[str]]:
    """(each read whose answer differs, pass by pass; each kind's cold and warm times side by side) of two runs."""
    a, b = _load(first), _load(other)
    diffs = []
    for key in list(a) + [k for k in b if k not in a]:
        if key not in a or key not in b:
            diffs.append(f"pass {key[0]} {key[1]}: read by one side alone")
            continue
        d = same(a[key]["answer"], b[key]["answer"])
        if d:
            diffs.append(f"pass {key[0]} {key[1]}: {d}")
    kinds: Dict[Tuple[str, bool], Tuple[List[float], List[float]]] = {}
    for key, x in a.items():
        if key in b:
            ka, kb = kinds.setdefault((x["kind"], key[0] > 1), ([], []))
            ka.append(x["seconds"])
            kb.append(b[key]["seconds"])
    times = [f"{'kind (ms)':<28}{'':>6}{'n':>5}  {'median':>17}  {'p95':>17}  {'total (s)':>15}"]
    for (kind, warm), (xa, xb) in sorted(kinds.items()):
        qa, qb = _q([s * 1000 for s in xa]), _q([s * 1000 for s in xb])
        times.append(f"{kind:<28}{'warm' if warm else 'cold':>6}{len(xa):>5}  {qa['median']:8.2f} / {qb['median']:7.2f}"
                     f"  {qa['p95']:8.2f} / {qb['p95']:7.2f}  {sum(xa):6.1f} / {sum(xb):6.1f}")
    return diffs, times


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m platform_conformance.side_by_side",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--platform", action="append")
    ap.add_argument("--agents", default="40")
    ap.add_argument("--passes", type=int, default=3)
    ap.add_argument("--busy", type=float, default=60.0)
    ap.add_argument("--clients", type=int, default=8)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args(argv)
    platforms = a.platform or ["ts", "ts"]
    for p in platforms:
        why = platform_named(p)
        if why:
            print(why, file=sys.stderr)
            return 2
    os.makedirs(a.out, exist_ok=True)
    agents = None if a.agents == "all" else int(a.agents)
    runs = []
    for n, p in enumerate(platforms):
        t = time.time()
        runs.append(side(os.path.abspath(a.snapshot), os.path.abspath(a.out), p, n, agents, a.passes, a.busy,
                         a.clients))
        print(f"{p} ({n}): done in {time.time() - t:.0f} s -> {runs[-1][1]}", flush=True)
    failed = False
    with open(os.path.join(a.out, "compare.txt"), "w", encoding="utf-8") as fh:
        for other in runs[1:]:
            diffs, times = compare(runs[0][0], other[0])
            said = [f"{os.path.basename(runs[0][0])} / {os.path.basename(other[0])}: {len(diffs)} answers differ"]
            listed = [f"  {x}" for x in diffs[:300]]
            fh.write("\n".join(said + listed + times) + "\n\n")
            print("\n".join(said + listed[:40] + times), flush=True)
            failed |= bool(diffs)
        for _, process in runs:
            with open(process, encoding="utf-8") as pf:
                fh.write(pf.read() + "\n")
    if not a.keep:
        for path, _ in runs:
            os.remove(path)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
