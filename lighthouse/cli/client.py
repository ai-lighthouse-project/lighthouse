"""`lighthouse client`: this machine a client of a Lighthouse server (DESIGN.md, "Step 32", 32.1; lighthouse/core/machines/
client.py) -- a Lighthouse with no home, for one server: what that server places on this machine runs here, and its page
is shown here through a window.

    lighthouse client [list]          each client on this machine: its server, whether it runs, its page
    lighthouse client connect SERVER [--as NAME] [--home DIR] [--code DIR] [--there DIR] [--no-window]
                          [--endpoints | --no-endpoints] [--folder DIR] [REACH...]
                                   this machine a client of the Lighthouse home running on SERVER: its folder
                                   (~/.lighthouse-clients/SERVER) made, its supervisor started with only its machines
                                   service, SERVER listed there with REACH (the command that runs a Python 3 on it, as
                                   `ssh vm python3` or `gcloud compute ssh --zone Z VM --project P -- python3`: your
                                   own login), the home there (DIR, ~/.lighthouse) joined, this machine lent to it (listed
                                   there as NAME, this machine's name by default), and the window onto its page
                                   started -- its address said. Connected again: what runs is kept, what does not is
                                   started (REACH may be left out then)
                                   --endpoints (32.2a; the default since 32.3c2): the server's context service and
                                   agent API served at endpoints here, carried over the link, for the agents it runs
                                   here -- any process of yours here may use them (the link is trusted as your own
                                   machine is); --no-endpoints: none, and no agent runs here. Kept once chosen
                                   --folder DIR (step 34): its folder DIR, not ~/.lighthouse-clients/SERVER -- refused
                                   where DIR holds another Lighthouse (a home, another server's client, a node) -- linked
                                   as ~/.lighthouse-clients/SERVER, where every `lighthouse client` command finds it
    lighthouse client stop SERVER     the window stopped, this machine taken back from the home there (it lists it no
                                   more; what it ran here ends), the client's supervisor stopped; its folder kept
    lighthouse client restart [SERVER...] [--changed]
                                   (32.2c) each client named -- none: every one here that runs from this checkout --
                                   started again on the code on disk, whole (its supervisor too); --changed: only
                                   what changed since the commit it runs, by the same map of parts as a home's
                                   services, as `lighthouse update` does after it restarts the home. Never left, nor
                                   taken back: its server lists this machine throughout, and its link reconnects

Its trust: the client comes only over the link the user's own login opens (ssh, gcloud) -- and since 32.3c2 the link
is trusted as the user's own machine is (the user's decision, 2026-12-07: any process of theirs on the client could
reach the server's home through that same login anyway), so the services it carries check no caller:
joining and lending run on the server's machine as that user, through the server's own `lighthouse`; the home there
reaches this machine only through that link's way back (0600), while it is lent; nothing listens on a network port.
"""

import argparse
import os
import sys
import time
from typing import Any, Dict, List, Optional, TypedDict

from lighthouse.core.machines import client as C

REACH_WAIT = 120.0          # seconds its server's machine has to be reachable once listed


class _Said(TypedDict):
    what: str
    again: str


def _ours(server: str) -> _Said:
    """What a client's machines service is said as, where it runs other code than this command (machines.py's
    OtherCode): the client of `server`, started again by `lighthouse client restart <server>`."""
    return {"what": f"the client of {server}", "again": f"lighthouse client restart {server}"}


def say(text: str) -> None:
    print(f"lighthouse: {text}", file=sys.stderr, flush=True)


def listed(under: Optional[str] = None) -> int:
    got = C.clients(under)
    if not got:
        print("no client here (lighthouse client connect SERVER REACH...)")
        return 0
    for c in got:
        state = "running" if c["running"] else "stopped"
        page = f", its page {c['page']}/" if c.get("page") else ""
        print(f"{c['server']}: {state} -- listed there as {c.get('as')}{page}\n    its folder {c['folder']}")
    return 0


