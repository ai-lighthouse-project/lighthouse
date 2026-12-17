"""The Lighthouse instances of one server (DESIGN.md, step 43: several instances of one server, I1): agents.db's
`instances`, execution's -- one row an instance, each Lighthouse whose agent service has run on this server's data -- so
that every agent is known to belong to one: the instance that started it (agents.py's `instance` column), the only one
that holds, drives and starts it again (registry.py's `_runner`).

    register(home)          this process's instance recorded -- `home`, the instance's own folder, never the server's --
                            its id (its id.json: core's home.py `home_id`, made once), name, folder, this
                            machine and when it started; the agents kept with no instance -- those of before this step:
                            every one of a whole home, or of the home that was split -- taken as the first instance's
                            (agents.py's `own_unowned`; how many: `taken`) -> its id, agents.py's `own_instance` from then on
    get(instance)           its row: {id, name, home, machine, first_seen, started_at}; None: no such instance
    every()                 every instance, the first first
    refusal(agent, instance)  why this instance does not hold or drive the agent, in plain words: another runs it
    listed(instance)        (step 45) whether its row is in the server's instances: False once removed (`lighthouse server
                            remove`), not merely down; None where that can't be read
    told_by(seen)           (step 43, I3) where whether each instance is up is read: the agent service's link to the
                            server's router (`seen`: ({instance id: up}, settled) -- the router's grace in it; settled,
                            one it lists not is down -- or None, not answered); none told, none known
    seen_again()            the router's word read again now (the agent service's watch: a change rings the list)
    places()                every agent of another instance than this one: {agent: {name, home, up}} -- `up` False
                            only where the router says that instance is down (None: not known) -- {} in a whole home,
                            or before an instance is registered
    now(home)               (step 43, I5b) AgentAPI's `lighthouse_instances`: {own, first, split, instances: [{id, name,
                            home, machine, up}]} -- what the platform reads an app instance's owner against
    route_by(send), route(to, op, args, wait)
                            (I5b) where what a platform asks of another instance's platform is sent (the agent
                            service's router link); AgentAPI's `route`: sent so, or Refused plainly -- a whole home, its
                            server's only instance, has no other to ask
    ask_by(send), ask(to, call, args)
                            (2026-12-15) the same for what this agent service asks of another instance's agent
                            service about one of its agents (AgentAPI's routed calls: `send`, ...; DELIVER, an
                            agent's message typed there, its sender read there)

An instance is a Lighthouse of the server (step 42's split: a home whose data.json names the server's folder); a whole home
is its own server's only instance. The first instance -- the one registered first, `first_seen` -- is the one whose
agents were there before instances were kept: the user's own home, where it was split."""

import json
import os
import socket
import tempfile
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple, cast

from lighthouse.agents import db
from lighthouse.core import home as homes
from lighthouse.core.db import changes
from lighthouse.core.db.client import UpstreamDown
from lighthouse.core.router import launch

TABLE = "instances"

db.table(TABLE, """CREATE TABLE IF NOT EXISTS instances (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    home        TEXT NOT NULL,
    machine     TEXT NOT NULL,
    first_seen  REAL NOT NULL,
    started_at  REAL NOT NULL
)""")

COLUMNS = ("id", "name", "home", "machine", "first_seen", "started_at")
taken = 0           # how many agents of no instance the last `register` took as the first instance's
UP_KEPT = 2.0       # how long the router's word of which instances are up is kept between reads (the home's reads)
Seen = Optional[Tuple[Dict[str, bool], bool]]
_up: Optional[Callable[[], Seen]] = None
_up_seen: Tuple[float, Seen] = (0.0, None)

#: Why an instance does not drive another's agent (`refusal`), for whoever reads it -- most often the user, on the page.
NOT_MINE = ("{agent} runs on another Lighthouse instance of this server -- {name}, at {home} -- not on this one: only the "
            "instance that started an agent holds and drives it. Work with it from there.")
