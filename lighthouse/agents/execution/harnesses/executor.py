"""An agent's executor, as its harness's translation reaches it (DESIGN.md, "Step 23": agents' tools run by apps): the
executor app's tools -- `run`, `output`, `input`, `stop`, `read`, `write`, `replace`, `list`, `stat`, `remove`, `move`,
`mkdir`, `grep`, `glob` -- are ordinary MCP tools of the agent, `<prefix><tool>`, called through the tool server its
contributions name (the platform's gateway endpoint for that agent), which routes each to the agent's executor.

    Machine                     what a run's machine tools go to (`Run.machine`, from the runtime's `machine_of`): the
                                agent, the tool server's url, the tools' prefix there, where the agent works
    register(home, m), registered(home, agent), forget(home, agent)
                                the relay's word of an agent's machine: <home>/run/executors/<agent>.json, written as
                                the agent is launched, read by the relay's /x/<agent>/ routes on each connection;
                                taken back as one is launched with no executor, and as it is discarded. Since step
                                32.3b1 it holds no run token (written without its `env`'s): each call of the routes
                                carries its run's, and the relay passes that on; one written before (32.2b-32.3a)
                                holds it, and the relay uses it for a call that carries none (model_calls/
                                machines.py) -- only while that run is live and not yet started again (32.3c0:
                                runtime/old_rule.py's `stored`)
    stored(home), unstore(home, agent)
                                (32.3c0) the agents whose file still holds a run token (written before 32.3b1); one's
                                file written again without it
    route(relay, agent, kind)   the relay's address of an agent's translation: <relay>/x/<agent>/<kind> (ws:// for
                                "exec")
    ExecutorError, result_of(result)
                                the executor's refusal, in its words; an MCP tool result as its answer
    Where                       where a translation's paths are: the harness's own folder, on the home, and its
                                executor's, on that executor's machine (`await Where.learn(executor, mine)`): a path
                                the harness gives in its own folder is the same path in the executor's (`there`);
                                learned again where another executor serves the agent now (`again`)
    Moved                       raised by a translation's call of the executor's tools that found another executor
                                serving it: the folder learned again, for the translation to make its call again
    again(ask)                  `await ask()`, asked again while the executor's machine is lost (LOST): for a call
                                safe to ask twice -- a `run` given its `call`, which the executor answers with the
                                command that call started; an `output`

The executor's tools are called by the relay's client of them (model_calls/machines.py's Executor: `await
call(tool, args)` -> its answer), which the translations are given. Standard library only."""

import asyncio
import json
import os
import re
import tempfile
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

#: The folder of the home's run/ the relay reads agents' machines from.
FOLDER = "executors"
#: A run's token in an environment (lighthouse/utils/run_token.py's VAR, the model's RUN_TOKEN_VAR: this module is the
#: standard library's alone), never written to an agent's file (step 32.3b1)
RUN_TOKEN = "LIGHTHOUSE_RUN_TOKEN"
#: An agent's id as the relay's routes take it.
AGENT = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


@dataclass
class Machine:
    """Where a run's machine tools go: the agent (`agent`, its id: the relay's /x/<agent>/), the MCP endpoint its
    executor's tools are called through (`url`, a tool server of its contributions) and their names' prefix there
    (`prefix`), where it works (`cwd`: its commands' first folder) and the folders it may also use (`other_folders`), what
    its commands' environment has of its own over the executor's (`env`: who the agent is, its platform); its
    harness's name and version (`harness`, `version`: whose translation serves it, and as which version's); whether its
    harness's own machine tools are served (`own_tools`: false where the agent reaches its machine through
    lighthouse_exec alone, the settings' `[agents] machine_tools` -- Claude Code given no stand-ins, Codex's commands and
    writes refused: DESIGN.md, "Step 33", 33.5). Refusals point to executor MCP tools (`mcp_tools`) or to the name
    its model calls lighthouse_exec by (`exec_name`)."""
    agent: str
    url: str
    prefix: str
    cwd: str
    harness: str = ""
    other_folders: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    version: str = ""
    own_tools: bool = True
    exec_name: str = "lighthouse_exec"
    mcp_tools: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def of(cls, data: Any) -> Optional["Machine"]:
        if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("agent", "url", "prefix", "cwd")):
            return None
        others = [f for f in data.get("other_folders") or [] if isinstance(f, str)]
        env = {str(k): str(v) for k, v in (data.get("env") or {}).items()} if isinstance(data.get("env"), dict) else {}
        return cls(data["agent"], data["url"], data["prefix"], data["cwd"], str(data.get("harness") or ""), others,
                   env, str(data.get("version") or ""), data.get("own_tools") is not False,
                   str(data.get("exec_name") or "lighthouse_exec"), data.get("mcp_tools") is True)


