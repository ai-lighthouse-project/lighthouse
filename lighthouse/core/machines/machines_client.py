"""machines 1.11's clients and types: GENERATED from lighthouse/core/machines/machines.json by `python -m
lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).

    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name
    Client           its ops over client.py's Client (`connect(path, **options)`); AsyncClient over aio.py's
                     (`aconnect(path, **options)`, connected on its first call)
    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)
"""

from typing import Any, Dict, Iterator, List, Literal, Optional, Protocol, Sequence, Type, Union, cast

try:
    from typing_extensions import NotRequired, TypedDict
except ImportError:                                  # (the standard library's, where it is not there)
    from typing import NotRequired, TypedDict

from lighthouse.utils import rpc
from lighthouse.utils.rpc import aio

INTERFACE = "machines"
VERSION = "1.11"

#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)
Number = Union[int, float]


#: how a machine is reached now
Reach = Literal["connecting", "reachable", "unreachable"]


class Machine(TypedDict):
    """a machine, as machines.json lists it"""
    name: str
    """its name: letters, digits, '.', '_', '-' (not 'local')"""
    reach: List[str]
    """the command that runs a Python 3 on it, its program to follow: ["ssh", "vm", "python3"], ["ssh", "vm", "docker",
    "exec", "-i", "sbx-7", "python3"] (a trailing "-" dropped)"""
    home: str
    """its Lighthouse folder there (~ its user's home): the bundle, its supervisor's run/ and logs/"""
    dialed: Optional[bool]
    """(1.5) whether it is a client that dialed in -- reached the way back over its own link
    (lighthouse/core/link/back.py), as `lighthouse client connect` lists it -- not one this home reaches itself (as
    `list` says it)"""
    client: Optional[bool]
    """(1.6) whether it is a client of this home: one that joined it (`lighthouse client connect`: a Lighthouse of its
    own there, with its window and endpoints), where an agent's run can be placed (step 32.3d1) -- not a machine lent to
    it (step 27.3), nor one it reaches itself, though both may be dialed"""
    used: Optional[bool]
    """(1.7) whether this home uses it as a client of its own: places agents' commands and apps there. Absent: yes (a
    machine listed before 1.7, or one that joined or was lent); a machine added by kind or by `lighthouse machines add`
    is not until `use`"""
    folders: Optional[List[str]]
    """(1.7) its Lighthouse folders, looked through for instances (`instances`); absent: ~/.lighthouse,
    ~/.lighthouse-clients, ~/.lighthouse-node*"""
    window: Optional[bool]
    """(1.8) false: a client that joined with no window onto this home's page (`lighthouse client connect --no-window`),
    where an agent's run can't be placed; absent: one with a window, or no client"""
    instance: Optional[bool]
    """(1.9) true: a Lighthouse instance of this server's on that machine, `home` its home there -- its link's far end
    serves the server's database, log and router in its data folder there; never a client (`used` false). Listed only in
    a server's folder"""


class State(TypedDict):
    """a machine as its link is now"""
    name: str
    state: Reach
    since: Number
    """since when (time.time())"""
    why: Optional[str]
    """why it is unreachable: how its last link ended, or its last try failed"""
    tries: int
    """links tried since the service started"""
    pid: Optional[int]
    """its supervisor's pid there (its last link's)"""
    started: Optional[bool]
    """whether its last link started its supervisor"""
    version: Optional[str]
    """the bundle its far end runs"""
    sent: Optional[bool]
    """whether its last link sent the bundle (it had not that version)"""
    python: Optional[List[int]]
    """its Python's version"""
    there: Optional[str]
    """its Lighthouse folder's real path there"""
    machine: Optional[str]
    """its host name, as it says"""
    said: Optional[str]
    """(1.4) what its reach wrote during its last failed try, the lines worth showing (causes.py: at most 8, 600
    characters; what looks like a secret cut out); none while reachable"""
    hint: Optional[str]
    """(1.4) the cause of its last failed try in plain words, and what to do, where its words name one known
    (causes.py); none else"""
    next: Optional[Number]
    """(1.4) when its link is tried next (time.time()), waiting out its backoff; none while a try is on, or it is
    reachable"""
    relisted: Optional[bool]
    """(1.7) told once its entry changed (`use`, `unuse`): the list read again"""


class Step(TypedDict):
    """a step of a job"""
    text: str
    """what it does, in words"""
    state: str
    """doing, done or failed"""
    said: str
    """what came of it, in words ('' for nothing yet)"""


class Asking(TypedDict):
    """what a job asks, waiting for its answer (`answer`): `folder` is there already on `machine`, where `source` (a
    folder of the home's machine) was to be copied"""
    id: str
    """this question's own"""
    kind: str
    """folder_there"""
    folder: str
    """the path there that is there already"""
    machine: str
    source: str
    """the folder to be copied"""