NOT_KNOWN = ("{agent} runs on another Lighthouse instance of this server, not on this one: only the instance that started "
             "an agent holds and drives it. Work with it from there.")
#: (step 45) Why anything but closing or discarding it is refused for an agent whose instance was removed (agents.py's
#: `gone`).
REMOVED = ("{agent} was started by a Lighthouse instance that has been removed from this server, so nothing runs it any "
           "more: it can only be closed or discarded, from any instance.")


def _name(home: str) -> str:
    """An instance's name where none is given: its folder's, without the dot that hides it (`~/.lighthouse`: lighthouse)."""
    last = os.path.basename(home.rstrip(os.sep))
    return last.lstrip(".") or last or home


def register(home: str, now: Optional[float] = None) -> str:
    """(module doc) This process's instance, `home`, recorded; the agents of no instance taken as the first's -> its
    id, set as agents.py's `own_instance`."""
    global taken
    from lighthouse.agents.execution.runtime import agents
    from lighthouse.core.home import home_id
    home = os.path.abspath(os.path.expanduser(home))
    me = home_id(home)
    at = time.time() if now is None else now
    with db.transaction(TABLE, agents.TABLE) as conn:
        conn.execute("INSERT INTO instances (id, name, home, machine, first_seen, started_at) VALUES (?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT (id) DO UPDATE SET name = excluded.name, home = excluded.home, "
                     "machine = excluded.machine, started_at = excluded.started_at",
                     (me, _name(home), home, socket.gethostname(), at, at))
        first = conn.execute("SELECT id FROM instances ORDER BY first_seen, id LIMIT 1").fetchone()[0]
        taken = agents.own_unowned(conn, first)
    agents.own(me)
    return me


class RegistrationChanged(RuntimeError):
    """The confirmed registration or its local copy has changed."""


def _file(home: str) -> str:
    return os.path.join(home, "agents", "instance-registration.json")


def _read_proof(home: str) -> Optional[Dict[str, Any]]:
    try:
        with open(_file(home), encoding="utf-8") as stream:
            proof: Any = json.load(stream)
    except FileNotFoundError:
        return None
    if not isinstance(proof, dict) or not {"copy", "instance", "first_seen", "home", "machine"} <= proof.keys():
        raise RegistrationChanged("This Lighthouse's saved registration cannot be verified.")
    return cast(Dict[str, Any], proof)


def _save_proof(home: str, proof: Dict[str, Any]) -> None:
    file = _file(home)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=os.path.dirname(file), delete=False) as stream:
        temporary = stream.name
        try:
            json.dump(proof, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, file)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


def _copy_key(home: str) -> str:
    from lighthouse.core.db.copy import identity_key
    return identity_key(home)


def _witness(home: str, instance: str) -> Optional[Dict[str, Any]]:
    with db.reading(root=home) as replica:
        position = changes.held(replica) if replica is not None else None
        if replica is None or not position or not position.get("scope"):
            raise RegistrationChanged("This Lighthouse's current replica cannot be verified.")
        found = replica.execute("SELECT first_seen, home, machine FROM instances WHERE id=?", (instance,)).fetchone() \
            if db.has(replica, TABLE) else None
    if not found:
        return None
    return dict(copy=_copy_key(home), instance=instance, first_seen=found[0], home=found[1], machine=found[2])


def refresh(home: str, proof: Dict[str, Any], now: Optional[float] = None) -> None:
    """Refresh exactly the prior registration. A concurrent removal cannot recreate it."""
    if proof["copy"] != _copy_key(home) or proof["instance"] != homes.home_id(home):
        raise RegistrationChanged("This Lighthouse's copy identity changed.")
    with db.transaction(root=home) as conn:
        if not db.has(conn, TABLE) or not conn.execute(
            "UPDATE instances SET started_at=? WHERE id=? AND first_seen=? AND home=? AND machine=?",
            (time.time() if now is None else now, proof["instance"], proof["first_seen"], proof["home"], proof["machine"]),
        ).rowcount:
            raise RegistrationChanged("This Lighthouse's confirmed registration was removed or replaced.")