def _reached(mc: Any, server: str, wait: float = REACH_WAIT) -> Optional[str]:
    """None once `server` is reachable; else why not (its state's words), `wait` s on."""
    end = time.time() + wait
    while True:
        s = dict(mc.state(server)[0])
        if s.get("state") == "reachable":
            return None
        if time.time() >= end:
            words = [str(s.get(k)) for k in ("why", "hint", "said") if s.get(k)]
            return f"{server} is {s.get('state')}" + (f": {' -- '.join(words)}" if words else "")
        time.sleep(0.5)


def _left(server: str) -> int:
    say(f"the client's supervisor still runs, trying again: `lighthouse client connect {server}` goes on, "
        f"`lighthouse client stop {server}` ends it")
    return 1


def _restart(folder: str, spec: dict) -> None:
    """Process `spec` of the client's supervisor started again: the one of its name before stopped first."""
    from lighthouse.core.clients import supervisor as sv
    owner = sv.connect(folder)
    try:
        if any(p["name"] == spec["name"] for p in owner.list()):
            owner.stop(spec["name"], 5)
            owner.wait(spec["name"], 10)
            owner.collect(spec["name"])
        owner.start(spec)
    finally:
        owner.close()


def _stopped(folder: str, name: str) -> None:
    from lighthouse.core.clients import supervisor as sv
    owner = sv.connect(folder)
    try:
        if any(p["name"] == name for p in owner.list()):
            owner.stop(name, 5)
            owner.wait(name, 10)
            owner.collect(name)
    finally:
        owner.close()


