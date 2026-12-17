"""A part's run: a fresh test home, a platform on it (the harness's Platform, under the home's supervisor, the server
under test the one `platform` names), and the exchanges its scenarios make with it, each said as it was seen --
normalised (normalise.py) -- to be recorded or compared.

    with Session(apps=APPS) as s:
        s.http("GET", "/api/home")                     # a request of the platform's own origin (or `port=`): what came
        s.page("home.read", {})                        # a call on the page's own connection: {"value"} or {"error"}
        s.stream("home.watch", {}, items=1)            # a stream's first items, then cancelled
        s.panel(app, inst) / s.panel_call(p, call, a)  # an app panel's connection, and a call on it
        s.mcp("c1", {...})                             # an agent's MCP endpoint
        s.actor_new("hi", harness="codex")             # an actor made as c1's `lighthouse actors new` makes one
        s.actors("send", actor, "hi")                  # any `lighthouse actors` op, as c1 asks it
        s.shell(["actors", "list"], "c1", "label")     # the `lighthouse` command as c1's shell runs it
        s.launched(actor)                              # what the stub standing in for its harness was started with
        s.saw("label", value)                          # anything else a scenario finds
    run(part, platform) -> {scenario: [[label, value], ...]}

What it saw: an HTTP answer as {status, type, body} -- JSON parsed; a short text whole; a file by its first line --
and its headers named in `keep=`; a call's reply as the protocol carries it, its error's message with its kind.

Each call made as an actor -- its MCP server's, `lighthouse apps`' and its edit guard's requests, `lighthouse actors`'
hello, the `lighthouse` command in its shell -- carries a run token of that actor's (`token`), as its run's do (DESIGN.md,
"Step 32", 32.2b), the session minting it in its home: it is no run's own, the agent service keeping only hashes."""

import contextlib
import http.client
import importlib
import io
import json
import os
import re
import shutil
import tempfile
import traceback
import urllib.parse
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .normalise import Norm

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(TESTS)
#: The apps a part's platform has installed, besides Lighthouse's own: the test apps (tests/apps, tests/platform_apps).
APPS = [os.path.join(TESTS, "apps", "notepad"), os.path.join(TESTS, "apps", "scribe"),
        os.path.join(TESTS, "apps", "shelf"), os.path.join(TESTS, "platform_apps", "beacon")]
#: The servers a run may be asked of: the command the harness starts as the home's web service -- the platform's bundle
#: alone since step 15.12a (the Python server, "python", gone).
from lighthouse.cli.supervised import ts_command  # noqa: E402

PLATFORMS: Dict[str, Optional[List[str]]] = {
    "ts": ts_command(),
}
#: What an answer of the TypeScript platform says of a part not ported yet (its shared/phases.ts's words): an exchange
#: that says it is told apart from a difference (`compare`'s `not_here_yet`).
NOT_HERE_YET = "not here yet"
#: Where the stub standing in for every harness says what it was started with (lighthouse/agents/execution/harnesses/stub/)
STUB_LOG = "LIGHTHOUSE_STUB_LOG"
PARTS = ("front", "gate", "link", "apps", "places", "reader", "home", "agents", "docs", "gateway", "installer")
RECORDED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recorded")


def platform_named(name: str) -> Optional[str]:
    """Why the server `name` cannot be run here (None: it can)."""
    if name not in PLATFORMS:
        return f"no platform {name!r}: one of {', '.join(PLATFORMS)}"
    command = PLATFORMS[name]
    if command and not os.path.exists(command[-1]):
        return f"the {name} platform is not built: {command[-1]} (step 15.2 builds it)"
    return None


#: the harnesses whose commands a Session puts on the PATH (stand-ins that never run): what the recordings' machine had
HARNESSES_ON_PATH = ("claude", "codex")


