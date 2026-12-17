"""`lighthouse machines`: the machines other than this one (DESIGN.md, "Step 23", 5; lighthouse/core/machines), each a
supervisor the home reaches through a link, at run/machines/<name>/supervisor.sock.

    lighthouse machines [list] [--json]       each machine: how it is reached now, its reach, its Lighthouse folder there
    lighthouse machines add NAME [--home DIR] [--use] REACH...
                                           a machine listed, a link kept up to it from now on: REACH the command that
                                           runs a Python 3 there, its program to follow (ssh vm python3; ssh vm docker
                                           exec -i sbx-7 python3); DIR its Lighthouse folder there (~/.lighthouse-node).
                                           (1.7) Not a client of this home until `use` (or --use, at once): nothing
                                           is placed there till then (the user's, 2026-12-07)
    lighthouse machines use NAME / unuse NAME (1.7) used as a client of this home from now on, or no longer
    lighthouse machines remove NAME           no longer listed: its link closed; what runs there runs on
    lighthouse machines watch                 each machine's state, then each change, until Ctrl-C
    lighthouse machines retry NAME            its link tried again now, where it is down ("Step 25", 1, "Trouble")
    lighthouse machines serve NAME [--home DIR] [--port N] [--to DIR]
                                           a Lighthouse home started on machine NAME (step 27): this checkout copied there
                                           (to ~/lighthouse), installed, built and started (its home ~/.lighthouse, its
                                           platform on 4200) -- each step said as it goes; run again, an update
    lighthouse machines unserve NAME          that home stopped; its folders stay
    lighthouse machines servers               each home started so, and whether it answers

Through the home's machines service where the home's supervisor runs (the service started if it does not run); where
none runs, machines.json itself, which the service reads as it starts. A machine needs nothing but Python 3.9 or newer
and a user to run as: what runs Lighthouse's side there is sent to it (lighthouse/core/machines/bundle.py).
"""

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from lighthouse.core import home as homes
from lighthouse.core.machines import store


def say(text: str) -> None:
    print(f"lighthouse: {text}", file=sys.stderr, flush=True)


def _home() -> str:
    return homes.lighthouse_home()                      # (LIGHTHOUSE_HOME, as `lighthouse --home DIR` sets it; else ~/.lighthouse)


class OtherCode(RuntimeError):
    """The machines service of a home, or of a client, runs other code than this command -- an update that has not
    started it again yet (its interface's version not this command's): said in plain words, with what starts it again
    on this code, never rpc's Mismatch and its traceback."""


def other_code(what: str, again: str, said: str = "") -> str:
    """OtherCode's words: `what` runs other code than this command, `again` starts it again on this code."""
    import re
    from lighthouse.core.machines import machines_client
    served = re.search(r"serves machines ([0-9][0-9.]*)", said or "")
    versions = (f" (its machines service speaks machines {served.group(1)}, this command {machines_client.VERSION})"
                if served else "")
    return f"{what} runs other code than this command{versions}: `{again}` starts it again on this code -- an " \
           f"update starts it again too"


def service(home: str, start: bool = True, again: str = "lighthouse restart --machines",
            what: Optional[str] = None) -> Optional[Any]:
    """A client of the home's machines service -- started through the supervisor where it does not run (`start`) --
    or None: no supervisor runs. OtherCode where it runs other code than this command (`what` it is, `again` what
    starts it again: a home's by default; a client's, `lighthouse client restart <server>`)."""
    from lighthouse.core import services
    from lighthouse.core.clients import supervisor as sv
    from lighthouse.core.machines import machines_client, service as machines
    from lighthouse.utils import rpc
    if sv.running(home) is None:
        return None
    path = homes.machines_socket(home)
    if rpc.ping(path, 1.0) is None:
        if not start:
            return None
        from . import supervised
        owner = sv.connect(home)
        made = machines.server_declared() if homes.is_server(home) else machines.declared()   # (step 45: by its name)
        try:
            got = services.ensure(made, home, owner, supervised._env(home))
        finally:
            owner.close()
        if not got.answers:
            raise RuntimeError(got.said)
    try:
        return machines_client.connect(path, name="lighthouse machines")
    except rpc.Mismatch as exc:
        raise OtherCode(other_code(what or f"the home {home}", again, exc.message)) from None