class Job(TypedDict):
    """an add or a remove, as it goes"""
    id: str
    what: str
    """add or remove"""
    machine: str
    """the machine's name"""
    title: str
    """what it does, in words: "Adding vm\""""
    state: str
    """running, done or failed"""
    error: str
    """why it failed ('' for none)"""
    steps: List[Step]
    started: Number
    """when (time.time())"""
    ended: Optional[Number]
    result: Dict[str, Any]
    """an add's: {machine, folder} -- the folder copied in, else the home folder there"""
    asking: Optional[Asking]
    """what it asks now, waiting"""


class Details(TypedDict):
    """what is known of a machine: each one listed, and each added by kind and not listed (an add cut off, or listed no
    more)"""
    name: str
    listed: bool
    """whether machines.json lists it"""
    made: bool
    """whether it was added by kind (`create`): `delete` removes it, and what adding it made"""
    kind: Optional[str]
    """ssh, gcloud, container or command (one added by kind)"""
    python: Optional[str]
    """its Python's version: "3.11.2\""""
    hostname: Optional[str]
    """its host name, as it says"""
    home_dir: Optional[str]
    """its user's home folder there"""
    made_home: Optional[bool]
    """whether adding it made Lighthouse's folder there (removing it deletes that folder only then)"""
    added: Optional[Number]
    """when it was added by kind"""
    container: Optional[Dict[str, Any]]
    """the container started for it: {name, host, image}"""
    copied: Optional[Dict[str, Any]]
    """the folder copied in: {from, to, how, files, bytes}"""


class Server(TypedDict):
    """a Lighthouse home started on a machine (1.2; servers.py), as <home>/servers.json keeps it"""
    machine: str
    state: str
    """running (its platform answers), stopped (it does not) or unreachable (the machine is not, or could not be asked)
    """
    code: Optional[str]
    """where Lighthouse was copied there"""
    home: Optional[str]
    """its home there, as said (~/.lighthouse)"""
    port: Optional[int]
    """its platform's port there"""
    address: Optional[str]
    """its platform's address there, as its run/address.json said it: http://127.0.0.1:<port>"""
    started: Optional[Number]
    """when it was started"""
    commit: Optional[str]
    """the commit of the checkout copied there"""
    lent: Optional[str]
    """(1.3) the name this machine is listed by in that home while it is lent to it; null: not lent"""
    joined: Optional[bool]
    """(1.5) whether this machine joined that home (one already running there), not started it: never stopped from here
    """
    window: Optional[bool]
    """(1.8) false: lent with no window onto that home's page (`lend`'s `window`)"""


class Listing(TypedDict):
    """(1.11, step 35) a folder's folders on a machine, as listdir.py lists them"""
    dir: str
    """the folder listed, a full path there"""
    home: str
    """its user's home folder there"""
    folders: List[str]
    """its folders' names, in order; hidden ones (".name") left out"""
    more: bool
    """whether there were more folders than one listing gives"""


class Found(TypedDict):
    """(1.7) a machine's Lighthouse folders looked through (probe.py, reading only): the instances in them, and each
    folder it could not read or found nothing in, and why"""
    machine: str
    """the machine: `local` for this home's own"""
    folders: List[str]
    """the folders looked through"""
    host: Optional[str]
    """its host's name, as it says it"""
    user: Optional[str]
    """the user it was read as"""
    found: List[Dict[str, Any]]
    """each instance: {kind: server | client | node, path, running, ...} (probe.py's); a server this home: `this`; a
    node this home's: `mine`"""
    said: List[Dict[str, Any]]
    """each folder it could not read or found nothing in: {folder, why}"""
    error: Optional[str]
    """why the machine could not be looked at now (unreachable, no python3 there, no answer in time): found and said
    empty"""


ERRORS: Dict[str, Type[rpc.Error]] = {}