class Session:
    """One part's platform and what its scenarios saw (module doc). `live_updates`: its streams woken by each change
    (the home's patches, apps' events), as a platform of anyone's; `index`: Lighthouse's index of apps it reads (its
    text, "{tmp}" the run's folder; none: the harness's, none at all) -- a part's module's INDEX."""

    def __init__(self, platform: str = "ts", apps: Iterable[str] = APPS, live_updates: bool = True,
                 index: Optional[str] = None):
        self.platform = platform
        self.tmp = tempfile.mkdtemp(prefix="gx-conf-")                      # (short: sockets in the home)
        self.home = os.path.join(self.tmp, "home")
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        self._env = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", "LIGHTHOUSE_TEST_SERVER", "LIGHTHOUSE_AGENT",
                                                     "LIGHTHOUSE_PLATFORM", "LIGHTHOUSE_APPS_INDEX", "LIGHTHOUSE_CLIENTS",
                                                     STUB_LOG, "PATH")}
        # (the clients' folder a folder of its own, as the suite's guard gives every test one: what `lighthouse update
        # --plan` (the page's update.plan) reads -- never the user's ~/.lighthouse-clients, refused under tests)
        os.environ["LIGHTHOUSE_CLIENTS"] = os.path.join(self.tmp, "clients")
        bin_ = os.path.join(self.tmp, "bin")                                # Claude Code and codex on the PATH, as
        os.makedirs(bin_)                                                   # the recordings' machine had them: the
        for name in HARNESSES_ON_PATH:                                      # harnesses a session can run on are those
            with open(os.path.join(bin_, name), "w") as fh:                 # whose command is (sessions.py's
                fh.write("#!/bin/sh\nexit 0\n")                            # `available`); the stub stands in for
            os.chmod(os.path.join(bin_, name), 0o755)                       # each at launch, so these never run
        os.environ["PATH"] = os.pathsep.join([bin_, os.environ.get("PATH", "")])
        self.stub_log = os.path.join(self.tmp, "stub.log")                 # each harness's stand-in says here what
        os.environ[STUB_LOG] = self.stub_log                                # it was started with (`launched`)
        if index is not None:                                               # Lighthouse's index of apps: the part's
            self.index = os.path.join(self.tmp, "index.toml")              # (its text's {tmp} this run's folder)
            with open(self.index, "w", encoding="utf-8") as fh:
                fh.write(index.replace("{tmp}", self.tmp))
            os.environ["LIGHTHOUSE_APPS_INDEX"] = self.index
        os.environ["LIGHTHOUSE_HOME"] = self.home
        for k in ("LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM"):
            os.environ.pop(k, None)
        command = PLATFORMS[platform]
        if command:
            import shlex
            os.environ["LIGHTHOUSE_TEST_SERVER"] = shlex.join(command)
        else:
            os.environ.pop("LIGHTHOUSE_TEST_SERVER", None)
        from lighthouse.testing import home as homes
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        self._paths = paths.TRACE_DIR, paths.HOME, where.home()      # put back as it closes, as HomeBase does
        with contextlib.redirect_stderr(io.StringIO()):
            homes.build(self.home, "g", homes.TEST_ACTORS, cwd=self.work, with_harnesses=False)
        # The catalog checks this directory while first-party panel startup can also create it.
        os.makedirs(os.path.join(self.home, "apps", "chat", "data"), exist_ok=True)
        from lighthouse.testing import Platform
        self.d = Platform(apps=list(apps), live_updates=live_updates, home=self.home)
        self.norm = Norm({self.home: "<home>", self.work: "<work>", self.tmp: "<tmp>", ROOT: "<repo>",
                          os.path.realpath(self.tmp): "<tmp>", os.path.realpath(ROOT): "<repo>",
                          os.path.realpath(self.home): "<home>", os.path.realpath(self.work): "<work>",
                          os.path.expanduser("~"): "<user's home>"})     # (the machine's: a listing names it)
        self.seen: List[List[Any]] = []
        self._closers: List[Callable[[], None]] = []

    # -- what it saw

    def saw(self, label: str, value: Any) -> Any:
        self.seen.append([label, self.norm.value(value)])
        return value

    def list_op(self, actor: Any, op: str, args: Optional[dict] = None, label: Optional[str] = None) -> Any:
        """`lighthouse actors <op>` of the list's folders as the command asks it since step 37.2 -- the lighthouse app's
        tool actors_<op>, called as `actor` through the platform (/api/apps/agent/call) -- said as {status, answer,
        isError}: its answer's JSON read (its times and ids made plain as any body's are), else its words."""
        path, body = "/api/apps/agent/call", {"actor": actor, "tool": f"actors_{op}", "args": args or {}}
        status, got, _ = self.d.ask("POST", path, body, headers=self.carried(path, body))
        return self.saw(label or f"lighthouse actors {op}", {"status": status, **answered(got)})

    # -- the platform's own origin, and an app's

    def http(self, method: str, path: str, body: Any = None, headers: Optional[dict] = None,
             port: Optional[int] = None, label: Optional[str] = None, keep: Iterable[str] = ()) -> Tuple[int, Any]:
        """A request -> (status, its body: JSON parsed, else bytes); said as {status, type, body, headers: `keep`}."""
        port = port or self.d.port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        raw = body if isinstance(body, (bytes, bytearray)) else (json.dumps(body).encode() if body is not None else None)
        sent = {"Host": f"127.0.0.1:{port}", **({"Content-Type": "application/json"} if raw is not None else {}),
                **(self.carried(path, body) if port == self.d.port else {}), **(headers or {})}
        conn.request(method, path, raw, sent)
        r = conn.getresponse()
        data = r.read()
        got = {k.lower(): v for k, v in r.getheaders()}
        conn.close()
        kind = got.get("content-type", "").split(";")[0].strip()
        value: Any = data
        if kind == "application/json":
            try:
                value = json.loads(data or b"null")
            except ValueError:
                pass
        shown = value if not isinstance(value, bytes) else _bytes(value)
        self.saw(label or f"{method} {path}", {"status": r.status, "type": kind, "body": shown,
                                               **({"headers": {k: got.get(k) for k in keep}} if keep else {})})
        return r.status, value

    # -- the sockets

    def system(self, origin: Optional[str] = None):
        from lighthouse.testing.system import System
        page = System(self.d.port, origin or self.d.url, timeout=30)
        self._closers.append(page.close)
        return page

    def page(self, call: str, args: Optional[dict] = None, label: Optional[str] = None) -> dict:
        """A call on a page's own connection, opened for it: its reply ({"value"}, {"stream"} or {"error",
        "message"})."""
        with self._page() as page:
            got = page.call(call, args or {})
        self.saw(label or call, got)
        return got

    @contextlib.contextmanager
    def _page(self):
        from lighthouse.testing.system import System
        page = System(self.d.port, self.d.url, timeout=30)
        try:
            yield page
        finally:
            page.close()

    def stream(self, call: str, args: Optional[dict] = None, items: int = 1, label: Optional[str] = None,
               on: Any = None) -> List[Any]:
        """A stream's first `items` items, on a page's own connection (or the panel `on`), then cancelled."""
        own = on is None
        conn = self.system().panel if own else on
        got = conn.call(call, args or {})
        if "stream" not in got:
            self.saw(label or call, got)
            return []
        out = [conn.item(got["stream"]) for _ in range(items)]
        conn.say({"cancel": got["stream"]})
        self.saw(label or call, {"items": out})
        return out

    def panel(self, app: str, inst: Any, origin: Optional[str] = None):
        from lighthouse.testing import Panel
        p = Panel(self.d, app, inst, origin=origin, timeout=30)
        self._closers.append(p.close)
        return p

    def panel_call(self, p: Any, call: str, args: Optional[dict] = None, label: Optional[str] = None) -> dict:
        got = p.call(call, args or {})
        self.saw(label or f"panel {call}", got)
        return got

    # -- agents' endpoints

    def token(self, actor: str) -> str:
        """A run token of `actor`'s, as its run's environment has one (DESIGN.md, "Step 32", 32.2b): minted anew in the
        session's home for each call made as it -- the agent service keeps only a token's hash, so the session makes
        the one it presents; the stub that stands in for the actor's harness calls nothing."""
        from lighthouse.agents.execution.runtime import run_tokens
        return run_tokens.mint(actor, home=self.home)

    def carried(self, path: str, body: Any) -> Dict[str, str]:
        """The headers a request to an agent's route carries, as its run sends them: a bearer header with a token of
        the actor it is made as (its MCP server's path, `lighthouse apps`' body, its edit guard's query); none for any
        other request."""
        actor: Any = None
        if path.startswith("/mcp/"):
            actor = path[len("/mcp/"):].split("?", 1)[0].split("/", 1)[0]
        elif path in ("/api/apps/agent", "/api/apps/agent/call") and isinstance(body, dict):
            actor = body.get("actor")
        elif path.startswith("/api/apps/guard?"):
            actor = dict(urllib.parse.parse_qsl(path.split("?", 1)[1])).get("channel")
        return {"Authorization": f"Bearer {self.token(actor)}"} if isinstance(actor, str) and actor else {}

    def mcp(self, actor: str, message: dict, headers: Optional[dict] = None, label: Optional[str] = None,
            query: str = "?tool_names=lighthouse") -> Any:
        """A message to the actor's MCP server, as a run launched now reaches it (`query`: the agent layer's launch.py
        NAMES_QUERY; "" as one launched before "Agent, not actor")."""
        return self.http("POST", f"/mcp/{actor}{query}", message, {"Accept": "application/json, text/event-stream",
                                                            **(headers or {})}, label=label or f"mcp {message.get('method')}")[1]

    # -- the agent layer, as an actor asks it

    def actors(self, op: str, *args: Any, asker: str = "c1", **opts: Any) -> dict:
        """The agent service's actors_<op> made as the agent `asker` -> its answer: as the lighthouse app makes an agent's
        call (coordinate's actors.call_as; 37.3c: AgentAPI 11.0 answers the platform alone), the platform its caller,
        naming the agent (`actor`) -- the asker an actor of the agent layer's, a session of the platform's or not."""
        from lighthouse.agents.protocols import agent_api
        from lighthouse.core import home as homes
        from lighthouse.utils import rpc
        link = rpc.Client(homes.agents_socket(self.home), interface=agent_api.INTERFACE, version=agent_api.VERSION,
                          caller="platform", timeout=60, connect_wait=10, reconnect=False, name="conformance")
        try:
            return dict(getattr(agent_api.Client(link), f"actors_{op}")(*args, actor=asker, **opts))
        finally:
            link.close()

    def actor_new(self, text: str = "hello", asker: str = "c1", **opts: Any) -> dict:
        """A new actor, as `asker`'s `lighthouse actors new` makes one -- the platform asked back where it goes (places/')
        and what its agent is given at launch (gateway/'s `contributions`) -> its answer ({started, actor: {id,
        ...}})."""
        return self.actors("new", text, asker=asker, **opts)

    def shell(self, argv: Any, actor: str, label: str, script: bool = False, args: Iterable[str] = (),
              *, json_output: bool = False) -> dict:
        """The `lighthouse` command (`argv`, its arguments) -- or, `script`, a Python script (`argv`, its text; `args`,
        its arguments) -- run as the actor's shell runs it: said and returned as {status, out, err: its last line},
        each actor's status in a listing a placeholder (`listed`). A successful command with `json_output` compares
        the parsed JSON rather than its indentation or key order."""
        import subprocess
        import sys
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")}
        env.update({"LIGHTHOUSE_HOME": self.home, "LIGHTHOUSE_PLATFORM": self.d.url, "LIGHTHOUSE_AGENT": actor,
                    "LIGHTHOUSE_RUN_TOKEN": self.token(actor),
                    "PYTHONPATH": os.pathsep.join([os.path.join(ROOT, "lighthouse", "cli", "pylib"), ROOT])})
        cmd = [sys.executable, "-c", argv, *args] if script else [sys.executable, "-m", "lighthouse.cli", *argv]
        done = subprocess.run(cmd, env=env, cwd=self.work, capture_output=True, text=True, timeout=120)
        out = json.loads(done.stdout) if json_output and done.returncode == 0 else listed(done.stdout)
        return self.saw(label, {"status": done.returncode, "out": out,
                                "err": done.stderr.strip().splitlines()[-1:]})

    def launched(self, actor: str, wait: float = 20.0) -> Optional[dict]:
        """What the stub standing in for `actor`'s harness was started with -- its log's line naming the actor
        ({argv, harness, group, channel, cwd, at}) -- waited for; None: not started in `wait` seconds."""
        import time
        end = time.time() + wait
        while True:
            try:
                with open(self.stub_log, encoding="utf-8") as fh:
                    lines = [json.loads(line) for line in fh if line.strip()]
            except (OSError, ValueError):
                lines = []
            found = next((x for x in lines if "argv" in x and actor in json.dumps(x["argv"])), None)
            if found is not None or time.time() >= end:
                return found
            time.sleep(0.1)

    # -- the end

    def close(self) -> None:
        for close in reversed(self._closers):
            try:
                close()
            except Exception:  # noqa: BLE001 - closing what is gone already
                pass
        self.d.close()
        from lighthouse.agents.context.store import paths
        from lighthouse.agents.service import where
        paths.TRACE_DIR, paths.HOME, home = self._paths
        where.point_at(home)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