def _when(t: Optional[float]) -> str:
    if not t:
        return "-"
    return time.strftime("%H:%M:%S" if time.time() - t < 86400 else "%Y-%m-%d %H:%M", time.localtime(t))


def _said(state: Optional[Dict[str, Any]]) -> str:
    if state is None:
        return "(the machines service does not run)"
    out = f"{state['state']} since {_when(state.get('since'))}"
    if state.get("state") == "reachable" and state.get("pid"):
        out += f" (its supervisor pid {state['pid']})"
    if state.get("why") and state.get("state") != "reachable":
        out += f": {state['why']}"
    if state.get("state") != "reachable":
        if state.get("hint"):
            out += f"\n    {state['hint']}"
        if state.get("said"):
            out += "".join(f"\n    | {line}" for line in str(state["said"]).splitlines())
        if state.get("next"):
            out += f"\n    tried again at {_when(state['next'])} (lighthouse machines retry {state['name']}: now)"
    return out


def listed(home: str, as_json: bool = False) -> int:
    from lighthouse.core.machines import store
    client = service(home, start=False)
    states: Dict[str, Dict[str, Any]] = {}
    try:
        entries = client.list() if client is not None else store.load(home)
        if client is not None:
            states = {s["name"]: dict(s) for s in client.state()}
    finally:
        if client is not None:
            client.rpc.close()
    if as_json:
        print(json.dumps([dict(e, link=states.get(e["name"])) for e in entries], indent=1))
        return 0
    if not entries:
        print("no machine but this one (lighthouse machines add NAME REACH...)")
        return 0
    for e in entries:
        print(f"{e['name']}: {_said(states.get(e['name']) if client is not None else None)}\n"
              f"    reach {' '.join(e['reach'])}; its Lighthouse folder there {e['home']}\n"
              f"    its supervisor here: {homes.machine_socket(home, e['name'])}")
    return 0


def add(home: str, name: str, reach: List[str], there: str, as_client: bool = False, use: bool = False,
        window: bool = True) -> int:
    from lighthouse.core.machines import store
    from lighthouse.utils import rpc
    try:
        store.check(name, reach, there, as_client)
    except ValueError as exc:
        say(str(exc))
        return 1
    client = service(home)
    if client is None:
        try:
            store.add(home, name, reach, there, as_client, True if (use or as_client) else False, None,
                      None if window else False)
        except ValueError as exc:
            say(str(exc))
            return 1
        say(f"{name} listed in {homes.machines_file(home)}: its link is made once the home runs (lighthouse start)")
        return 0
    try:
        client.add(name, reach, there, as_client, True if (use or as_client) else False,
                   window=None if window else False)
        end = time.time() + 30.0
        state = client.state(name)[0]
        while state["state"] == "connecting" and time.time() < end:
            time.sleep(0.2)
            state = client.state(name)[0]
    except rpc.Error as exc:
        say(exc.message)
        return 1
    finally:
        client.rpc.close()
    say(f"{name} added: {_said(dict(state))}" + ("" if state["state"] == "reachable" else
                                                   " -- kept, and tried again (lighthouse machines watch)"))
    return 0 if state["state"] == "reachable" else 1


def remove(home: str, name: str) -> int:
    from lighthouse.core.machines import store
    client = service(home, start=False)
    if client is None:
        gone = store.remove(home, name)
    else:
        try:
            gone = client.remove(name)
        finally:
            client.rpc.close()
    if not gone:
        say(f"no machine {name} is listed")
        return 1
    say(f"{name} removed: its link closed; what runs there runs on")
    return 0


def retry(home: str, name: str) -> int:
    """Its link tried again now (the service's `retry`): said once that try has ended, or 20 s on."""
    from lighthouse.utils import rpc
    client = service(home, start=False)
    if client is None:
        say("the machines service does not run: lighthouse start")
        return 1
    try:
        try:
            was = client.retry(name)
        except rpc.Error as exc:
            say(exc.message)
            return 1
        if was["state"] == "reachable":
            say(f"{name} is reachable: nothing to try")
            return 0
        if not was.get("next"):
            say(f"{name} is being tried now")
        tries = was["tries"]
        end = time.time() + 20
        now = dict(was)
        while time.time() < end:
            now = dict(client.state(name)[0])
            if now["state"] == "reachable" or (now["tries"] > tries and now.get("next")):
                break
            time.sleep(0.2)
    finally:
        client.rpc.close()
    print(f"{name}: {_said(now)}")
    return 0 if now["state"] == "reachable" else 1


