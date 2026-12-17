"""What keeping the home costs on a big home (big_home.py's, or a copy of a real one), measured two ways. Run by hand, not
by the suite:

    python tests/probe/home_speed.py reads HOME [--group G] [--out FILE]
    python tests/probe/home_speed.py server HOME --port P [--group G] [--idle 60] [--out FILE]

`reads`: the agent layer's read functions alone, in this process, on HOME (Lighthouse's home, ag's in its ag/) -- nothing
written there, nothing started on it but a follower of its log, kept in memory (so a copy of a real home can be read):
the log followed from its start (what a daemon does once), one whole read of the group (`gatherer_actors`), the home's
first read kept between reads and the one after (nothing changed), each told of one channel changed (its longest one,
and a short one), and the home's agents read whole as the background refresh did (`Kept._refresh`, where there is one).

`server`: a platform on HOME at port P (the agent service it reaches started first, ended with it): its first /api/home from its
start, and again once warm (WARM_READS of them, with the server's and the daemon's CPU for each); the page's `home.watch`, its first item; the server's and the daemon's CPU over `--idle`
seconds with that watch open; an event of the group's longest session stored as ag's hook stores it, until the watch
brings the change; and a name given to an actor (agents.rename, on the page's own connection: written through the daemon's writer, as Chat's message
is) until it is stored, and until the watch brings it. HOME is written to: big_home.py's, never a real one."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PATHS = [ROOT, os.path.join(ROOT, "lighthouse", "sdk")]


def _biggest(conn) -> str:
    rows = conn.execute("SELECT e.payload_json FROM events e JOIN event_types t USING (event_type_id) "
                        "WHERE t.name = 'group' ORDER BY e.row_id").fetchall()
    return rows and max(((g, n) for g, n in _count(rows).items()), key=lambda x: x[1])[0]


def _count(rows):
    out = {}
    for (raw,) in rows:
        try:
            out[json.loads(raw).get("group")] = out.get(json.loads(raw).get("group"), 0) + 1
        except (ValueError, AttributeError):
            pass
    return out


def _longest(conn, channels) -> list:
    """The channels by their events, most first."""
    got = conn.execute("SELECT ifnull(p_channel, ''), count(*) FROM events WHERE p_channel IS NOT NULL GROUP BY 1").fetchall()
    return [ch for ch, _ in sorted(((c, n) for c, n in got if c in channels), key=lambda x: -x[1])]


def _timed(fn, *args):
    t = time.perf_counter()
    got = fn(*args)
    return round(time.perf_counter() - t, 3), got


def reads(home: str, group: str = "", write: bool = False) -> dict:
    os.environ["LIGHTHOUSE_HOME"] = home                  # Lighthouse's home, ag's in its ag/
    os.environ["LIGHTHOUSE_HOME"] = os.path.join(home)
    sys.path[:0] = PATHS
    from lighthouse.agents.knowledge.agents import placement
    from lighthouse.agents.knowledge.agents import home as view_home
    from lighthouse.agents.execution.harnesses import registry
    from lighthouse.agents.knowledge.state import follow
    out = {}
    follower = follow.Follower(keep=False, info=registry.info)
    out["follow_from_start_s"], _ = _timed(follower.catch_up)
    follow._started = follower                         # as the daemon's: the home's reads take their states from it
    from lighthouse.agents import db as store
    conn = store.group_db(group or "x")
    group = group or _biggest(conn)
    members = placement.members(conn, group)
    order = _longest(conn, members or set())
    conn.close()
    out["group"], out["actors"] = group, len(members or ())
    out["group_read_whole_s"], got = _timed(view_home.group_agents, group, [])
    out["group_read_whole_again_s"], got = _timed(view_home.group_agents, group, [])
    kept = view_home.Kept()
    out["home_first_s"], h = _timed(view_home.home, [], kept)
    out["home_bytes"] = len(json.dumps(h))
    out["home_again_s"], _ = _timed(view_home.home, [], kept)
    for name, ch in (("long", order[0]), ("short", order[-1])):
        if write:                                      # an event stored, as ag's hook stores it (and tells of it)
            _insert(group, ch, f"probe {name}")
        kept.changed(group, ch, "events")
        out[f"home_{'after_an_event_of' if write else 'told_of'}_its_{name}est_s"], _ = _timed(view_home.home, [], kept)
    refresh = getattr(kept, "_refresh", None)
    if refresh is not None:
        out["background_whole_read_s"], _ = _timed(refresh, group)
    try:
        from lighthouse.agents.knowledge.agents import home_index
    except ImportError:
        home_index = None
    if home_index is not None:                         # a restart: the index read on from its snapshot in agent.db
        home_index.KEEP = True
        home_index.save_all()
        home_index._indexes.clear()
        out["home_first_after_a_restart_s"], _ = _timed(view_home.home, [], view_home.Kept())
    follower.close()
    return out


def _insert(group: str, channel: str, text: str) -> None:
    import io
    from context_lines import serve
    from context_lines import server_for
    serve(server_for(), [json.dumps({"op": "insert", "id": 1, "gatherer": group, "properties": {"channel": channel},
                                     "events": [{"type": "agent_message", "id": f"probe-{time.time()}",
                                                 "payload": {"text": text}, "text": text}]})], io.StringIO())


WARM_READS = 5                  # `server`: the warm reads timed, one after another (the median is `home_warm_s`)


def _cpu(pid: int) -> float:
    """Seconds of CPU the process has had."""
    got = subprocess.run(["ps", "-o", "cputime=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    if not got:
        return 0.0
    parts = [float(p) for p in got.replace("-", ":").split(":")]
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return secs


def server(home: str, port: int, group: str = "", idle: float = 60.0) -> dict:
    os.environ["LIGHTHOUSE_HOME"] = home
    os.environ["LIGHTHOUSE_HOME"] = os.path.join(home)
    sys.path[:0] = PATHS
    env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_AGENT", "ANTHROPIC_BASE_URL")}
    env.update(LIGHTHOUSE_DAEMON_STOPS_WITH_PLATFORM="1", PYTHONPATH=os.pathsep.join(PATHS))
    log = open(os.path.join(os.path.dirname(home), f"platform-{port}.log"), "a")
    out = {}
    began = time.time()
    from lighthouse.cli import supervised           # the platform, and the agent service it reaches over its socket
    agents = subprocess.Popen([sys.executable, "-P", "-m", "lighthouse.agents.service", "--home", home], cwd=ROOT,
                              env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    proc = subprocess.Popen([*supervised.ts_command(), "--home", home, "--port", str(port), "--no-build",
                             "--no-first-run"], cwd=ROOT, env={**env, supervised.PYTHON_ENV: sys.executable},
                            stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    try:
        while True:
            try:
                urllib.request.urlopen(url + "/api/home", timeout=600).read()
                break
            except OSError:
                if proc.poll() is not None or time.time() - began > 900:
                    raise SystemExit("no platform")
                time.sleep(0.2)
        out["first_home_from_start_s"] = round(time.time() - began, 2)
        time.sleep(5)
        daemon = agents.pid
        cpu = _cpu(proc.pid), _cpu(daemon)
        warm = []
        for _ in range(WARM_READS):                    # nothing written meanwhile: what a read costs as it is
            took, body = _timed(lambda: urllib.request.urlopen(url + "/api/home", timeout=600).read())
            warm.append(took)
        out["home_warm_s"] = sorted(warm)[len(warm) // 2]
        out["home_warm_reads_s"] = warm
        out["home_warm_cpu_server_s"] = round((_cpu(proc.pid) - cpu[0]) / WARM_READS, 3)
        out["home_warm_cpu_daemon_s"] = round((_cpu(daemon) - cpu[1]) / WARM_READS, 3)
        out["home_bytes"] = len(body)
        from lighthouse.testing.panel import Panel
        t = time.perf_counter()
        page = Panel(port=port, origin=url, timeout=600)
        stream = page.call("home.watch", {})["stream"]
        page.item(stream)
        out["watch_first_item_s"] = round(time.perf_counter() - t, 3)
        items, lock = [], threading.Lock()

        def follow():
            while True:
                try:
                    got = page.item(stream)
                except Exception:  # noqa: BLE001 - the platform went
                    return
                with lock:
                    items.append((time.perf_counter(), json.dumps(got)))
        threading.Thread(target=follow, daemon=True).start()
        time.sleep(10)
        cpu = _cpu(proc.pid), _cpu(daemon)
        time.sleep(idle)
        out["idle_cpu_server_pct"] = round(100 * (_cpu(proc.pid) - cpu[0]) / idle, 1)
        out["idle_cpu_daemon_pct"] = round(100 * (_cpu(daemon) - cpu[1]) / idle, 1)
        with lock:
            out["idle_watch_items"] = len(items)
        conn = sqlite3.connect(os.path.join(home, "log.db"))
        from lighthouse.agents.knowledge.agents import placement
        from lighthouse.agents import db as store
        g = store.group_db("x")
        group = group or _biggest(g)
        longest = _longest(g, placement.members(g, group))[0]
        g.close()

        def until(mark, test, wait=60.0):
            end = time.perf_counter() + wait
            while time.perf_counter() < end:
                with lock:
                    found = next((at for at, text in items if at > mark and test(text)), None)
                if found is not None:
                    return round(found - mark, 3)
                time.sleep(0.005)
            return None
        from context_lines import serve
        from context_lines import server_for
        import io
        ag = server_for()
        for i in range(3):
            t = time.perf_counter()
            serve(ag, [json.dumps({"op": "insert", "id": i, "gatherer": group, "properties": {"channel": longest},
                                   "events": [{"type": "agent_message", "id": f"probe-{time.time()}",
                                               "payload": {"text": "probe"}, "text": f"probe {i}"}]})], io.StringIO())
            stored = time.perf_counter()               # (ag's own insert, its first in a process slow: its checks)
            out.setdefault("change_stored_s", []).append(round(stored - t, 3))
            out.setdefault("change_to_watch_s", []).append(until(stored, lambda text: longest in text))
            time.sleep(2)
        for i in range(3):
            name = f"probe name {i} {time.time()}"
            top = conn.execute("SELECT max(row_id) FROM events").fetchone()[0]
            t = time.perf_counter()
            from lighthouse.testing.system import System    # (PATHS: this checkout's)
            with System(int(url.rstrip("/").rsplit(":", 1)[1]), timeout=120) as page:   # agents.rename, as the page
                page.value("agents.rename", {"group": group, "channel": longest, "name": name})
            out.setdefault("name_answered_s", []).append(round(time.perf_counter() - t, 3))
            while not conn.execute("SELECT 1 FROM events WHERE row_id > ? AND payload_json LIKE ? LIMIT 1",
                                   (top, f"%{name}%")).fetchone():
                time.sleep(0.005)
            out.setdefault("name_stored_s", []).append(round(time.perf_counter() - t, 3))
            out.setdefault("name_to_watch_s", []).append(until(t, lambda text: name in text))
            time.sleep(2)
        conn.close()
        page.close()
    finally:
        for p in (proc, agents):
            p.terminate()
            try:
                p.wait(30)
            except subprocess.TimeoutExpired:
                p.kill()
        log.close()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("mode", choices=("reads", "server"))
    ap.add_argument("home")
    ap.add_argument("--group", default="")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--idle", type=float, default=60.0)
    ap.add_argument("--write", action="store_true", help="reads: an event stored in the group's longest and shortest "
                    "sessions before each read after a change (never on a real home's copy)")
    ap.add_argument("--out")
    a = ap.parse_args()
    home = os.path.abspath(a.home)
    got = reads(home, a.group, a.write) if a.mode == "reads" else server(home, a.port, a.group, a.idle)
    print(json.dumps(got, indent=1))
    if a.out:
        with open(a.out, "w") as fh:
            json.dump(got, fh, indent=1)