_STATUS = re.compile(r"^(\s*(?:agent|actor) [^\n]*? -- )[a-z_]+( · )", re.M)


def listed(text: str) -> str:
    """A place of the list as an agent reads it, each actor's status a placeholder: a stub's turns run on its own
    clock (its first message typed once its tools are listed, or after TOOLS_WAIT), not the platform's."""
    return _STATUS.sub(r"\1<status>\2", text)


def answered(got: Any) -> dict:
    """A tool's result ({content, isError}) as {answer, isError}: its text's JSON where it is JSON, else the text."""
    if not isinstance(got, dict):
        return {"answer": got, "isError": None}
    texts = [str(c.get("text") or "") for c in got.get("content") or [] if isinstance(c, dict)]
    said: Any = "".join(texts)
    try:
        said = json.loads(said)
    except ValueError:
        pass
    return {"answer": said, "isError": bool(got.get("isError"))}


def _bytes(body: bytes) -> Any:
    """A body not JSON, as compared: short text whole; else that it is there, and its first line (a file the build
    makes is any length)."""
    if len(body) <= 200:
        return {"text": body.decode("utf-8", "replace")}
    return {"bytes": "<many>", "first": body[:60].decode("utf-8", "replace").split("\n")[0]}


def scenarios(part: str) -> List[Tuple[str, Callable[[Session], None]]]:
    """The part's scenarios, in their module's order: its functions named scenario_*."""
    module = importlib.import_module(f"{__package__}.parts.{part}")
    fns = [(n[len("scenario_"):], f) for n, f in vars(module).items() if n.startswith("scenario_") and callable(f)]
    return sorted(fns, key=lambda nf: nf[1].__code__.co_firstlineno)