def connect(server: str, reach: List[str], as_name: Optional[str], home: Optional[str], code: Optional[str],
            there: Optional[str], under: Optional[str] = None, window: bool = True,
            endpoints: Optional[bool] = None, folder_at: Optional[str] = None,
            server_id: Optional[str] = None) -> int:
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.machines import servers, store
    from lighthouse.utils import rpc
    from . import machines, supervised
    try:
        store.check(server, reach or ["python3"])
    except ValueError as exc:
        say(str(exc))
        return 1
    folder = C.folder_of(server, under)
    destination = os.path.abspath(os.path.expanduser(folder_at)) if folder_at else folder
    if os.path.lexists(destination) and not os.path.isdir(destination):
        say(f"{destination} is not a directory")
        return 1
    destination_exists = os.path.lexists(destination)
    saved = servers.Kept(folder).read().get(server, {})
    existing = C.mark(folder)
    if server_id and saved and (
            saved.get("id") != server_id or (home and saved.get("home") != home)
            or (existing and existing.get("as") != as_name)):
        say("the existing client alias points to a different Lighthouse or client name")
        return 1
    if server_id and not saved and destination_exists and (
            not os.path.isdir(destination) or os.path.islink(destination) or os.listdir(destination)):
        say(f"{destination} already exists and is not an empty folder")
        return 1
    if server_id:
        from lighthouse.core.machines import kinds, runner

        transport = kinds.transport_of(reach)
        if not transport.words:
            say("the server is on another machine; enter a connection command")
            return 1
        argv = kinds.there(transport, ["sh", "-c", servers.JOIN, "sh", home or "", code or ""])
        try:
            ran = runner.Runner().run(argv, timeout=servers.STATE_WAIT)
        except (OSError, rpc.Error) as exc:
            say(f"could not verify the selected Lighthouse: {exc}")
            return 1
        if not ran.ok or f"id {server_id}" not in ran.out.decode("utf-8", "replace").splitlines():
            say("the connection did not reach the Lighthouse selected in Settings" if ran.ok else ran.said())
            return 1
    if folder_at:                                       # (step 34: in the folder named, linked where it is looked for)
        try:
            folder = C.placed(server, folder_at, under)
        except (ValueError, OSError) as exc:
            say(str(exc))
            return 1
    had = C.mark(folder)
    a_home = C.a_home(folder)                           # (a home, whole or split, or a split home's data folder)
    if a_home:
        say(f"{folder} is {a_home}, not a client's folder")
        return 1
    os.makedirs(folder, mode=0o700, exist_ok=True)
    named: str = as_name or str((had or {}).get("as") or "") or servers.own_name(folder)
    # the commit its processes run (its mark's): this checkout's where its supervisor starts here, with them all; else
    # the one kept (its machines service may run code of before: `lighthouse client restart --changed` brings it on)
    commit = (had or {}).get("commit")
    if sv.running(folder) is None:
        print(f"Starting the client's supervisor in {folder}", flush=True)
        sv.start(folder, env=supervised._env(folder))
        commit = C.commit_of(C.CHECKOUT)
    mc = machines.service(folder, **_ours(server))      # (its machines service started where it does not run)
    if mc is None:
        say(f"the client's supervisor did not start in {folder}")
        return 1
    try:
        entry = next((e for e in mc.list() if e["name"] == server), None)
        if entry is None:
            if not reach:
                say(f"how is {server} reached? (lighthouse client connect {server} ssh {server} python3)")
                return 1
            mc.add(server, reach, there or C.there_of(named))
            print(f"Listed {server}: {' '.join(reach)}", flush=True)
        elif reach and list(entry["reach"]) != list(reach):
            say(f"{server} is listed here reached by `{' '.join(entry['reach'])}`: lighthouse client stop {server}, "
                f"then remove its folder ({folder}) to reach it another way")
            return 1
        print(f"Reaching {server}", flush=True)
        why = _reached(mc, server)
        if why is not None:
            say(why)
            return _left(server)
        kept = {s["machine"]: dict(s) for s in mc.servers()}
    except rpc.Error as exc:
        say(exc.message)
        return 1
    finally:
        mc.rpc.close()
    carry, chosen = C.carries(had, endpoints)
    if server not in kept or (carry and not _sockets(folder, server)):      # (joined before 32.2a: again)
        print(f"Joining the Lighthouse home on {server}", flush=True)
        if machines.job(folder, "join", name=server, home=home or (kept.get(server) or {}).get("home"), code=code):
            return _left(server)
    if server_id and (servers.Kept(folder).read().get(server, {}).get("id") != server_id):
        say("the connection did not reach the Lighthouse selected in Settings")
        return 1
    lent = kept.get(server) or {}
    # (1.8) lent again where its window is not as it was lent: its server lists it so (no window: no agent run there)
    if not lent.get("lent") or (lent.get("window") is not False) != window:
        print(f"Letting the Lighthouse home on {server} run apps and agents' commands here, as {named}"
              + ("" if window else ", with no window here"), flush=True)
        if machines.job(folder, "lend", name=server, named=named, **({} if window else {"window": False})):
            return _left(server)
    mc = machines.service(folder, **_ours(server))
    if mc is None:
        say(f"the client's supervisor in {folder} has stopped")
        return 1
    try:
        record = next(dict(s) for s in mc.servers() if s["machine"] == server)
    finally:
        mc.rpc.close()
    C.put_mark(folder, server, named, carry, commit, endpoints_said=chosen)
    C.write_python(folder, server)                  # (32.3c2: what its server runs an agent's run here by)
    missing = C.agent_layer_missing()
    if missing and carry:
        print(f"No agent can run here yet: {missing}", flush=True)
    if carry:
        if not _sockets(folder, server):
            say(f"the Lighthouse home on {server} did not say where its services are (too old a Lighthouse there?): "
                f"no endpoints here")
            return _left(server)
        _restart(folder, C.endpoints(folder, server))
        print(f"Its services at endpoints here, for the agents it runs here (any process of yours here may use them: "
              f"the link is trusted as your own machine is): {C.window_folder(folder, server)}/node/run/server/",
              flush=True)
    else:
        _stopped(folder, C.ENDPOINTS_JOB.format(server))
    if not window:
        print(f"client of {server}, with no window (listed there as {named}; its folder {folder})", flush=True)
        return 0
    owner = sv.connect(folder)
    try:
        job = C.WINDOW_JOB.format(server)
        if any(p["name"] == job for p in owner.list()):
            owner.stop(job, 5)
            owner.wait(job, 10)
            owner.collect(job)
        owner.start(C.window(folder, server, int(record.get("port") or servers.DEFAULT_PORT)))
    finally:
        owner.close()
    page = C.wait_page(folder, server)
    if page is None:
        say(f"the window onto {server}'s page did not start: its log "
            f"{os.path.join(C.window_folder(folder, server), 'window.log')}")
        return 1
    print(f"client of {server}: its page {page}/  (listed there as {named}; its folder {folder})", flush=True)
    return 0