def start(home: str) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Start an existing copy offline only with locally corroborated prior registration."""
    if not homes.copied(home):
        return register(home), None
    from lighthouse.agents.execution.runtime import agents
    me = homes.home_id(home)
    witness = _witness(home, me)
    proof = _read_proof(home)
    if proof is not None and witness != proof:
        raise RegistrationChanged("This Lighthouse's confirmed registration or replica has changed.")
    if proof is None and witness is None:
        me = register(home)
        # Read the server's committed row. Replica application may lag the
        # registration acknowledgement during initial provisioning.
        with db.transaction(root=home) as conn:
            found = conn.execute("SELECT first_seen, home, machine FROM instances WHERE id=?", (me,)).fetchone()
        if not found:
            raise RegistrationChanged("This Lighthouse's initial registration could not be confirmed.")
        proof = dict(copy=_copy_key(home), instance=me, first_seen=found[0], home=found[1], machine=found[2])
        _save_proof(home, proof)
        return me, None
    proof = proof or witness
    assert proof is not None
    if proof["home"] != os.path.abspath(home) or proof["machine"] != socket.gethostname():
        raise RegistrationChanged("This Lighthouse's existing registration is for a different home or machine.")
    try:
        refresh(home, proof)
    except UpstreamDown:
        if _read_proof(home) != proof or _witness(home, me) != proof:
            raise RegistrationChanged("This Lighthouse has no confirmed registration for offline startup.") from None
        agents.own(me)
        return me, proof
    _save_proof(home, proof)
    agents.own(me)
    return me, None


def listed(instance: str) -> Optional[bool]:
    """(step 45) Whether `instance` has its row in the server's instances: False once `lighthouse server remove` took it
    off (removed, not merely down: a stopped instance keeps its row); None where that can't be read (no table yet)."""
    with db.reading() as conn:
        if conn is None or not db.has(conn, TABLE):
            return None
        return conn.execute("SELECT 1 FROM instances WHERE id = ?", (instance,)).fetchone() is not None


def get(instance: str) -> Optional[Dict[str, Any]]:
    with db.reading(rows=True) as conn:
        if conn is None or not db.has(conn, TABLE):
            return None
        r = conn.execute(f"SELECT {', '.join(COLUMNS)} FROM instances WHERE id = ?", (instance,)).fetchone()
    return dict(r) if r else None


def every() -> List[Dict[str, Any]]:
    with db.reading(rows=True) as conn:
        if conn is None or not db.has(conn, TABLE):
            return []
        return [dict(r) for r in conn.execute(f"SELECT {', '.join(COLUMNS)} FROM instances ORDER BY first_seen, id")]


def told_by(seen: Optional[Callable[[], Seen]]) -> None:
    """(module doc) Where whether each instance is up is read from now on: the agent service's router link's `seen`."""
    global _up, _up_seen
    _up, _up_seen = seen, (0.0, None)


def _seen_now() -> Seen:
    global _up_seen
    if _up is None:
        return None
    at, seen = _up_seen
    if at and time.monotonic() - at < UP_KEPT:
        return seen
    try:
        got = _up()
        seen = (dict(got[0]), bool(got[1])) if got is not None else None   # (a copy: the link's goes on changing)
    except Exception:  # noqa: BLE001 - not known: no instance said down
        seen = None
    _up_seen = (time.monotonic(), seen)
    return seen


def seen_again() -> Seen:
    """(I3) The router's word read again now, whatever was kept (the agent service's watch, every UP_WATCH s)."""
    global _up_seen
    _up_seen = (0.0, None)
    return _seen_now()


def _up_of(seen: Seen, instance: str) -> Optional[bool]:
    """Whether `instance` is up as the router said: its word where it lists it; else down once it has run past its grace
    (settled), not known before then -- or where it did not answer."""
    if seen is None:
        return None
    up, settled = seen
    if instance in up:
        return up[instance]
    return False if settled else None