def _path(home: str, agent: str) -> str:
    if not AGENT.match(agent or ""):
        raise ValueError(f"not an agent's id: {agent!r}")
    return os.path.join(home, "run", FOLDER, f"{agent}.json")


def register(home: str, machine: Machine) -> str:
    """The relay told where `machine.agent`'s machine tools go (module doc): its file written anew, whole (a temporary
    file renamed over it), with no run token (step 32.3b1: its `env`'s RUN_TOKEN left out) -> its path."""
    path = _path(home, machine.agent)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=".machine-", dir=os.path.dirname(path))
    data = machine.as_dict()
    data["env"] = {k: v for k, v in (data.get("env") or {}).items() if k != RUN_TOKEN}
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.remove(temporary)
        except OSError:
            pass
        raise
    return path


def registered(home: str, agent: str) -> Optional[Machine]:
    """Where `agent`'s machine tools go, as its last launch told the relay; None: nowhere (it runs its own)."""
    try:
        with open(_path(home, agent), encoding="utf-8") as fh:
            return Machine.of(json.load(fh))
    except (OSError, ValueError):
        return None


def stored(home: str) -> List[str]:
    """The agents whose registration still holds a run token (written before step 32.3b1: module doc), sorted."""
    folder = os.path.join(home, "run", FOLDER)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    out = []
    for name in names:
        agent = name[:-len(".json")] if name.endswith(".json") else ""
        if not AGENT.match(agent):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                env = json.load(fh).get("env")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(env, dict) and env.get(RUN_TOKEN):
            out.append(agent)
    return sorted(out)


def unstore(home: str, agent: str) -> bool:
    """`agent`'s registration written again without its run token (step 32.3c0: its run is no longer live, or is
    started again) -> whether it held one."""
    machine = registered(home, agent)
    if machine is None or not machine.env.get(RUN_TOKEN):
        return False
    register(home, machine)                         # (written without it)
    return True


def forget(home: str, agent: str) -> None:
    """`agent` launched with its own machine tools: the relay's word of an executor for it taken back."""
    try:
        os.remove(_path(home, agent))
    except (OSError, ValueError):
        pass


def route(relay: str, agent: str, kind: str) -> str:
    """The relay's (`relay`, http://127.0.0.1:<port>) address of `agent`'s translation of kind `kind` ("mcp", "exec")."""
    base = f"{relay.rstrip('/')}/x/{agent}/{kind}"
    return "ws" + base[len("http"):] if kind == "exec" and base.startswith("http") else base


#: An executor call cut off by its machine's link going (the platform's words: the backend's stream there ended), or
#: refused while that machine is unreachable: what `again` asks again.
LOST = re.compile(r"the other side ended|is unreachable since")
#: How long `again` goes on asking (s), and its first pause between two asks (each doubled, to LOST_PAUSE_MOST).
LOST_WAIT, LOST_PAUSE, LOST_PAUSE_MOST = 120.0, 1.0, 8.0


async def again(ask: Any, wait: Optional[float] = None) -> Any:
    """`await ask()`; asked again while its executor's machine is lost (LOST) -- a dropped link is back in seconds,
    and a command there runs on meanwhile -- with growing pauses, for up to `wait` seconds (LOST_WAIT). Only for a call
    safe to ask twice: a `run` given its `call` (the executor answers the command that call started, and starts no
    other), an `output`. Past that, or for any other refusal, its error raised."""
    deadline = time.monotonic() + (LOST_WAIT if wait is None else wait)
    pause = LOST_PAUSE
    while True:
        try:
            return await ask()
        except ExecutorError as exc:
            if not LOST.search(str(exc)) or time.monotonic() + pause > deadline:
                raise
        await asyncio.sleep(pause)
        pause = min(pause * 2, LOST_PAUSE_MOST)


class ExecutorError(Exception):
    """The executor's refusal of a call (its result an error: a path outside its folders, a file changed since it was
    read, no such command), or no answer from it: in its words."""


def result_of(result: Any) -> Any:
    """An MCP tool result ({content, isError}) as the executor's answer: its text, JSON read. ExecutorError for an
    error result, its text its words."""
    if not isinstance(result, dict):
        raise ExecutorError(f"the executor answered no tool result: {str(result)[:200]}")
    text = "\n".join(c.get("text") or "" for c in result.get("content") or []
                     if isinstance(c, dict) and c.get("type") == "text")
    if result.get("isError"):
        raise ExecutorError(text or "the executor refused it")
    try:
        return json.loads(text)
    except ValueError:
        return text


class Moved(Exception):
    """Another executor serves the agent now than the one its translation learned its folder of -- its task sent to
    another machine, or to another folder (the platform routes each call to the task's executor as it is then): where
    its machine tools act now (`where`, learned again: Where's `again`). Not an ExecutorError: the translation makes
    its whole call again, its paths made anew, rather than say it refused."""

    def __init__(self, where: "Where"):
        super().__init__(f"its executor's folder is {where.folder} now")
        self.where = where


