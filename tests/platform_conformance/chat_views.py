"""Chat's views through each server, on clones of a copy of a home (DESIGN.md, "Step 15", phase 15.6's check): Chat's
backend's views of a sample of the home's sessions -- @lighthouse/turns' driver (tests/chat_backend.py's Backend), its
pages and bodies asked of the server under test through the system tier (agents.events, agents.event_body), each
agent's own now its agents.now's first item -- made on each server's clone, compared, and timed.

    cd tests && PYTHONPATH=..:. python -m platform_conformance.chat_views --snapshot DIR --out DIR
        [--platform ts ...] [--sessions 40] [--longest 8] [--agents-live]

The sample: the home's `longest` sessions by their events, and the rest of `sessions` at random by a fixed seed. Each
server's clone made as clones.py makes it (a copy no one's processes use, its watches disarmed, the stub in every
harness's place, no live updates). Each view made twice (`cold`: the driver's first of it; `kept`: again, what the
backend keeps read on), at one moment `at` both sides share -> <out>/<platform>-<n>.jsonl ({key, seconds, pages,
view}, the home's folder a placeholder); then compared, the first run with each other one -> <out>/views.txt. Exit 1 if
a view differs. `--agents-live`: the agent service with live updates, the agent layer warm (it follows the log, as
anyone's does), the server under test still without them (step 15.10's comparison). The views hold what the home's
sessions say: <out> is the caller's scratch, never the repository."""

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from .clones import _Page, clone
from .normalise import Norm
from .session import PLATFORMS, platform_named


#: whether the agent service follows the log (--agents-live): None, as the server (no live updates)
AGENTS_LIVE: List[Optional[bool]] = [None]


def sample(home: dict, sessions: int, longest: int) -> List[Tuple[str, str]]:
    """(group, channel) of the `longest` sessions by their events, and the rest of `sessions` at random (seed 15)."""
    every = [(g["name"], a["channel"], int(a.get("events") or 0)) for g in home.get("gatherers") or []
             for a in g.get("agents") or []]
    every.sort(key=lambda x: (-x[2], x[0], x[1]))
    top = every[:longest]
    rest = sorted(x for x in every[longest:] if x[2] > 0)
    picked = top + random.Random(15).sample(rest, min(len(rest), sessions - len(top)))
    return [(g, c) for g, c, _ in picked]


def _nows(page: Any, picked: List[Tuple[str, str]]) -> Dict[str, Any]:
    """Each agent's own now, agents.now's first item: every stream opened at once, as a page's panes open theirs (the
    streams a change woke share one read of the home), then each one's first item, and each cancelled."""
    asked = {channel: page.call("agents.now", {"channel": channel, "group": group}) for group, channel in picked}
    out = {}
    for channel, got in asked.items():
        if "stream" not in got:
            out[channel] = {"refused": got}
            continue
        out[channel] = page.item(got["stream"]).get("now")
        page.panel.say({"cancel": got["stream"]})
    return out


def _view(backend: Any, page: Any, group: str, channel: str, at: float, now: Any) -> Tuple[Any, int]:
    """The driver's view of the agent, each page and body it asks answered by the server (its system tier) -> (the
    view, how many it asked)."""
    backend.n += 1
    rid = backend.n
    backend._send({"op": "view", "at": at, "now": now, "mode": "follow", "from": None, "to": None, "id": rid,
                   "agent": channel})
    asked = 0
    while True:
        line = backend.proc.stdout.readline()
        if not line:
            raise RuntimeError(f"the backend's driver ended (exit {backend.proc.poll()})")
        m = json.loads(line)
        if "ask" in m:
            asked += 1
            args = dict(m.get("args") or {})
            call = "agents.events" if m["call"] == "events" else "agents.event_body"
            got = page.call(call, {**args, "channel": channel, "group": group})
            if "error" in got:
                backend._send({"answer": m["ask"], "error": f"{got['error']}: {got.get('message')}"})
            else:
                backend._send({"answer": m["ask"], "value": got.get("value")})
        elif m.get("id") == rid:
            return ({"error": m["error"]} if "error" in m else m.get("value")), asked


def side(snapshot: str, out: str, platform: str, n: int, picked: List[Tuple[str, str]], at: float) -> str:
    """One server on a clone of its own: Chat's views of `picked` written to <out>/<platform>-<n>.jsonl -> its path."""
    from lighthouse.testing import Platform
    from chat_backend import Backend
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
    d = Platform(live_updates=False, home=home, agents_live=AGENTS_LIVE[0])
    try:
        norm = Norm({home: "<home>", os.path.realpath(home): "<home>"})
        page = _Page(d.port, d.url)
        page.value("home.read", {})                     # (the agent layer's first read of the home, out of the timing)
        with open(path, "w", encoding="utf-8") as fh, Backend() as backend:
            fh.write(json.dumps({"platform": platform, "started_seconds": round(time.time() - started, 2),
                                 "sessions": len(picked)}) + "\n")
            t = time.perf_counter()
            nows = _nows(page, picked)
            took_now = time.perf_counter() - t
            for group, channel in picked:
                now = nows[channel]
                for kind in ("cold", "kept"):
                    t = time.perf_counter()
                    try:
                        view, asked = _view(backend, page, group, channel, at, now)
                    except Exception as exc:  # noqa: BLE001 - said as its view
                        view, asked = {"raised": f"{type(exc).__name__}: {exc}"[:300]}, 0
                    took = time.perf_counter() - t
                    fh.write(json.dumps({"key": f"{group}/{channel}/{kind}", "seconds": round(took, 4),
                                         "now_seconds": round(took_now, 4), "pages": asked,
                                         "view": norm.value(view), "now": norm.value(now)},
                                        ensure_ascii=False) + "\n")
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