def places(channels: Optional[Iterable[str]] = None) -> Dict[str, Dict[str, Any]]:
    """(module doc) Every agent of another instance than this one, with where it runs and whether that is up."""
    from lighthouse.agents.execution.runtime import agents
    owners = agents.others() if channels is None else agents.others(tuple(channels))
    if not owners:
        return {}
    rows = ({r["id"]: r for r in every()} if channels is None else
            {owner: get(owner) for owner in set(owners.values())})
    seen = _seen_now()
    out: Dict[str, Dict[str, Any]] = {}
    for agent, owner in owners.items():
        row = rows.get(owner) or {}
        out[agent] = {"name": str(row.get("name") or owner[:8]), "home": str(row.get("home") or ""),
                      "up": _up_of(seen, owner)}
    return out


def now(home: str) -> Dict[str, Any]:
    """(module doc) The instances of `home`'s server, this one's and the first's ids, and each up or not."""
    from lighthouse.agents.execution.runtime import agents
    from lighthouse.core import home as homes
    rows = every()
    seen = _seen_now()
    return {"own": agents.own_instance, "first": rows[0]["id"] if rows else None,
            "split": homes.is_instance(home),
            "instances": [{"id": r["id"], "name": str(r["name"]), "home": str(r["home"]), "machine": str(r["machine"]),
                           "up": True if r["id"] == agents.own_instance else _up_of(seen, r["id"])} for r in rows]}


Send = Callable[[str, str, Dict[str, Any], float], Any]
_route: Optional[Send] = None


def route_by(send: Optional[Send]) -> None:
    """(module doc) Where a platform's ask of another instance's platform is sent from now on (None: nowhere)."""
    global _route
    _route = send


def route(to: str, op: str, args: Dict[str, Any], wait: float) -> Any:
    """(module doc) `op` of the instance `to`'s platform, through the router -> its answer; Refused, plainly, where
    there is no router to send it through."""
    from lighthouse.agents.model.errors import Refused
    if _route is None:
        raise Refused("this Lighthouse is its server's only instance (or not joined to its server's router yet): there is "
                      "no other instance to ask")
    return _route(to, op, dict(args or {}), float(wait))


Ask = Callable[[str, str, Dict[str, Any]], Any]
_ask: Optional[Ask] = None
#: (2026-12-15) The `ask` that types an agent's message (`lighthouse agents send`) into an agent of that instance's,
#: {actor, agent, ref, with, group, alone, text}: coordination's `_send_there`, answered there by its `deliver_routed`
#: (the agent service's `_routed`), which reads who asks and whom it reaches from the home's records -- not an AgentAPI
#: call, as AgentAPI's `send` carries no agent's Sender. The router checks it as a launch (router 1.3: launch.py's).
DELIVER = launch.DELIVER


def ask_by(send: Optional[Ask]) -> None:
    """(module doc) Where this agent service's ask of another instance's agent service is sent (None: nowhere)."""
    global _ask
    _ask = send


def ask(to: str, call: str, args: Dict[str, Any]) -> Any:
    """(module doc) AgentAPI's `call` of the instance `to`'s agent service, about one of its agents -> its answer;
    Refused, plainly, where there is no router to send it through, or that instance did not answer."""
    from lighthouse.agents.model.errors import Refused
    if _ask is None:
        raise Refused("this Lighthouse is not joined to its server's router: there is no other instance to ask")
    return _ask(to, call, dict(args or {}))


def refusal(agent: str, instance: Optional[str]) -> str:
    """(module doc) Why this instance does not hold or drive `agent`, which `instance` runs."""
    row = get(instance) if instance else None
    short = agent[:8]
    if row is None:
        return NOT_KNOWN.format(agent=short)
    return NOT_MINE.format(agent=short, name=row["name"], home=row["home"])