def watch(home: str) -> int:
    client = service(home)
    if client is None:
        say("no supervisor runs for this home (lighthouse start)")
        return 1
    try:
        for state in client.watch():
            print(f"{_when(time.time())} {state['name']}: {_said(dict(state))}", flush=True)
    except KeyboardInterrupt:
        return 0
    finally:
        client.rpc.close()
    return 0


ADD_USAGE = "lighthouse machines add NAME [--home DIR] [--client [--no-window]] [--use] [--] REACH..."


def job(here: str, op: str, **args: Any) -> int:
    """A job of the service's (`serve`, `unserve`) started and followed here, each step said as it comes; what it asks
    -- Lighthouse's folder there already -- answered "into" (an update of what is there)."""
    from lighthouse.utils import rpc
    client = service(here)
    if client is None:
        say("no supervisor runs for this home (lighthouse start)")
        return 1
    try:
        got = dict(getattr(client, op)(**{k: v for k, v in args.items() if v is not None}))
        said: Dict[int, str] = {}
        answered = set()
        while True:
            now = next((dict(j) for j in client.jobs() if j["id"] == got["id"]), got)
            for i, s in enumerate(now.get("steps") or []):
                line = s["text"] + (f": {s['said']}" if s.get("said") else "")
                if said.get(i) != line and (s.get("said") or i not in said):
                    print(f"  {line}", flush=True)
                    said[i] = line
            asking = now.get("asking")
            if asking and asking.get("id") not in answered:
                answered.add(asking.get("id"))
                print(f"  {asking.get('folder')} is there already: copying into it (an update)", flush=True)
                client.answer(now["id"], "into")
            if now.get("state") != "running":
                if now.get("state") == "failed":
                    say(now.get("error") or "failed")
                    return 1
                result = now.get("result") or {}
                if result.get("address"):
                    print(f"its platform answers at {result['address']} on {result.get('machine')}")
                return 0
            time.sleep(1.0)
    except rpc.Error as exc:
        say(exc.message)
        return 1
    except KeyboardInterrupt:
        say("left: the job goes on in the machines service (lighthouse machines servers)")
        return 1
    finally:
        client.rpc.close()


def servers(home: str) -> int:
    client = service(home, start=False)
    if client is None:
        say("no supervisor runs for this home (lighthouse start)")
        return 1
    try:
        got = [dict(s) for s in client.servers()]
    finally:
        client.rpc.close()
    if not got:
        print("no Lighthouse home started on a machine (lighthouse machines serve NAME)")
        return 0
    for s in got:
        print(f"{s['machine']}: {s['state']} -- its home {s.get('home')} at {s.get('address')} there, "
              f"Lighthouse in {s.get('code')}, started {_when(s.get('started'))}"
              + (f"; this machine lent to it, listed there as {s['lent']}" if s.get("lent") else ""))
    return 0


def _add_args(words: List[str]) -> Tuple[str, str, List[str], bool, bool, bool]:
    """(NAME, DIR, REACH, CLIENT, USE, WINDOW) of `lighthouse machines add`'s words: its own options before the reach,
    whose words are its own (`docker exec -i ...`); `--client` (1.6): listed as a client of this home, as a client's
    join lists it; `--use` (1.7): used as a client of this home at once; `--no-window` (1.8): a client with no window
    onto this home's page (a client's join with --no-window lists it so). ValueError: not so."""
    if not words or words[0].startswith("-"):
        raise ValueError(f"usage: {ADD_USAGE}")
    name, there, rest, as_client, use, window = words[0], store.DEFAULT_HOME, words[1:], False, False, True
    while rest and (rest[0] in ("--home", "--client", "--use", "--no-window") or rest[0].startswith("--home=")):
        if rest[0] == "--client":
            as_client, rest = True, rest[1:]
        elif rest[0] == "--no-window":
            window, rest = False, rest[1:]
        elif rest[0] == "--use":
            use, rest = True, rest[1:]
        elif rest[0] == "--home":
            if len(rest) < 2:
                raise ValueError("--home: its Lighthouse folder there")
            there, rest = rest[1], rest[2:]
        else:
            there, rest = rest[0].split("=", 1)[1], rest[1:]
    if rest[:1] == ["--"]:
        rest = rest[1:]
    if not rest:
        raise ValueError(f"usage: {ADD_USAGE} (REACH: the command that runs a Python 3 there, as ssh vm python3)")
    return name, there, rest, as_client, use, window