def _sockets(folder: str, server: str) -> dict:
    """(32.2a) The server's services' sockets there, as its join found them (servers.json): {} for none."""
    from lighthouse.core.machines import servers
    return dict((servers.Kept(folder).read().get(server) or {}).get("sockets") or {})


def stop(server: str, under: Optional[str] = None) -> int:
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.utils import rpc
    from . import machines
    folder = C.folder_of(server, under)
    if C.mark(folder) is None:
        say(f"no client of {server} here")
        return 1
    if sv.running(folder) is None:
        print(f"The client of {server} is already stopped. Server registration was not checked.")
        return 0
    owner = sv.connect(folder)
    try:
        job = C.WINDOW_JOB.format(server)
        if any(p["name"] == job for p in owner.list()):
            owner.stop(job, 5)
            owner.wait(job, 10)
            owner.collect(job)
    finally:
        owner.close()
    registration_cleared = False
    try:
        mc = machines.service(folder, start=False, **_ours(server))
        if mc is not None:
            try:
                lent = any(s["machine"] == server and s.get("lent") for s in mc.servers())
            finally:
                mc.rpc.close()
            if lent:
                print(f"Taking this machine back from the Lighthouse home on {server}", flush=True)
                registration_cleared = machines.job(folder, "unlend", name=server) == 0
    except (OSError, RuntimeError, rpc.Error) as exc:
        say(f"Could not check the server registration: {exc}")
    owner = sv.connect(folder)
    try:
        owner.shutdown()
    finally:
        owner.close()
    end = time.time() + 15
    while sv.running(folder) is not None and time.time() < end:
        time.sleep(0.2)
    if sv.running(folder) is not None:
        say(f"the client supervisor in {folder} did not stop")
        return 1
    if not registration_cleared:
        print(f"Client stopped; files kept at {folder}. Could not confirm removal of its server registration.")
        return 1
    print(f"Client stopped; files kept at {folder}. Server registration cleared.")
    return 0


def manage_folder(server: str, folder: str, action: str, under: Optional[str] = None) -> int:
    """Manage a client by its alias and folder, as shown in Settings."""
    from lighthouse.core.machines import store

    try:
        store.check(server, ["python3"])
    except ValueError as exc:
        say(str(exc))
        return 1
    link = C.folder_of(server, under)
    expected = os.path.abspath(folder)
    target = os.path.realpath(link)
    mark = C.mark(link)
    if (target != expected or not mark or mark.get("server") != server
            or C.a_home(target) or os.path.lexists(os.path.join(target, "role.json"))):
        say(f"{expected} is not the registered client folder for {server}")
        return 1
    if action == "enable-window":
        return connect(server, [], None, None, None, None, under=under)
    return stop(server, under)


def restart(names: List[str], changed: bool, under: Optional[str] = None) -> int:
    """Each client named started again on the code on disk -- none named: every one here that runs from this checkout
    -- `changed`: only what changed since the commit it runs, as `lighthouse update` does (core's `stale`); else the whole
    client, its supervisor too. Never left, nor taken back: its server lists this machine throughout, and its link
    reconnects."""
    from lighthouse.core import restarts as R
    repo = os.path.realpath(C.CHECKOUT)
    target = C.commit_of(repo)
    if target is None:
        say(f"{repo} is no git checkout")
        return 1
    parts = R.parts_at(repo, target) if changed else None
    chosen = names or [c["server"] for c in C.clients(under) if c["running"]]
    if not chosen:
        print("no client runs here", flush=True)
        return 0
    code = 0
    for server in chosen:
        folder = C.folder_of(server, under)
        if C.mark(folder) is None:
            say(f"no client of {server} here")
            code = 1
            continue
        ran = C.checkout_of(folder)
        if ran is None:
            if names:
                print(f"the client of {server} is stopped: `lighthouse client connect {server}` starts it on this code",
                      flush=True)
            continue
        if ran != repo:
            if names:
                say(f"the client of {server} runs from {ran}: `lighthouse client restart` there restarts it")
                code = 1
            continue
        C.write_python(folder, server)              # (32.3c2: this checkout's, as it runs from now on)
        plan = C.stale(folder, repo, target, parts) if changed else _whole(folder, server)
        if plan is None:
            C.mark_commit(folder, target)
            print(f"the client of {server}: nothing it runs changed", flush=True)
            continue
        code = _restarted(folder, plan, target) or code
    return code