def compare(first: str, other: str) -> List[str]:
    """Each view (and agent's now) that differs between two runs, and the times side by side."""
    from chat_backend import differences
    (h1, a), (h2, b) = _load(first), _load(other)
    out, same = [], 0
    for key in a:
        if key not in b:
            out.append(f"{key}: made by one side alone")
            continue
        found = differences(a[key]["view"] if isinstance(a[key]["view"], dict) else {"v": a[key]["view"]},
                            b[key]["view"] if isinstance(b[key]["view"], dict) else {"v": b[key]["view"]})
        found += [f"now{d}" for d in differences({"now": a[key]["now"]}, {"now": b[key]["now"]})]
        if found:
            out.append(f"{key}: {len(found)} differences: " + "; ".join(found[:5]))
        else:
            same += 1
    out.insert(0, f"{same} of {len(a)} views the same ({h1['sessions']} sessions, cold and kept)")
    for kind in ("cold", "kept"):
        xa = sorted(x["seconds"] for k, x in a.items() if k.endswith(kind))
        xb = sorted(x["seconds"] for k, x in b.items() if k.endswith(kind))
        if xa and xb:
            out.append(f"{kind}: median {xa[len(xa) // 2]:.4f} / {xb[len(xb) // 2]:.4f} s, total {sum(xa):.2f} / "
                       f"{sum(xb):.2f} s")
    na = [x["now_seconds"] for x in a.values()][:1]
    nb = [x["now_seconds"] for x in b.values()][:1]
    if na and nb:
        out.append(f"agents.now's first items, every session's streams at once: {na[0]:.2f} / {nb[0]:.2f} s")
    out.append(f"started: {h1['started_seconds']} s / {h2['started_seconds']} s")
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m platform_conformance.chat_views", description=__doc__.split("\n\n")[0])
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--platform", action="append")
    ap.add_argument("--sessions", type=int, default=40)
    ap.add_argument("--longest", type=int, default=8)
    ap.add_argument("--agents-live", action="store_true")
    a = ap.parse_args(argv)
    AGENTS_LIVE[0] = True if a.agents_live else None
    platforms = a.platform or ["ts", "ts"]
    for p in platforms:
        why = platform_named(p)
        if why:
            print(why, file=sys.stderr)
            return 2
    os.makedirs(a.out, exist_ok=True)
    snapshot, out = os.path.abspath(a.snapshot), os.path.abspath(a.out)
    picked_file = os.path.join(out, "sessions.json")
    if os.path.exists(picked_file):                     # (the same sample for every run into this folder)
        with open(picked_file) as fh:
            kept = json.load(fh)
        picked, at = [tuple(x) for x in kept["picked"]], kept["at"]
    else:
        picked, at = None, time.time()
    runs = []
    for n, p in enumerate(platforms):
        if picked is None:                              # the sample: of the first side's home, as it lists it
            picked = _sample_of(snapshot, out, p, a.sessions, a.longest)
            with open(picked_file, "w") as fh:
                json.dump({"picked": picked, "at": at}, fh)
        t = time.time()
        runs.append(side(snapshot, out, p, n, picked, at))
        print(f"{p} ({n}): {len(picked)} sessions' views in {time.time() - t:.0f} s -> {runs[-1]}", flush=True)
    failed = False
    with open(os.path.join(out, "views.txt"), "w", encoding="utf-8") as fh:
        for other in runs[1:]:
            said = [f"{os.path.basename(runs[0])} / {os.path.basename(other)}"] + compare(runs[0], other)
            fh.write("\n".join(said) + "\n\n")
            print("\n".join(said[:40]))
            failed |= not said[1].startswith(f"{len(picked) * 2} of")
    return 1 if failed else 0


def _sample_of(snapshot: str, out: str, platform: str, sessions: int, longest: int) -> List[Tuple[str, str]]:
    """The sample, of the home as a platform on a clone of it lists it."""
    from lighthouse.testing import Platform
    home = clone(snapshot, os.path.join(out, "home-sample"))
    keep = os.environ.get("LIGHTHOUSE_HOME")
    os.environ.update({"LIGHTHOUSE_HOME": home, "LIGHTHOUSE_STUB_HARNESS": "1", "LIGHTHOUSE_APPS_INDEX": ""})
    os.environ.pop("LIGHTHOUSE_TEST_SERVER", None)
    d = Platform(live_updates=False, home=home)
    try:
        return sample(d.get("/api/home"), sessions, longest)
    finally:
        d.close()
        if keep is None:
            os.environ.pop("LIGHTHOUSE_HOME", None)
        else:
            os.environ["LIGHTHOUSE_HOME"] = keep
        subprocess.run(["chmod", "-R", "u+w", home], check=False)
        shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