class Handlers(Protocol):
    """What a server of machines implements: each op, its arguments by name."""

    def add(self, name: str, reach: Sequence[str], home: str = "~/.lighthouse-node", client: bool = False,
            used: Optional[bool] = None, folders: Optional[Sequence[str]] = None, window: Optional[bool] = None,
            instance: bool = False) -> Machine:
        """A machine listed and a link kept up to it from now on. Refused: a name not one, or taken, or a reach not a
        command."""
        ...

    def remove(self, name: str) -> bool:
        """A machine no longer listed: its link closed, its socket on the home removed. What runs in its supervisor
        there runs on. Whether there was one."""
        ...

    def list(self) -> List[Machine]:
        """The machines listed, as machines.json says."""
        ...

    def state(self, name: Optional[str] = None) -> List[State]:
        """Each machine's link as it is now (`name`: that one's alone; not_found where it is not listed)."""
        ...

    def watch(self) -> Iterator[State]:
        """Each machine's State, then each again as it changes (a machine removed: its last State, `unreachable`, its
        `why` saying so), until the watcher hangs up."""
        ...

    def create(self, name: str, kind: str, fields: Dict[str, Any] = {}, folder: Optional[str] = None,
               to: Optional[str] = None, home: str = "~/.lighthouse-node", folders: Optional[Sequence[str]] = None
               ) -> Job:
        """A machine added by kind, as a job: a container started first (kind container, on `fields.on`: local or a
        machine listed), Python tested there (3.9 or newer), the folder `folder` of the home's machine copied in (to
        `to`, else <its home folder there>/<its name>; something there already: the job asks first -- `answer`), then
        the machine listed and its link watched coming up. `fields`, each kind's: ssh {host, user?, key?, port?}, gcloud
        {zone, instance, project}, container {image?, on?}, command {command}. Invalid: a name taken or not one, a kind
        or field not one, a folder not there."""
        ...

    def delete(self, name: str) -> Job:
        """A machine added by kind removed, as a job: taken off the list, its container deleted (only one started for
        it, still carrying its label) -- or, where adding it made Lighthouse's folder there, Lighthouse stopped there
        and that folder deleted; a folder copied onto a server stays. Refused: one not added by kind (`remove` takes it
        off the list); not_found: no such machine."""
        ...

    def jobs(self) -> List[Job]:
        """Each job running, and each ended in the last ten minutes, oldest first."""
        ...

    def answer(self, job: str, choice: str, folder: Optional[str] = None) -> Job:
        """The answer to what job `job` asks now: `choice` into (copy into the folder there), other (into `folder`, a
        full path there: asked again if that is there too) or skip (no copy) -> the job. not_found: it asks nothing now.
        """
        ...

    def details(self) -> List[Details]:
        """What is known of each machine listed, and of each added by kind and not listed."""
        ...

    def serve(self, name: str, home: Optional[str] = None, port: Optional[int] = None, to: Optional[str] = None) -> Job:
        """A Lighthouse home started on machine `name` (1.2; DESIGN.md, "Step 27", 1), as a job: Node (22.13 or newer)
        and Python (3.11 or newer) checked there, this machine's Lighthouse checkout copied in (to `to`, else <its home
        folder there>/lighthouse; something there already: the job asks first, as an add's copy does -- `answer`),
        installed and built there, and its home `home` started (`lighthouse --home <home> start --port <port>`); kept in
        <home>/servers.json. Invalid: a home, port or folder not one, or Lighthouse here not a checkout. not_found: no
        such machine."""
        ...

    def unserve(self, name: str) -> Job:
        """The Lighthouse home started on machine `name` stopped (`lighthouse --home <home> stop --all` there), as a
        job; its record dropped, its folders left there. not_found: none was started there."""
        ...

    def servers(self) -> List[Server]:
        """Each Lighthouse home started on a machine, with whether its platform answers now (asked there, the answer
        kept 20 s)."""
        ...

    def lend(self, name: str, named: Optional[str] = None, window: Optional[bool] = None) -> Job:
        """(1.3) This machine lent to the Lighthouse home started on machine `name`, as a job: from now on the way back
        over that machine's link is answered (each a command run here, as this machine's user), and that home lists this
        machine as `named` (default: what this home calls its machine, else its host name), its Lighthouse folder here
        <home>/windows/<name>/node; done once that home reaches it. Invalid: the machine not reachable now, or `named`
        not a name, or that home lists another machine by it. not_found: no home was started there."""
        ...

    def join(self, name: str, home: Optional[str] = None, code: Optional[str] = None) -> Job:
        """(1.5) The Lighthouse home already running on machine `name` (its folder there `home`, ~/.lighthouse by
        default) joined, as a job, for this machine to be its client (`lighthouse client connect`): its address read
        there, its code folder found (`code`, else what its own agents/bin/lighthouse runs, else ~/lighthouse), and kept
        as joined -- lending then works as for a home started from here; a joined home is never stopped from here.
        Invalid: this machine, a path not full, or a home started from here kept there already. not_found: no such
        machine."""
        ...

    def retry(self, name: str) -> State:
        """(1.4) Machine `name`'s link tried again at once, where it is down and waits out its backoff -- its backoff
        from its first again; one being tried, or up: nothing done. Its State as it was asked; not_found where it is not
        listed."""
        ...

    def instances(self) -> List[Found]:
        """(1.7) The Lighthouse instances on each machine: its Lighthouse folders looked through, reading only -- this
        home's own machine here, each other one reachable over its link, a program its supervisor there runs once
        (python3 there); this home's own folders, and its clients' folder, looked through here too. One that can't be
        looked at now says why (Found's `error`)."""
        ...

    def use(self, name: str) -> Machine:
        """(1.7) Machine `name` used by this home as a client of its own from now on (Machine's `used`): the user's
        'Start a client here'; its folder there marked so (node.json). not_found: it is not listed."""
        ...

    def unuse(self, name: str) -> Machine:
        """(1.7) Machine `name` no longer used by this home as a client (what runs there runs on; nothing new is placed
        there); its folder there marked so. not_found: it is not listed."""
        ...

    def folders(self, name: str, folders: Optional[Sequence[str]] = None) -> List[str]:
        """(1.7) Machine `name`'s Lighthouse folders (`local`: this home's own machine's): as they are (`folders` null),
        or said ([]: the defaults again) -> them. not_found: it is not listed."""
        ...

    def listing(self, name: str, dir: Optional[str] = None) -> Listing:
        """(1.11, step 35) Machine `name`'s folders in `dir` (none: its home folder), folders only, for a start box's
        Browse… -- listed there as listdir.py says them, by a program run once on it through its supervisor (`local`: in
        this process); nothing placed there, nothing kept. -> {dir, home, folders, more}. not_found: it is not listed;
        unavailable: its link is down, or it does not answer; invalid: `dir` is not a folder there."""
        ...

    def starting(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
                 port: Optional[int] = None, client: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """(1.7, DESIGN.md "Step 34") What starting it would run, running nothing -- for the user's confirmation: {what,
        machine, folder, port, command}. `what`: server (a new server on `machine` -- here, a home at `folder` started
        from this checkout; another, step 27's serve, its home `folder`), found (the server found stopped at `path` on
        `machine`, started by its own lighthouse), client (this machine a client of the server found running at `path`
        on `machine`, in `folder`: `lighthouse client connect --folder`). Invalid: why it can't (a folder holding
        another Lighthouse, a port in use here). not_found: no such machine."""
        ...

    def start(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
              port: Optional[int] = None, client: Optional[Dict[str, Any]] = None) -> Job:
        """(1.7) It started (`starting`'s), as a job -- only ever the user's click, once confirmed; never from a look
        (`instances`). (1.10) Also runs the reviewed client lifecycle jobs."""
        ...

    def unlend(self, name: str) -> Job:
        """(1.3) This machine taken back from the Lighthouse home on machine `name`: at once, each command the way back
        runs here for it ended and new ones refused; then, as a job, the machine it lists removed there (where lending
        listed it) and the supervisor of its folder here stopped, with what it ran. not_found: this machine is not lent
        to it."""
        ...


class Client:
    """machines's ops, typed, over rpc.Client."""

    def __init__(self, link: rpc.Client) -> None:
        self.rpc = link

    def add(self, name: str, reach: Sequence[str], home: str = "~/.lighthouse-node", client: bool = False,
            used: Optional[bool] = None, folders: Optional[Sequence[str]] = None, window: Optional[bool] = None,
            instance: bool = False, *, timeout: Optional[float] = None) -> Machine:
        """A machine listed and a link kept up to it from now on. Refused: a name not one, or taken, or a reach not a
        command."""
        return cast(Machine, self.rpc.call("add", {"name": name, "reach": reach, "home": home, "client": client, "used": used, "folders": folders, "window": window, "instance": instance},
                                                  timeout=timeout))

    def remove(self, name: str, *, timeout: Optional[float] = None) -> bool:
        """A machine no longer listed: its link closed, its socket on the home removed. What runs in its supervisor
        there runs on. Whether there was one."""
        return cast(bool, self.rpc.call("remove", {"name": name}, timeout=timeout))

    def list(self, *, timeout: Optional[float] = None) -> List[Machine]:
        """The machines listed, as machines.json says."""
        return cast(List[Machine], self.rpc.call("list", {}, timeout=timeout))

    def state(self, name: Optional[str] = None, *, timeout: Optional[float] = None) -> List[State]:
        """Each machine's link as it is now (`name`: that one's alone; not_found where it is not listed)."""
        return cast(List[State], self.rpc.call("state", {"name": name}, timeout=timeout))

    def watch(self, *, timeout: Optional[float] = None) -> rpc.Feed[State]:
        """Each machine's State, then each again as it changes (a machine removed: its last State, `unreachable`, its
        `why` saying so), until the watcher hangs up."""
        return self.rpc.feed("watch", {}, timeout=timeout)

    def create(self, name: str, kind: str, fields: Dict[str, Any] = {}, folder: Optional[str] = None,
               to: Optional[str] = None, home: str = "~/.lighthouse-node", folders: Optional[Sequence[str]] = None, *,
               timeout: Optional[float] = None) -> Job:
        """A machine added by kind, as a job: a container started first (kind container, on `fields.on`: local or a
        machine listed), Python tested there (3.9 or newer), the folder `folder` of the home's machine copied in (to
        `to`, else <its home folder there>/<its name>; something there already: the job asks first -- `answer`), then
        the machine listed and its link watched coming up. `fields`, each kind's: ssh {host, user?, key?, port?}, gcloud
        {zone, instance, project}, container {image?, on?}, command {command}. Invalid: a name taken or not one, a kind
        or field not one, a folder not there."""
        return cast(Job, self.rpc.call("create", {"name": name, "kind": kind, "fields": fields, "folder": folder, "to": to, "home": home, "folders": folders},
                                                 timeout=timeout))

    def delete(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """A machine added by kind removed, as a job: taken off the list, its container deleted (only one started for
        it, still carrying its label) -- or, where adding it made Lighthouse's folder there, Lighthouse stopped there
        and that folder deleted; a folder copied onto a server stays. Refused: one not added by kind (`remove` takes it
        off the list); not_found: no such machine."""
        return cast(Job, self.rpc.call("delete", {"name": name}, timeout=timeout))

    def jobs(self, *, timeout: Optional[float] = None) -> List[Job]:
        """Each job running, and each ended in the last ten minutes, oldest first."""
        return cast(List[Job], self.rpc.call("jobs", {}, timeout=timeout))

    def answer(self, job: str, choice: str, folder: Optional[str] = None, *, timeout: Optional[float] = None) -> Job:
        """The answer to what job `job` asks now: `choice` into (copy into the folder there), other (into `folder`, a
        full path there: asked again if that is there too) or skip (no copy) -> the job. not_found: it asks nothing now.
        """
        return cast(Job, self.rpc.call("answer", {"job": job, "choice": choice, "folder": folder}, timeout=timeout))

    def details(self, *, timeout: Optional[float] = None) -> List[Details]:
        """What is known of each machine listed, and of each added by kind and not listed."""
        return cast(List[Details], self.rpc.call("details", {}, timeout=timeout))

    def serve(self, name: str, home: Optional[str] = None, port: Optional[int] = None, to: Optional[str] = None, *,
              timeout: Optional[float] = None) -> Job:
        """A Lighthouse home started on machine `name` (1.2; DESIGN.md, "Step 27", 1), as a job: Node (22.13 or newer)
        and Python (3.11 or newer) checked there, this machine's Lighthouse checkout copied in (to `to`, else <its home
        folder there>/lighthouse; something there already: the job asks first, as an add's copy does -- `answer`),
        installed and built there, and its home `home` started (`lighthouse --home <home> start --port <port>`); kept in
        <home>/servers.json. Invalid: a home, port or folder not one, or Lighthouse here not a checkout. not_found: no
        such machine."""
        return cast(Job, self.rpc.call("serve", {"name": name, "home": home, "port": port, "to": to}, timeout=timeout))

    def unserve(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """The Lighthouse home started on machine `name` stopped (`lighthouse --home <home> stop --all` there), as a
        job; its record dropped, its folders left there. not_found: none was started there."""
        return cast(Job, self.rpc.call("unserve", {"name": name}, timeout=timeout))

    def servers(self, *, timeout: Optional[float] = None) -> List[Server]:
        """Each Lighthouse home started on a machine, with whether its platform answers now (asked there, the answer
        kept 20 s)."""
        return cast(List[Server], self.rpc.call("servers", {}, timeout=timeout))

    def lend(self, name: str, named: Optional[str] = None, window: Optional[bool] = None, *,
             timeout: Optional[float] = None) -> Job:
        """(1.3) This machine lent to the Lighthouse home started on machine `name`, as a job: from now on the way back
        over that machine's link is answered (each a command run here, as this machine's user), and that home lists this
        machine as `named` (default: what this home calls its machine, else its host name), its Lighthouse folder here
        <home>/windows/<name>/node; done once that home reaches it. Invalid: the machine not reachable now, or `named`
        not a name, or that home lists another machine by it. not_found: no home was started there."""
        return cast(Job, self.rpc.call("lend", {"name": name, "named": named, "window": window}, timeout=timeout))

    def join(self, name: str, home: Optional[str] = None, code: Optional[str] = None, *, timeout: Optional[float] = None
             ) -> Job:
        """(1.5) The Lighthouse home already running on machine `name` (its folder there `home`, ~/.lighthouse by
        default) joined, as a job, for this machine to be its client (`lighthouse client connect`): its address read
        there, its code folder found (`code`, else what its own agents/bin/lighthouse runs, else ~/lighthouse), and kept
        as joined -- lending then works as for a home started from here; a joined home is never stopped from here.
        Invalid: this machine, a path not full, or a home started from here kept there already. not_found: no such
        machine."""
        return cast(Job, self.rpc.call("join", {"name": name, "home": home, "code": code}, timeout=timeout))

    def retry(self, name: str, *, timeout: Optional[float] = None) -> State:
        """(1.4) Machine `name`'s link tried again at once, where it is down and waits out its backoff -- its backoff
        from its first again; one being tried, or up: nothing done. Its State as it was asked; not_found where it is not
        listed."""
        return cast(State, self.rpc.call("retry", {"name": name}, timeout=timeout))

    def instances(self, *, timeout: Optional[float] = None) -> List[Found]:
        """(1.7) The Lighthouse instances on each machine: its Lighthouse folders looked through, reading only -- this
        home's own machine here, each other one reachable over its link, a program its supervisor there runs once
        (python3 there); this home's own folders, and its clients' folder, looked through here too. One that can't be
        looked at now says why (Found's `error`)."""
        return cast(List[Found], self.rpc.call("instances", {}, timeout=timeout))

    def use(self, name: str, *, timeout: Optional[float] = None) -> Machine:
        """(1.7) Machine `name` used by this home as a client of its own from now on (Machine's `used`): the user's
        'Start a client here'; its folder there marked so (node.json). not_found: it is not listed."""
        return cast(Machine, self.rpc.call("use", {"name": name}, timeout=timeout))

    def unuse(self, name: str, *, timeout: Optional[float] = None) -> Machine:
        """(1.7) Machine `name` no longer used by this home as a client (what runs there runs on; nothing new is placed
        there); its folder there marked so. not_found: it is not listed."""
        return cast(Machine, self.rpc.call("unuse", {"name": name}, timeout=timeout))

    def folders(self, name: str, folders: Optional[Sequence[str]] = None, *, timeout: Optional[float] = None
                ) -> List[str]:
        """(1.7) Machine `name`'s Lighthouse folders (`local`: this home's own machine's): as they are (`folders` null),
        or said ([]: the defaults again) -> them. not_found: it is not listed."""
        return cast(List[str], self.rpc.call("folders", {"name": name, "folders": folders}, timeout=timeout))

    def listing(self, name: str, dir: Optional[str] = None, *, timeout: Optional[float] = None) -> Listing:
        """(1.11, step 35) Machine `name`'s folders in `dir` (none: its home folder), folders only, for a start box's
        Browse… -- listed there as listdir.py says them, by a program run once on it through its supervisor (`local`: in
        this process); nothing placed there, nothing kept. -> {dir, home, folders, more}. not_found: it is not listed;
        unavailable: its link is down, or it does not answer; invalid: `dir` is not a folder there."""
        return cast(Listing, self.rpc.call("listing", {"name": name, "dir": dir}, timeout=timeout))

    def starting(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
                 port: Optional[int] = None, client: Optional[Dict[str, Any]] = None, *, timeout: Optional[float] = None
                 ) -> Dict[str, Any]:
        """(1.7, DESIGN.md "Step 34") What starting it would run, running nothing -- for the user's confirmation: {what,
        machine, folder, port, command}. `what`: server (a new server on `machine` -- here, a home at `folder` started
        from this checkout; another, step 27's serve, its home `folder`), found (the server found stopped at `path` on
        `machine`, started by its own lighthouse), client (this machine a client of the server found running at `path`
        on `machine`, in `folder`: `lighthouse client connect --folder`). Invalid: why it can't (a folder holding
        another Lighthouse, a port in use here). not_found: no such machine."""
        return cast(Dict[str, Any], self.rpc.call("starting", {"what": what, "machine": machine, "path": path, "folder": folder, "port": port, "client": client},
                                                              timeout=timeout))

    def start(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
              port: Optional[int] = None, client: Optional[Dict[str, Any]] = None, *, timeout: Optional[float] = None
              ) -> Job:
        """(1.7) It started (`starting`'s), as a job -- only ever the user's click, once confirmed; never from a look
        (`instances`). (1.10) Also runs the reviewed client lifecycle jobs."""
        return cast(Job, self.rpc.call("start", {"what": what, "machine": machine, "path": path, "folder": folder, "port": port, "client": client},
                                                timeout=timeout))

    def unlend(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """(1.3) This machine taken back from the Lighthouse home on machine `name`: at once, each command the way back
        runs here for it ended and new ones refused; then, as a job, the machine it lists removed there (where lending
        listed it) and the supervisor of its folder here stopped, with what it ran. not_found: this machine is not lent
        to it."""
        return cast(Job, self.rpc.call("unlend", {"name": name}, timeout=timeout))


class AsyncClient:
    """machines's ops, typed, over aio.AsyncClient (connected on its first call)."""

    def __init__(self, link: aio.AsyncClient) -> None:
        self.rpc = link

    async def add(self, name: str, reach: Sequence[str], home: str = "~/.lighthouse-node", client: bool = False,
                  used: Optional[bool] = None, folders: Optional[Sequence[str]] = None, window: Optional[bool] = None,
                  instance: bool = False, *, timeout: Optional[float] = None) -> Machine:
        """A machine listed and a link kept up to it from now on. Refused: a name not one, or taken, or a reach not a
        command."""
        return cast(Machine, await self.rpc.call("add", {"name": name, "reach": reach, "home": home, "client": client, "used": used, "folders": folders, "window": window, "instance": instance},
                                                        timeout=timeout))

    async def remove(self, name: str, *, timeout: Optional[float] = None) -> bool:
        """A machine no longer listed: its link closed, its socket on the home removed. What runs in its supervisor
        there runs on. Whether there was one."""
        return cast(bool, await self.rpc.call("remove", {"name": name}, timeout=timeout))

    async def list(self, *, timeout: Optional[float] = None) -> List[Machine]:
        """The machines listed, as machines.json says."""
        return cast(List[Machine], await self.rpc.call("list", {}, timeout=timeout))

    async def state(self, name: Optional[str] = None, *, timeout: Optional[float] = None) -> List[State]:
        """Each machine's link as it is now (`name`: that one's alone; not_found where it is not listed)."""
        return cast(List[State], await self.rpc.call("state", {"name": name}, timeout=timeout))

    async def watch(self, *, timeout: Optional[float] = None) -> aio.AsyncFeed:
        """Each machine's State, then each again as it changes (a machine removed: its last State, `unreachable`, its
        `why` saying so), until the watcher hangs up."""
        return await self.rpc.feed("watch", {}, timeout=timeout)

    async def create(self, name: str, kind: str, fields: Dict[str, Any] = {}, folder: Optional[str] = None,
                     to: Optional[str] = None, home: str = "~/.lighthouse-node",
                     folders: Optional[Sequence[str]] = None, *, timeout: Optional[float] = None) -> Job:
        """A machine added by kind, as a job: a container started first (kind container, on `fields.on`: local or a
        machine listed), Python tested there (3.9 or newer), the folder `folder` of the home's machine copied in (to
        `to`, else <its home folder there>/<its name>; something there already: the job asks first -- `answer`), then
        the machine listed and its link watched coming up. `fields`, each kind's: ssh {host, user?, key?, port?}, gcloud
        {zone, instance, project}, container {image?, on?}, command {command}. Invalid: a name taken or not one, a kind
        or field not one, a folder not there."""
        return cast(Job, await self.rpc.call("create", {"name": name, "kind": kind, "fields": fields, "folder": folder, "to": to, "home": home, "folders": folders},
                                                       timeout=timeout))

    async def delete(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """A machine added by kind removed, as a job: taken off the list, its container deleted (only one started for
        it, still carrying its label) -- or, where adding it made Lighthouse's folder there, Lighthouse stopped there
        and that folder deleted; a folder copied onto a server stays. Refused: one not added by kind (`remove` takes it
        off the list); not_found: no such machine."""
        return cast(Job, await self.rpc.call("delete", {"name": name}, timeout=timeout))

    async def jobs(self, *, timeout: Optional[float] = None) -> List[Job]:
        """Each job running, and each ended in the last ten minutes, oldest first."""
        return cast(List[Job], await self.rpc.call("jobs", {}, timeout=timeout))

    async def answer(self, job: str, choice: str, folder: Optional[str] = None, *, timeout: Optional[float] = None
                     ) -> Job:
        """The answer to what job `job` asks now: `choice` into (copy into the folder there), other (into `folder`, a
        full path there: asked again if that is there too) or skip (no copy) -> the job. not_found: it asks nothing now.
        """
        return cast(Job, await self.rpc.call("answer", {"job": job, "choice": choice, "folder": folder}, timeout=timeout
                                                       ))

    async def details(self, *, timeout: Optional[float] = None) -> List[Details]:
        """What is known of each machine listed, and of each added by kind and not listed."""
        return cast(List[Details], await self.rpc.call("details", {}, timeout=timeout))

    async def serve(self, name: str, home: Optional[str] = None, port: Optional[int] = None, to: Optional[str] = None,
                    *, timeout: Optional[float] = None) -> Job:
        """A Lighthouse home started on machine `name` (1.2; DESIGN.md, "Step 27", 1), as a job: Node (22.13 or newer)
        and Python (3.11 or newer) checked there, this machine's Lighthouse checkout copied in (to `to`, else <its home
        folder there>/lighthouse; something there already: the job asks first, as an add's copy does -- `answer`),
        installed and built there, and its home `home` started (`lighthouse --home <home> start --port <port>`); kept in
        <home>/servers.json. Invalid: a home, port or folder not one, or Lighthouse here not a checkout. not_found: no
        such machine."""
        return cast(Job, await self.rpc.call("serve", {"name": name, "home": home, "port": port, "to": to},
                                                      timeout=timeout))

    async def unserve(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """The Lighthouse home started on machine `name` stopped (`lighthouse --home <home> stop --all` there), as a
        job; its record dropped, its folders left there. not_found: none was started there."""
        return cast(Job, await self.rpc.call("unserve", {"name": name}, timeout=timeout))

    async def servers(self, *, timeout: Optional[float] = None) -> List[Server]:
        """Each Lighthouse home started on a machine, with whether its platform answers now (asked there, the answer
        kept 20 s)."""
        return cast(List[Server], await self.rpc.call("servers", {}, timeout=timeout))

    async def lend(self, name: str, named: Optional[str] = None, window: Optional[bool] = None, *,
                   timeout: Optional[float] = None) -> Job:
        """(1.3) This machine lent to the Lighthouse home started on machine `name`, as a job: from now on the way back
        over that machine's link is answered (each a command run here, as this machine's user), and that home lists this
        machine as `named` (default: what this home calls its machine, else its host name), its Lighthouse folder here
        <home>/windows/<name>/node; done once that home reaches it. Invalid: the machine not reachable now, or `named`
        not a name, or that home lists another machine by it. not_found: no home was started there."""
        return cast(Job, await self.rpc.call("lend", {"name": name, "named": named, "window": window}, timeout=timeout))

    async def join(self, name: str, home: Optional[str] = None, code: Optional[str] = None, *,
                   timeout: Optional[float] = None) -> Job:
        """(1.5) The Lighthouse home already running on machine `name` (its folder there `home`, ~/.lighthouse by
        default) joined, as a job, for this machine to be its client (`lighthouse client connect`): its address read
        there, its code folder found (`code`, else what its own agents/bin/lighthouse runs, else ~/lighthouse), and kept
        as joined -- lending then works as for a home started from here; a joined home is never stopped from here.
        Invalid: this machine, a path not full, or a home started from here kept there already. not_found: no such
        machine."""
        return cast(Job, await self.rpc.call("join", {"name": name, "home": home, "code": code}, timeout=timeout))

    async def retry(self, name: str, *, timeout: Optional[float] = None) -> State:
        """(1.4) Machine `name`'s link tried again at once, where it is down and waits out its backoff -- its backoff
        from its first again; one being tried, or up: nothing done. Its State as it was asked; not_found where it is not
        listed."""
        return cast(State, await self.rpc.call("retry", {"name": name}, timeout=timeout))

    async def instances(self, *, timeout: Optional[float] = None) -> List[Found]:
        """(1.7) The Lighthouse instances on each machine: its Lighthouse folders looked through, reading only -- this
        home's own machine here, each other one reachable over its link, a program its supervisor there runs once
        (python3 there); this home's own folders, and its clients' folder, looked through here too. One that can't be
        looked at now says why (Found's `error`)."""
        return cast(List[Found], await self.rpc.call("instances", {}, timeout=timeout))

    async def use(self, name: str, *, timeout: Optional[float] = None) -> Machine:
        """(1.7) Machine `name` used by this home as a client of its own from now on (Machine's `used`): the user's
        'Start a client here'; its folder there marked so (node.json). not_found: it is not listed."""
        return cast(Machine, await self.rpc.call("use", {"name": name}, timeout=timeout))

    async def unuse(self, name: str, *, timeout: Optional[float] = None) -> Machine:
        """(1.7) Machine `name` no longer used by this home as a client (what runs there runs on; nothing new is placed
        there); its folder there marked so. not_found: it is not listed."""
        return cast(Machine, await self.rpc.call("unuse", {"name": name}, timeout=timeout))

    async def folders(self, name: str, folders: Optional[Sequence[str]] = None, *, timeout: Optional[float] = None
                      ) -> List[str]:
        """(1.7) Machine `name`'s Lighthouse folders (`local`: this home's own machine's): as they are (`folders` null),
        or said ([]: the defaults again) -> them. not_found: it is not listed."""
        return cast(List[str], await self.rpc.call("folders", {"name": name, "folders": folders}, timeout=timeout))

    async def listing(self, name: str, dir: Optional[str] = None, *, timeout: Optional[float] = None) -> Listing:
        """(1.11, step 35) Machine `name`'s folders in `dir` (none: its home folder), folders only, for a start box's
        Browse… -- listed there as listdir.py says them, by a program run once on it through its supervisor (`local`: in
        this process); nothing placed there, nothing kept. -> {dir, home, folders, more}. not_found: it is not listed;
        unavailable: its link is down, or it does not answer; invalid: `dir` is not a folder there."""
        return cast(Listing, await self.rpc.call("listing", {"name": name, "dir": dir}, timeout=timeout))

    async def starting(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
                       port: Optional[int] = None, client: Optional[Dict[str, Any]] = None, *,
                       timeout: Optional[float] = None) -> Dict[str, Any]:
        """(1.7, DESIGN.md "Step 34") What starting it would run, running nothing -- for the user's confirmation: {what,
        machine, folder, port, command}. `what`: server (a new server on `machine` -- here, a home at `folder` started
        from this checkout; another, step 27's serve, its home `folder`), found (the server found stopped at `path` on
        `machine`, started by its own lighthouse), client (this machine a client of the server found running at `path`
        on `machine`, in `folder`: `lighthouse client connect --folder`). Invalid: why it can't (a folder holding
        another Lighthouse, a port in use here). not_found: no such machine."""
        return cast(Dict[str, Any], await self.rpc.call("starting", {"what": what, "machine": machine, "path": path, "folder": folder, "port": port, "client": client},
                                                                    timeout=timeout))

    async def start(self, what: str, machine: str, path: Optional[str] = None, folder: Optional[str] = None,
                    port: Optional[int] = None, client: Optional[Dict[str, Any]] = None, *,
                    timeout: Optional[float] = None) -> Job:
        """(1.7) It started (`starting`'s), as a job -- only ever the user's click, once confirmed; never from a look
        (`instances`). (1.10) Also runs the reviewed client lifecycle jobs."""
        return cast(Job, await self.rpc.call("start", {"what": what, "machine": machine, "path": path, "folder": folder, "port": port, "client": client},
                                                      timeout=timeout))

    async def unlend(self, name: str, *, timeout: Optional[float] = None) -> Job:
        """(1.3) This machine taken back from the Lighthouse home on machine `name`: at once, each command the way back
        runs here for it ended and new ones refused; then, as a job, the machine it lists removed there (where lending
        listed it) and the supervisor of its folder here stopped, with what it ran. not_found: this machine is not lent
        to it."""
        return cast(Job, await self.rpc.call("unlend", {"name": name}, timeout=timeout))


def connect(path: str, **options: Any) -> Client:
    """A Client of the machines server at `path`, connected (client.py's options)."""
    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))


def aconnect(path: str, **options: Any) -> AsyncClient:
    """An AsyncClient of the machines server at `path`, connected on its first call (aio.py's options)."""
    return AsyncClient(aio.AsyncClient(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))