def _whole(folder: str, server: str) -> Dict[str, Any]:
    """A client restarted whole, as asked: its supervisor, and each process it runs that it starts again."""
    from lighthouse.core.clients import supervisor as sv
    owner = sv.connect(folder)
    try:
        names = C.in_order([p["name"] for p in owner.list() if C.runs_as(p["name"])])
    finally:
        owner.close()
    return {"server": server, "folder": folder, "restarts": names, "full": "asked", "why": "asked",
            "closes": C.closes(server, names, True)}


def _restarted(folder: str, plan: Dict[str, Any], target: str) -> int:
    """`plan` (core's `stale`, or `_whole`) done: the client's supervisor started again where it is `full` -- every
    process of it stopped with it -- then each of its processes it names, in its order; its commit kept; its link to
    its server waited for (REACH_WAIT)."""
    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.machines import servers, service as machines_service
    from . import machines, supervised
    server = plan["server"]
    print(f"Restarting the client of {server} ({plan['why']}): " + ", ".join(
        (["its supervisor"] if plan["full"] else []) + plan["restarts"]), flush=True)
    if plan["full"]:
        owner = sv.connect(folder)
        try:
            owner.shutdown()
        finally:
            owner.close()
        end = time.time() + 15
        while sv.running(folder) is not None and time.time() < end:
            time.sleep(0.2)
        if sv.running(folder) is not None:
            say(f"the client of {server}'s supervisor did not stop")
            return 1
        sv.start(folder, env=supervised._env(folder))
        mc = machines.service(folder, **_ours(server))  # (its machines service: the link the others connect through)
        if mc is None:
            say(f"the client of {server}'s supervisor did not start again in {folder}")
            return 1
        mc.rpc.close()
    for name in plan["restarts"]:
        if name == "machines":
            if plan["full"]:
                continue                                 # (started with its supervisor, above)
            owner = sv.connect(folder)
            try:
                got = services.restart(machines_service.declared(), folder, owner, supervised._env(folder))
            finally:
                owner.close()
            if not got.answers:
                say(f"the client of {server}'s machines service did not answer again: {got.said}")
                return 1
        elif C.runs_as(name) == "machines":
            _restart(folder, C.endpoints(folder, server))
        else:
            record = servers.Kept(folder).read().get(server) or {}
            _restart(folder, C.window(folder, server, int(record.get("port") or servers.DEFAULT_PORT)))
            if C.wait_page(folder, server) is None:
                say(f"the window onto {server}'s page did not start again: its log "
                    f"{os.path.join(C.window_folder(folder, server), 'window.log')}")
                return 1
    C.mark_commit(folder, target)
    mc = machines.service(folder, start=False, **_ours(server))
    if mc is None:
        say(f"the client of {server}'s supervisor has stopped")
        return 1
    try:
        why = _reached(mc, server)
    finally:
        mc.rpc.close()
    if why is not None:
        say(f"the client of {server} runs {target[:8]}'s code, but {why}")
        return 1
    page = C.page_of(folder, server)
    print(f"the client of {server} runs {target[:8]}'s code" + (f": its page {page}/" if page else ""), flush=True)
    return 0


def main(argv: List[str]) -> int:
    from . import machines
    try:
        return _main(argv)
    except machines.OtherCode as exc:                    # (a client on other code: said so, with what starts it again)
        say(str(exc))
        return 1