#: The executor's words refusing a call made for the executor at another folder (its `at`), and a path outside its
#: folders (apps/executor's places.py); the arguments of its tools that are paths.
ELSEWHERE = "made for the executor at"
OUTSIDE = "outside the folders this executor may use"
PATH_ARGS = ("path", "cwd", "to")


def _inside(path: str, folder: str) -> bool:
    return bool(folder) and (path == folder or path.startswith(folder.rstrip(os.sep) + os.sep))


class Where:
    """Where an agent's machine tools act: the folder its harness was started in, on the home (`mine`: the paths its
    model is told of and gives), and its executor's folder on the executor's machine (`folder`, as the executor says it:
    `learn`) -- not the same folder where the executor is another machine's, or a window opened at another folder. A
    path the harness gives in its own folder is the same path in the executor's (`there`); so is one in a folder an
    executor that served it before had (`former`: what its commands printed there, the model may give back); any other
    is as it is. Its commands start in the executor's folder.

    The executor serving an agent is its task's as it is at each call, so it may be another than the one learned of
    (the task sent to another machine): each call says the folder learned (`at`: the executor refuses a call made for
    another folder than its own, ELSEWHERE), and an older executor refuses a path in the folder learned as outside its
    folders (OUTSIDE) -- which that executor never does; either way its folder is learned again (`again`) and the
    call made again."""

    def __init__(self, mine: str, folder: Optional[str], former: Iterable[str] = ()):
        self.mine = os.path.normpath(mine) if mine else ""
        self.said = bool(folder)                        # (the executor said it: its calls say it, `at`)
        self.folder = os.path.normpath(folder) if folder else self.mine
        self.former = [os.path.normpath(f) for f in former if f and os.path.normpath(f) != self.folder]

    @property
    def at(self) -> Optional[str]:
        """What each call says of where it is meant to act (the executor's `at`): the folder learned, if the executor
        said one."""
        return self.folder if self.said else None

    @property
    def moved(self) -> bool:
        """Whether the executor's folder is another than the harness's own."""
        return bool(self.mine) and self.folder != self.mine

    def holds(self, path: Any) -> bool:
        """Whether `path` (absolute) is in the executor's folder, as learned."""
        return isinstance(path, str) and os.path.isabs(path) and _inside(os.path.normpath(path), self.folder)

    def here(self, path: str) -> Optional[str]:
        """`path` (absolute), the executor's, as the harness's (there's other way): in the executor's folder, the same
        path in the harness's own; another as it is where the two folders are one; None where they are not (no path of
        the harness's names it)."""
        if not isinstance(path, str) or not os.path.isabs(path):
            return None
        path = os.path.normpath(path)
        if not self.moved:
            return path
        if not _inside(path, self.folder):
            return None
        rel = os.path.relpath(path, self.folder)
        return self.mine if rel == "." else os.path.join(self.mine, rel)

    def there(self, path: str) -> str:
        """`path` (absolute) as the executor's: in the harness's own folder, or a former executor's, the same path in
        the executor's."""
        if not os.path.isabs(path):
            return path
        path = os.path.normpath(path)
        if _inside(path, self.folder):
            return path
        for f in (self.mine, *reversed(self.former)):
            if f and f != self.folder and _inside(path, f):
                return self.folder if path == f else os.path.join(self.folder, path[len(f.rstrip(os.sep)) + 1:])
        return path

    async def again(self, executor: Any, refused: ExecutorError, args: Dict[str, Any]) -> Optional["Where"]:
        """After the executor refused a call given `args`: where its machine tools act now, learned again, if the
        refusal says another executor serves them -- the call made for the executor at another folder (its `at`), or a
        path of `args` in the folder learned refused as outside its folders -- and that one's folder is another; else
        None (a refusal of its own)."""
        said = str(refused)
        if ELSEWHERE not in said and (OUTSIDE not in said or not any(self.holds(args.get(k)) for k in PATH_ARGS)):
            return None
        now = await Where.learn(executor, self.mine, [*self.former, self.folder])
        return now if now.folder != self.folder else None

    @classmethod
    async def learn(cls, executor: Any, mine: str, former: Iterable[str] = ()) -> "Where":
        """Its executor's folder, as the executor says it (`stat` of ".": a relative path is from its folder); the
        harness's own where it says none (no folder, or not there). `former`: the folders of the executors that served
        it before."""
        try:
            got = await executor.call("stat", {"path": "."})
        except ExecutorError:
            return cls(mine, None, former)
        path = got.get("path") if isinstance(got, dict) else None
        ok = isinstance(path, str) and os.path.isabs(path) and got.get("exists") is not False
        return cls(mine, path if ok else None, former)
