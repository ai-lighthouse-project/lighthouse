"""A run on a client, as the agent service reaches it (DESIGN.md, "Step 32", 32.3c2): the agent's row names the client
its runs run on (Agent's `machine`, fixed at its start); its terminal or headless process is that machine's
supervisor's, reached through the machines service's socket for it (run/machines/<M>/supervisor.sock, core/home.py's
`machine_socket`) with this process's own supervisor token -- the machines service acts there as this client, so it
reaches what it started there and no more; its launch is made there (launch_there.py), by the client's own Lighthouse.

    LOCAL                         the home's own name, as a machine is named (none: the home too)
    on_clients()                  the harnesses whose runs can be placed on a client: those whose launcher says so
                                  (its `on_clients`, harness contract 9)
    placeable(machine, harness, cwd)
                                  a new agent's machine and folder checked as far as the home can (it is listed; its
                                  harness runs there) -> its folder, as said; SessionError, in plain words, else.
                                  What only the machine can tell (its commit, its window, its folder) is checked as
                                  its run launches: There's `probe`
    There(machine)                that machine as a run's place: its listing, node folder, Lighthouse script there, and
                                  supervisor client (`client`, kept, made again once lost)
      .probe(cwd, commit)         launch_there's `probe` there -> its folder there; SessionError: why not
      .later(socket_name)         the argv and environment of drivers/later.py waiting at <node>/run/launch/<name>.sock
      .launch(run)                launch_there's `launch` there -> what it said; SessionError: why not
"""

import json
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple, cast

from lighthouse.agents.execution.runtime.errors import SessionError
from lighthouse.core import home
from lighthouse.core.clients import supervisor as sv
from lighthouse.core.machines import store

LOCAL = store.LOCAL
HELPER = "lighthouse.agents.execution.runtime.launch_there"
SOURCE_HELPER = "lighthouse.agents.context.sources.there"      # (32.3d2: the context layer's own, run there by name)
LATER = "lighthouse.agents.execution.runtime.drivers.later"
SCRIPT = os.path.join("run", "bin", "lighthouse-python")       # (core/machines/client.py's PYTHON_SCRIPT, on the client)
HELPER_WAIT = 120.0                                         # how long a probe or a launch there may take

_clients: Dict[str, sv.Client] = {}


def on_clients() -> List[str]:
    """The harnesses a run can be placed on a client with, by name: those whose launcher says so (`on_clients`)."""
    from lighthouse.agents.execution import harnesses
    return [name for name, h in harnesses.HARNESSES.items() if getattr(h, "on_clients", False)]


def placeable(machine: str, harness: str, cwd: str) -> str:
    """A new agent's `machine` and `cwd` there, checked as far as the home can (module doc) -> `cwd`; SessionError."""
    from lighthouse.agents.execution import harnesses
    able = on_clients()
    if harness not in able:
        h = harnesses.HARNESSES.get(harness)
        named = [harnesses.HARNESSES[n].label or n for n in able]
        raise SessionError(f"{(h.label if h is not None else '') or harness} can't run on another machine yet: "
                           f"{' and '.join(named) or 'no harness'} can. Start it here, or on {machine} with one of "
                           f"those")
    entry = listed(machine)
    if entry is None:
        raise SessionError(f"no machine {machine}: Settings -> Machines lists those an agent can run on")
    cwd = (cwd or "").strip() or "~"
    if not (os.path.isabs(cwd) or cwd == "~" or cwd.startswith("~/")):
        raise SessionError(f"an agent on {machine} works in a folder there: a full path, or ~/... (not {cwd!r})")
    return cwd


def listed(machine: str) -> Optional[Dict[str, Any]]:
    """`machine` as the home lists it (machines.json), or None."""
    return next((dict(e) for e in store.load(home.HOME) if e.get("name") == machine), None)