def used(home: str, name: str, use: bool) -> int:
    """(1.7) Machine NAME used as a client of this home, or no longer (the service's `use`/`unuse`; where it does not
    run, machines.json itself)."""
    from lighthouse.utils import rpc
    client = service(home, start=False)
    if client is None:
        try:
            store.set_used(home, name, use)
        except KeyError:
            say(f"no machine {name} is listed")
            return 1
    else:
        try:
            (client.use if use else client.unuse)(name)
        except rpc.Error as exc:
            say(exc.message)
            return 1
        finally:
            client.rpc.close()
    say(f"{name} {'is used as a client of this home now' if use else 'is no client of this home now'}")
    return 0


def main(argv: List[str]) -> int:
    words = list(argv) or ["list"]
    home = _home()
    try:
        if words[0] == "add" and not any(w in ("-h", "--help") for w in words[1:2]):
            name, there, reach, as_client, use, window = _add_args(words[1:])
            return add(home, name, reach, there, as_client, use, window)
        ap = argparse.ArgumentParser(prog="lighthouse machines", description="The machines other than this one, each "
                                     "reached through a link (DESIGN.md, Step 23).")
        sub = ap.add_subparsers(dest="command")
        shown = sub.add_parser("list", help="each machine, and how it is reached now")
        shown.add_argument("--json", action="store_true")
        sub.add_parser("add", help="a machine listed, and a link kept up to it", usage=ADD_USAGE,
                       description="REACH: the command that runs a Python 3 there, its program to follow (ssh vm "
                                   "python3); DIR: its Lighthouse folder there (default ~/.lighthouse-node)")
        removed = sub.add_parser("remove", help="a machine no longer listed")
        removed.add_argument("name")
        sub.add_parser("watch", help="each machine's state as it changes")
        retried = sub.add_parser("retry", help="a machine's link tried again now, where it is down")
        retried.add_argument("name")
        for word, said in (("use", "used as a client of this home from now on (1.7)"),
                           ("unuse", "no longer used as a client of this home (1.7)")):
            sub.add_parser(word, help=said).add_argument("name")
        served = sub.add_parser("serve", help="a Lighthouse home started on a machine listed (step 27)")
        served.add_argument("name")
        served.add_argument("--home", default=None, help="its home there (default ~/.lighthouse)")
        served.add_argument("--port", type=int, default=None, help="its platform's port there (default 4200)")
        served.add_argument("--to", default=None, help="where Lighthouse is copied there (default ~/lighthouse)")
        unserved = sub.add_parser("unserve", help="the Lighthouse home started on a machine stopped")
        unserved.add_argument("name")
        sub.add_parser("servers", help="each Lighthouse home started on a machine, and whether it answers")
        lent = sub.add_parser("lend", help="this machine lent to the Lighthouse home started on a machine (step 27.3): "
                              "anything of that home, its agents too, can then run programs here as you")
        lent.add_argument("name")
        lent.add_argument("--as", dest="named", default=None, help="the name it lists this machine by there")
        unlent = sub.add_parser("unlend", help="this machine taken back from it: what it runs here ended at once")
        unlent.add_argument("name")
        args = ap.parse_args(words)
        if args.command == "remove":
            return remove(home, args.name)
        if args.command == "watch":
            return watch(home)
        if args.command == "retry":
            return retry(home, args.name)
        if args.command in ("use", "unuse"):
            return used(home, args.name, args.command == "use")
        if args.command == "serve":
            return job(home, "serve", name=args.name, home=args.home, port=args.port, to=args.to)
        if args.command == "unserve":
            return job(home, "unserve", name=args.name)
        if args.command == "servers":
            return servers(home)
        if args.command == "lend":
            return job(home, "lend", name=args.name, named=args.named)
        if args.command == "unlend":
            return job(home, "unlend", name=args.name)
        return listed(home, getattr(args, "json", False))
    except (RuntimeError, OSError, ValueError) as exc:
        say(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
