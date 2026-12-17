"""Both servers on clones of a copy of a home (DESIGN.md, "Step 15", 6.4; phase 15.10): every read of the platform's
made of each, on a clone of its own under a supervisor of its own, and compared -- the same answers, no slower.

    cd tests && PYTHONPATH=.. python -m platform_conformance.clones --snapshot DIR --out DIR
        [--platform ts ...] [--agents N | --agents all] [--rounds R]

`--snapshot`: a copy of a home, never written (step 22's: every database copied with VACUUM INTO, every other file an
APFS clone, the live processes' run/ left out); `--platform`, again for each server (one alone, twice: the tool's own
check that two clones answer alike); `--agents`, how many of the home's agents are read one by one (a fixed sample;
"all"); `--rounds`, how many times each home-wide read is timed.

For each server: the snapshot cloned (cp -c -R, made writable), marked a copy (copy.json), its watches disarmed (every
unfired one in agents/agents.db marked fired: none fires on the clone), its apps' ports forgotten (app_ports.json: the
live home's apps hold them); then the harness's Platform on it -- its supervisor, log service, agent service and the
server under test, no live updates (no actor adopted, no schedule run), the stub in every harness's place (no real
harness resumed: CLAUDE_CONFIG_DIR and CODEX_HOME a scratch folder's) -- and its reads made, in one order:

    the home      GET /api/home and home.read (each timed `rounds` times), home.watch's first item for each of the
                  home's fields (its topics), apps.list, the app catalog, the agents' requests, ag's settings
    each group    its apps and instances (GET /api/apps?gatherer=), its events after row 0 (light), its tasks
    each agent    (the sample) its state, detail, transcript, history, a page of its events, its tasks
    each agent the platform runs (the sample's)  `platform_ls` at the top and `lighthouse actors folders`

Each answer normalised (normalise.py) and timed -> <out>/<platform>-<n>.jsonl ({key, kind, seconds, answer}); then
compared, the first run with each other one -> <out>/compare.txt: the keys whose answers differ, where, and each kind's
median and 95th percentile seconds side by side. Exit 1 if any answer differs."""

import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import time
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from .normalise import Norm, same
from .session import PLATFORMS, platform_named

Read = Tuple[str, str, Callable[[], Any]]          # (its key, its kind, what makes it)


def clone(snapshot: str, where: str) -> str:
    """A writable APFS clone of `snapshot` at `where`, made a copy no one's processes use (module doc)."""
    if os.path.exists(where):
        subprocess.run(["chmod", "-R", "u+w", where], check=False)
        shutil.rmtree(where)
    subprocess.run(["cp", "-c", "-R", snapshot, where], check=True)
    subprocess.run(["chmod", "-R", "u+w", where], check=True)
    with open(os.path.join(where, "copy.json"), "w") as fh:
        json.dump({"copy of": os.path.abspath(snapshot), "for": "step 15's clone comparison", "at": time.time()}, fh)
    db = os.path.join(where, "agents", "agents.db")
    if os.path.exists(db):
        conn = sqlite3.connect(db)
        try:
            conn.execute("UPDATE watches SET fired = 1 WHERE fired = 0")
            conn.commit()
        except sqlite3.OperationalError:            # (no watches table: none to disarm)
            pass
        finally:
            conn.close()
    for name in ("app_ports.json", "address.json"):
        if os.path.exists(os.path.join(where, name)):
            os.remove(os.path.join(where, name))
    shutil.rmtree(os.path.join(where, "run"), ignore_errors=True)
    return where