def _main(argv: List[str]) -> int:
    words = list(argv) or ["list"]
    if words[0] == "connect" and len(words) > 1 and not words[1].startswith("-"):
        # (REACH is the rest, as `lighthouse machines add`'s: its own words, flags and all)
        ap = argparse.ArgumentParser(prog="lighthouse client connect")
        ap.add_argument("server")
        ap.add_argument("--as", dest="as_name", default=None, help="this machine's name there (its own by default)")
        ap.add_argument("--home", default=None, help="the Lighthouse home there (~/.lighthouse)")
        ap.add_argument("--code", default=None, help="Lighthouse's folder there, where its home's own lighthouse says none")
        ap.add_argument("--there", default=None, help="this client's Lighthouse folder there (~/.lighthouse-node-<as>)")
        ap.add_argument("--folder", default=None, help="(step 34) this client's own folder here (else "
                        "~/.lighthouse-clients/<server>): one holding no other Lighthouse; linked there")
        ap.add_argument("--server-id", help="verify the selected Lighthouse before lending this machine")
        ap.add_argument("--no-window", action="store_true", help="no window onto its page here: only what the "
                        "server places here runs (a client nobody looks at: a container)")
        ap.add_argument("--endpoints", dest="endpoints", action="store_true", default=None,
                        help="the server's context service and agent API at endpoints here, for the agents it runs "
                             "here (the default; any process of yours here may use them), kept from then on")
        ap.add_argument("--no-endpoints", dest="endpoints", action="store_false",
                        help="none: no agent runs here, only apps (kept from then on)")
        mine, reach = _split(words[1:])
        args = ap.parse_args(mine)
        return connect(args.server, reach, args.as_name, args.home, args.code, args.there, window=not args.no_window,
                       endpoints=args.endpoints, folder_at=args.folder, server_id=args.server_id)
    ap = argparse.ArgumentParser(prog="lighthouse client", description="This machine a client of a Lighthouse server "
                                 "(DESIGN.md, Step 32).")
    sub = ap.add_subparsers(dest="command")
    sub.add_parser("list", help="each client here")
    sub.add_parser("connect", help="this machine a client of the home on SERVER: connect SERVER [options] REACH...")
    stopped = sub.add_parser("stop", help="a client stopped, this machine taken back from its server")
    stopped.add_argument("server")
    stopped.add_argument("--folder", help="verify the registered client's exact folder")
    window = sub.add_parser("enable-window", help="open a window for an existing client")
    window.add_argument("server")
    window.add_argument("--folder", required=True)
    again = sub.add_parser("restart", help="clients started again on the code here (none named: every one of this "
                           "checkout)")
    again.add_argument("servers", nargs="*")
    again.add_argument("--changed", action="store_true", help="only what changed since the commit each runs, as "
                       "`lighthouse update` does")
    args = ap.parse_args(words)
    if args.command in ("stop", "enable-window"):
        if args.folder:
            return manage_folder(args.server, args.folder, args.command)
        return stop(args.server)
    if args.command == "restart":
        return restart(args.servers, args.changed)
    if args.command == "connect":
        say("connect SERVER [--as NAME] [--home DIR] [--code DIR] [--there DIR] [--folder DIR] REACH...")
        return 1
    return listed()


def _split(words: List[str]) -> "tuple[List[str], List[str]]":
    """The server and connect's own options, then REACH: its words, from the first that is not one of them."""
    mine = [words[0]]
    i = 1
    while i < len(words):
        w = words[i]
        name = w.split("=", 1)[0]
        if name in ("--no-window", "--endpoints", "--no-endpoints"):
            mine.append(w)
            i += 1
            continue
        if name in ("--as", "--home", "--code", "--there", "--folder", "--server-id"):
            if "=" in w:
                mine.append(w)
                i += 1
            else:
                mine += words[i:i + 2]
                i += 2
            continue
        if w == "--":
            i += 1
        break
    return mine, words[i:]


__all__ = ["main", "connect", "stop", "restart", "listed"]