class There:
    """A run's machine, as the agent service reaches it (module doc)."""

    def __init__(self, machine: str):
        entry = listed(machine)
        if entry is None:
            raise SessionError(f"no machine {machine} now: it was taken off Settings -> Machines")
        self.machine = machine
        self.node = str(entry.get("home") or "")
        if not os.path.isabs(self.node):
            raise SessionError(f"{machine} is not a client of this home (its folder there is not known): an agent "
                               f"runs on a client that dialed in (`lighthouse client connect` there)")
        self.script = os.path.join(self.node, SCRIPT)

    def client(self) -> sv.Client:
        """Its supervisor, through the machines service's socket for it, as this process's own client; kept, and made
        again once lost. SessionError: not reachable now."""
        held = _clients.get(self.machine)
        if held is not None and held.lost is None:
            return held
        own = sv.supervised()                        # (this process's own token: it reaches what it started there)
        if own is None:
            raise SessionError(f"{self.machine}: this agent service runs under no supervisor, so it reaches no machine")
        try:
            made = sv.Client(home.machine_socket(home.HOME, self.machine), own[1])
        except (sv.Refused, OSError) as exc:
            raise SessionError(f"{self.machine} is not reachable now ({exc}): Settings -> Machines says why") from None
        _clients[self.machine] = made
        return made

    def _helper(self, mode: str, asked: Dict[str, Any], wait: float = HELPER_WAIT, module: str = HELPER
                ) -> Dict[str, Any]:
        """launch_there's `mode` run there (or another helper `module`'s: SOURCE_HELPER), `asked` its input -> its
        answer; SessionError: it did not answer."""
        c = self.client()
        name = f"launch-there-{uuid.uuid4().hex[:12]}"
        spec = {"name": name, "argv": [self.script, "-P", "-m", module, mode], "env": {"LIGHTHOUSE_HOME": self.node},
                "cwd": self.node, "stdin": "pipe", "output": "ring", "client": True,
                "labels": {"kind": "launch_there", "machine": self.machine}}
        try:
            c.start(spec)
            c.input(name, json.dumps(asked).encode())
            c.close_input(name)
            code = c.wait(name, wait)
            data, _start, _end, _reset, _code = c.output(name, 0)
        except sv.Refused as exc:
            raise SessionError(f"{self.machine}: its launch there could not run ({exc}). Was the client connected "
                               f"on this commit (`lighthouse client connect` there)?") from None
        finally:
            try:
                c.collect(name)
            except sv.Refused:
                pass
        line = next((x for x in reversed(data.decode("utf-8", "replace").splitlines()) if x.startswith("{")), "")
        try:
            got: Any = json.loads(line) if line else {}
        except ValueError:
            got = {}
        out: Dict[str, Any] = {str(k): v for k, v in cast(Dict[Any, Any], got).items()} if isinstance(got, dict) else {}
        if not out:
            raise SessionError(f"{self.machine}: its launch there said nothing we read (exit {code}): "
                               f"{data.decode('utf-8', 'replace').strip()[-400:]}")
        if out.get("refused"):
            raise SessionError(str(out["refused"]))
        return out

    def probe(self, cwd: str, commit: str, make: bool = False) -> Tuple[str, str]:
        """Whether a run can be launched there (launch_there's `probe`) -> (its folder there, the window's address);
        SessionError: why not, in plain words. `make` (32.3d1, a new agent's): its folder made there where it is not,
        as its executor makes its own."""
        out = self._helper("probe", {"cwd": cwd, "commit": commit, "machine": self.machine,
                                     **({"make": True} if make else {})}, 60.0)
        return str(out["cwd"]), str(out["platform"])

    def later(self, name: str) -> Tuple[List[str], Dict[str, str]]:
        """drivers/later.py there, waiting for its launch at its socket -- worked out there, for `name` (core/home.py's
        `launch_socket`: the client's own temporary folder where its node folder's path is too long) -> (argv, env)."""
        return [self.script, "-P", "-m", LATER, "--launch", self.node, name], {"LIGHTHOUSE_HOME": self.node}

    def source_spec(self, name: str, token: str) -> Dict[str, Any]:
        """(32.3d2) Context source `name`'s copy for this client, worked out there (launch_there's `source`) -> {spec,
        socket}; SessionError: why not."""
        return self._helper("source", {"name": name, "token": token}, 60.0, module=SOURCE_HELPER)

    def launch(self, run: Dict[str, Any]) -> Dict[str, Any]:
        """launch_there's `launch` there for `run` -> what it said; SessionError: why it was not launched."""
        return self._helper("launch", dict(run, machine_name=self.machine))

    def tell_later(self, name: str, error: str) -> bool:
        """The run `name`'s later.py there told why it was not launched (launch_there's `tell`), so its terminal says
        it and ends. Whether it was told."""
        try:
            self._helper("tell", {"name": name, "error": error}, 30.0)
            return True
        except SessionError:
            return False


def extra_env(env: Dict[str, str]) -> Dict[str, str]:
    """What a run's launch added to this process's own environment: what a run there is given beside the user's."""
    return {k: v for k, v in env.items() if os.environ.get(k) != v}


def commit() -> str:
    """The commit this home runs (its agent service's checkout; a copy `serve` made: the one it was copied from), ""
    where not known."""
    from lighthouse.core.machines import client
    return client.commit_of(client.CHECKOUT) or ""


def forget(machine: str) -> None:
    held = _clients.pop(machine, None)
    if held is not None:
        try:
            held.close()
        except Exception:  # noqa: BLE001
            pass


__all__ = ["LOCAL", "There", "commit", "extra_env", "forget", "listed", "on_clients", "placeable"]