def reads(d: Any, page: Any, agents: Any, rounds: int) -> Iterator[Read]:
    """Every read the comparison makes of platform `d` (module doc), in one order; `page` its system tier's
    connection; `agents` the sample of (group, channel, runs-here)."""
    home = d.get("/api/home")
    for r in range(rounds):
        yield f"home/{r}", "/api/home", lambda: d.get("/api/home")
        yield f"home.read/{r}", "home.read", lambda: page.value("home.read", {})
    for topic in sorted(home):
        yield f"home.watch/{topic}", "home.watch", lambda t=topic: _first(page, "home.watch", {"topics": [t]})
    yield "apps.list", "apps.list", lambda: page.value("apps.list", {})
    yield "catalog", "/api/apps/catalog", lambda: d.get("/api/apps/catalog")
    yield "requests", "/api/apps/requests", lambda: d.get("/api/apps/requests")
    yield "config", "config.read", lambda: page.value("config.read", {})
    for g in sorted(x["name"] for x in home.get("gatherers") or []):
        yield f"group/{g}/apps", "/api/apps?gatherer", lambda g=g: d.get(f"/api/apps?gatherer={g}")
        yield f"group/{g}/events", "agents.group_events", \
            lambda g=g: page.call("agents.group_events", {"group": g, "limit": 200})
        yield f"group/{g}/tasks", "agents.tasks", lambda g=g: page.call("agents.tasks", {"group": g})
    for g, c, here in agents:
        of = {"group": g, "channel": c}
        yield f"agent/{c}/state", "agents.state", lambda c=c: page.call("agents.state", {"channel": c})
        yield f"agent/{c}/detail", "agents.detail", lambda of=of: page.call("agents.detail", of)
        yield f"agent/{c}/transcript", "agents.transcript", lambda of=of: page.call("agents.transcript", of)
        yield f"agent/{c}/history", "agents.history", \
            lambda of=of: page.call("agents.history", {**of, "first": 1, "last": 200})
        yield f"agent/{c}/events", "agents.events", lambda of=of: page.call("agents.events", {**of, "limit": 200})
        yield f"agent/{c}/tasks", "agents.tasks", lambda of=of: page.call("agents.tasks", of)
        if here:
            yield f"agent/{c}/platform_ls", "platform_ls", lambda c=c: d.post(
                "/api/apps/agent/call", {"actor": c, "tool": "platform_ls", "args": {"path": ""}})
            yield f"agent/{c}/actors", "lighthouse actors folders", \
                lambda c=c: d.post("/api/apps/agent/call", {"actor": c, "tool": "actors_folders", "args": {}})


class _Page:
    """The page's own connection to the platform, opened again when it went (a socket left unread while a slow read
    of another kind ran, its pings unanswered, is closed by the platform)."""

    def __init__(self, port: int, url: str):
        self.port, self.url, self.s = port, url, None

    def _open(self) -> Any:
        if self.s is None:
            from lighthouse.testing.system import System
            self.s = System(self.port, self.url, timeout=300)
        return self.s

    def _again(self, fn: Callable[[Any], Any]) -> Any:
        try:
            return fn(self._open())
        except (OSError, ConnectionError, AssertionError):
            self.close()
            return fn(self._open())

    def call(self, name: str, args: dict) -> dict:
        return self._again(lambda s: s.call(name, args))

    def value(self, name: str, args: dict) -> Any:
        return self._again(lambda s: s.value(name, args))

    @property
    def panel(self) -> Any:
        return self._open().panel

    def item(self, stream: int) -> Any:
        return self._open().item(stream)

    def close(self) -> None:
        if self.s is not None:
            try:
                self.s.close()
            except OSError:
                pass
            self.s = None


def _first(page: Any, call: str, args: dict) -> Any:
    got = page.call(call, args)
    if "stream" not in got:
        return got
    item = page.item(got["stream"])
    page.panel.say({"cancel": got["stream"]})
    return item