def run(part: str, platform: str = "ts", only: Optional[List[str]] = None) -> Dict[str, Any]:
    """The part's scenarios run on a platform of their own -> {scenario: what it saw}; a scenario that raised says so
    ({"raised": its last line}) and the next goes on."""
    module = importlib.import_module(f"{__package__}.parts.{part}")
    out: Dict[str, Any] = {}
    with Session(platform, getattr(module, "APPS", APPS), getattr(module, "LIVE_UPDATES", True),
                 getattr(module, "INDEX", None)) as s:
        for name, fn in scenarios(part):
            if only and name not in only:
                continue
            s.seen = []
            try:
                fn(s)
            except Exception as exc:  # noqa: BLE001 - said, and compared as anything else seen
                s.seen.append(["raised", f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ''}"])
                if os.environ.get("CONFORMANCE_TRACE"):
                    traceback.print_exc()
            out[name] = s.seen
    return out


def recorded(part: str) -> Dict[str, Any]:
    path = os.path.join(RECORDED, f"{part}.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _seen_difference(expected: Any, actual: Any) -> Optional[str]:
    """Some observations have complete expected values for each supported machine setup."""
    from .normalise import same
    if isinstance(expected, dict) and set(expected) == {"$alternatives"}:
        differences = [same(option, actual) for option in expected["$alternatives"]]
        if None in differences:
            return None
        return "no recorded alternative matches: " + "; ".join(differences)
    return same(expected, actual)


def record(part: str, got: Dict[str, Any]) -> str:
    os.makedirs(RECORDED, exist_ok=True)
    path = os.path.join(RECORDED, f"{part}.json")
    previous = recorded(part)
    # Recording on one machine keeps the already-checked alternatives from other machines.
    for scenario, observations in got.items():
        for index, (label, value) in enumerate(previous.get(scenario, [])):
            if (isinstance(value, dict) and set(value) == {"$alternatives"}
                    and index < len(observations) and observations[index][0] == label
                    and _seen_difference(value, observations[index][1]) is None):
                observations[index] = [label, value]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(got, fh, indent=1, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    return path


def says_not_here_yet(value: Any) -> bool:
    """Whether what was seen holds the TypeScript platform's word for a part not ported yet."""
    return NOT_HERE_YET in json.dumps(value, ensure_ascii=False)


def compare(part: str, got: Dict[str, Any], was: Optional[Dict[str, Any]] = None,
            not_here_yet: Optional[List[str]] = None) -> List[str]:
    """Each difference between what the part's scenarios saw now and what was recorded. `not_here_yet`, a list: an
    exchange whose answer says its part is not here yet (the TypeScript platform's, built part by part) is put there,
    not among the differences -- and so is the rest of its scenario once one has raised so, and any difference after
    one in its scenario (what came after saw a platform that could not do what it asked), each said with the first
    words of why; a map of answers, call by call, apart."""
    from .normalise import same
    was = recorded(part) if was is None else was
    out = []
    for name in sorted(set(was) | set(got)):
        if name not in was:
            out.append(f"{part}/{name}: not recorded (--record, on the Python server)")
            continue
        if name not in got:
            out.append(f"{part}/{name}: not run")
            continue
        a, b = was[name], got[name]
        found: List[str] = []                                   # (this scenario's differences)
        since, before = None, 0                                 # the first "not here yet" of the scenario's, and
                                                                # how many differences came before it
        for i in range(max(len(a), len(b))):
            if since is None and not_here_yet is not None and i < len(b) and says_not_here_yet(b[i][1]) and not (
                    i < len(a) and _per_call(a[i][1], b[i][1])):
                since, before = b[i][0], len(found)
            if not_here_yet is not None and i < len(b) and says_not_here_yet(b[i][1]) and not (
                    i < len(a) and a[i][0] == b[i][0] and _per_call(a[i][1], b[i][1])):
                why = b[i][1] if isinstance(b[i][1], str) else json.dumps(b[i][1], ensure_ascii=False)
                if b[i][0] == "raised":
                    not_here_yet.append(f"{part}/{name}: the rest, from {a[i][0] if i < len(a) else 'its end'!r}: "
                                        f"{_why(why)}")
                    break
                not_here_yet.append(f"{part}/{name}: {b[i][0]}: {_why(why)}")
                continue
            if i >= len(a):
                found.append(f"{part}/{name}: more seen than recorded: {b[i][0]}")
                break
            if i >= len(b):
                found.append(f"{part}/{name}: {a[i][0]}: recorded, not seen")
                break
            if a[i][0] != b[i][0]:
                found.append(f"{part}/{name}: seen {b[i][0]!r} where {a[i][0]!r} was recorded")
                break
            if not_here_yet is not None and _per_call(a[i][1], b[i][1]) and says_not_here_yet(b[i][1]):
                for key in a[i][1]:                       # a map of answers (every call's): each apart
                    if says_not_here_yet(b[i][1][key]):
                        not_here_yet.append(f"{part}/{name}: {a[i][0]}: {key}: {_why(json.dumps(b[i][1][key]))}")
                        continue
                    diff = same(a[i][1][key], b[i][1][key])
                    if diff:
                        found.append(f"{part}/{name}: {a[i][0]}: {key}: {diff}")
                continue
            diff = _seen_difference(a[i][1], b[i][1])
            if diff:
                found.append(f"{part}/{name}: {a[i][0]}: {diff}")
        out.extend(found[:before] if since is not None else found)
        if since is not None and not_here_yet is not None:     # what differs after a part not here yet: its doing
            not_here_yet.extend(f"{d} (after {since!r}, not here yet)" for d in found[before:])
    return out


def _per_call(a: Any, b: Any) -> bool:
    """Whether what was seen is a map of answers, call by call (gate's every call made with no arguments: each
    "answers", "streams" or its [kind, message]) -- the same calls both sides: compared call by call."""
    return isinstance(a, dict) and isinstance(b, dict) and bool(a) and set(a) == set(b) \
        and all(isinstance(v, (str, list)) for v in a.values())


def _why(text: str) -> str:
    """A "not here yet" answer's own words: what it names, to the part and phase that bring it."""
    import re
    m = re.search(r"[^\"{}\[\]]*not here yet[^\"]*?\)", text)
    return (m.group(0) if m else text[:200]).strip()


__all__ = ["Session", "STUB_LOG", "PARTS", "PLATFORMS", "APPS", "run", "record", "recorded", "compare", "scenarios",
           "platform_named", "NOT_HERE_YET", "says_not_here_yet", "listed"]