def sample(home: dict, n: Optional[int]) -> List[Tuple[str, str, bool]]:
    """The agents read one by one: (group, channel, whether the platform runs it) -- every one, or `n` of them by a
    fixed seed, those the platform runs among them where there are."""
    every = sorted((g["name"], a["channel"], bool(a.get("session"))) for g in home.get("gatherers") or []
                   for a in g.get("agents") or [])
    if n is None or n >= len(every):
        return every
    rng = random.Random(15)
    ran = [a for a in every if a[2]]
    picked = rng.sample(ran, min(len(ran), n // 4)) if ran else []
    rest = [a for a in every if a not in picked]
    return sorted(picked + rng.sample(rest, n - len(picked)))


def side(snapshot: str, out: str, platform: str, n: int, agents: Optional[int], rounds: int) -> str:
    """One server on a clone of its own (module doc): its reads written to <out>/<platform>-<n>.jsonl -> that path."""
    from lighthouse.testing import Platform
    home = clone(snapshot, os.path.join(out, f"home-{platform}-{n}"))
    scratch = os.path.join(out, f"scratch-{platform}-{n}")
    os.makedirs(scratch, exist_ok=True)
    keep = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", "LIGHTHOUSE_TEST_SERVER", "LIGHTHOUSE_STUB_HARNESS",
                                           "CLAUDE_CONFIG_DIR", "CODEX_HOME", "LIGHTHOUSE_APPS_INDEX")}
    os.environ.update({"LIGHTHOUSE_HOME": home, "LIGHTHOUSE_STUB_HARNESS": "1", "LIGHTHOUSE_APPS_INDEX": "",
                       "CLAUDE_CONFIG_DIR": os.path.join(scratch, "claude"), "CODEX_HOME": os.path.join(scratch, "codex")})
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
    started = time.time()
    d = Platform(live_updates=False, home=home)
    try:
        norm = Norm({home: "<home>", os.path.realpath(home): "<home>"})
        page = _Page(d.port, d.url)
        picked = sample(d.get("/api/home"), agents)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"platform": platform, "started_seconds": round(time.time() - started, 2),
                                 "agents": len(picked)}) + "\n")
            for key, kind, make in reads(d, page, picked, rounds):
                t = time.perf_counter()
                try:
                    got = make()
                except Exception as exc:  # noqa: BLE001 - said as its answer
                    got = {"raised": f"{type(exc).__name__}: {exc}"[:300]}
                took = time.perf_counter() - t
                fh.write(json.dumps({"key": key, "kind": kind, "seconds": round(took, 4),
                                     "answer": norm.value(got)}, ensure_ascii=False) + "\n")
        page.close()
    finally:
        d.close()
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        subprocess.run(["chmod", "-R", "u+w", home], check=False)
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(scratch, ignore_errors=True)
    return path


def _load(path: str) -> Tuple[dict, Dict[str, dict]]:
    with open(path, encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh if x.strip()]
    return lines[0], {x["key"]: x for x in lines[1:]}


def _quantiles(xs: List[float]) -> Tuple[float, float]:
    xs = sorted(xs)
    return xs[len(xs) // 2], xs[min(len(xs) - 1, int(len(xs) * 0.95))]


def compare(first: str, other: str) -> Tuple[List[str], List[str]]:
    """(each read whose answer differs, each kind's times side by side) of two runs."""
    (h1, a), (h2, b) = _load(first), _load(other)
    diffs = []
    for key in list(a) + [k for k in b if k not in a]:
        if key not in a or key not in b:
            diffs.append(f"{key}: read by one side alone")
            continue
        d = same(a[key]["answer"], b[key]["answer"])
        if d:
            diffs.append(f"{key}: {d}")
    kinds: Dict[str, Tuple[List[float], List[float]]] = {}
    for key, x in a.items():
        if key in b:
            ka, kb = kinds.setdefault(x["kind"], ([], []))
            ka.append(x["seconds"])
            kb.append(b[key]["seconds"])
    times = [f"started: {h1['started_seconds']} s / {h2['started_seconds']} s ({h1['agents']} agents read)",
             f"{'kind':<26}{'n':>5}  {'median':>16}  {'p95':>16}"]
    for kind, (xa, xb) in sorted(kinds.items()):
        (ma, pa), (mb, pb) = _quantiles(xa), _quantiles(xb)
        times.append(f"{kind:<26}{len(xa):>5}  {ma:7.4f} / {mb:7.4f}  {pa:7.4f} / {pb:7.4f}")
    return diffs, times


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m platform_conformance.clones", description=__doc__.split("\n\n")[0])
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--platform", action="append")
    ap.add_argument("--agents", default="40")
    ap.add_argument("--rounds", type=int, default=3)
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
        runs.append(side(os.path.abspath(a.snapshot), os.path.abspath(a.out), p, n, agents, a.rounds))
        print(f"{p} ({n}): read in {time.time() - t:.0f} s -> {runs[-1]}", flush=True)
    failed = False
    with open(os.path.join(a.out, "compare.txt"), "w", encoding="utf-8") as fh:
        for other in runs[1:]:
            diffs, times = compare(runs[0], other)
            said = [f"{os.path.basename(runs[0])} / {os.path.basename(other)}: {len(diffs)} answers differ"]
            said += [f"  {x}" for x in diffs[:200]] + times
            fh.write("\n".join(said) + "\n\n")
            print("\n".join(said[:30] + times if len(said) > 30 else said))
            failed |= bool(diffs)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
