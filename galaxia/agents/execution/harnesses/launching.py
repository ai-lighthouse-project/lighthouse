"""How a harness is started with the context manager set up in it: the ONE launch path, for an agent the runtime starts
(galaxia/agents/execution/runtime/launch.py) and for `ag <harness>` in a terminal (galaxia/cli/main.py) alike.

    launch(name, run, home)       the harness `name`'s class (the registry's `instance`: a built-in one by its name, a
                                  harness of the user's own by its `class`; the stub's launcher in its place where
                                  GALAXIA_STUB_HARNESS is set), its settings ([harnesses.<name>] over the class's defaults: `settings`),
                                  what the group's policy takes checked against what its adaptor and the group's
                                  pollers send it (`contract_problems`), then the class's own launch -- its hook server
                                  started if none is listening, the command and environment for the run -- and the
                                  session it opens claimed for the run's process (`claim`) -> a `Launch`
    Run                           what one start is given: the harness's arguments, the environment, the group, the
                                  directory, the channel, and the process it will run as (`pid`: the run's id in its
                                  hook's URL, /r/<pid>/)
    Launch                        what it comes to: the command, its environment, notes, the session it opens

The class does what is its harness's own (a probe of its limit, its provider, its plugin, its hook server: its
folder's launcher.py); this does what every harness's start does, and names none of them. A launch changes nothing the harness reads on disk: what it adds (a flag, a variable, a hook server) is
for the run alone.

The process the harness runs as is there before its launch, so that the launch knows its id: `ag <harness>` is that
process itself, which execs the harness once launched; the runtime starts a process that waits for its launch and
then execs it (galaxia/agents/execution/runtime/drivers/later.py), so that what a launch takes (a probe, a hook server's start)
is not waited for before the agent's terminal is there.
"""

import json
import os
import sqlite3
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from galaxia.utils import imports

import galaxia.agents.settings as home_settings
from galaxia.agents.settings import agents as agent_settings
from galaxia.agents.model.settings import OWN_CLASS, HarnessSection

from .base import Harness
from .executor import Machine, forget, register

HERE = os.path.dirname(os.path.abspath(__file__))
#: The folder that holds galaxia/ and ag/ (the checkout, or site-packages): what a launch's own processes need on
#: their PYTHONPATH, and what a TypeScript adaptor's path and an old class path are relative to.
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
#: The modules an agent's own Python imports (galaxia/cli/pylib: agapps, the apps from a script), on PYTHONPATH in every
#: session started -- after what PYTHONPATH already holds, so nothing of the agent's project is shadowed.
PYLIB = os.path.join(REPO, "galaxia", "cli", "pylib")
#: Keys of a harness's section no longer read: a built-in harness's launcher and adaptor come from its class, by its
#: name (before step 17 config.toml named their modules).
GONE = ("launcher", "adaptor")
#: What stood a stand-in in every harness's place before step 17 (a dry run's, on a copied home): no longer read. Where
#: it is set and the stub is not on, nothing is launched -- not the real harness the stand-in was there to keep out.
STAND_IN_BEFORE = "GALAXIA_COMMAND"


class LaunchError(Exception):
    pass


@dataclass
class Run:
    args: List[str]                 # the harness's arguments
    command: List[str]              # the harness's command (its settings', expanded): `launch` sets it
    env: Dict[str, str]             # the environment it runs in (with GALAXIA_HOME)
    group: Optional[str]         # the group it files into, if one is named: each harness passes it its own way
    cwd: str
    dry_run: bool = False           # nothing may be started
    adaptor: str = ""               # its adaptor, as its class names it (a TypeScript path made absolute)
    channel: Optional[str] = None   # the channel its own session is kept in, as its starter chose it (`--channel`): a
                                    # harness that picks its session's id at its first call names it in the hook's URL
                                    # (/a/<channel>/); None: the session's own id
    pid: Optional[int] = None       # the process it runs as once exec'd: the run's id in its hook's URL (/r/<pid>/),
                                    # and what its session is claimed for; None in a dry run
    machine: Optional[Machine] = None   # where its machine tools go (executor.py's): an executor app's, its harness's
                                        # machine part pointing it at the relay's translation; None: its own


@dataclass
class Launch:
    argv: List[str]
    env: Dict[str, str]
    notes: List[str] = field(default_factory=list)
    session: Optional[str] = None   # the harness's session the run opens, when it is known: claimed for the run's
                                    # process, so no other runs it at once (a harness that cannot tell: None)
    warnings: List[str] = field(default_factory=list)   # no problem, but to be said even where its notes are not


# ---------------------------------------------------------------- which class, with which settings


def config_path(home: str) -> str:
    return home_settings.config_file(home)


def entries(home: str) -> Optional[Dict[str, Dict[str, Any]]]:
    """[harnesses] of the home's config.toml, {name: its section}, as the settings read it (agents.py's
    `harness_sections`); None where it has no [cli] yet (none written: every built-in harness with its defaults).
    LaunchError for a file that cannot be read as TOML."""
    try:
        found = agent_settings.harness_sections(home)
    except home_settings.ConfigError as exc:
        raise LaunchError(str(exc)) from exc
    return None if found is None else {name: section.as_dict() for name, section in found.items()}


def _named_file(value: str) -> str:
    """The file a launcher's or adaptor's old class path names: a module's ("pkg.mod:Class" -> <REPO>/pkg/mod.py), or
    a TypeScript path's ("path.ts:Export", relative to REPO)."""
    spec = imports.split(str(value), last=True)[0] or str(value)
    if spec.endswith((".ts", ".js", ".mjs", ".py")):
        return os.path.normpath(os.path.join(REPO, os.path.expanduser(spec)))
    return os.path.join(REPO, *spec.split(".")) + ".py"


def check_entry(name: str, entry: Dict[str, Any], path: str = home_settings.CONFIG) -> None:
    """LaunchError for a section that names a launcher or an adaptor (GONE): before step 17 config.toml named a
    harness's classes by their modules; a built-in harness's are its class's now, found by its name, and the modules
    those keys named are gone -- the error names the key and the file it names."""
    for key in GONE:
        if key not in entry:
            continue
        named = _named_file(str(entry[key]))
        there = os.path.exists(named) or os.path.exists(os.path.join(named[:-3], "__init__.py"))
        raise LaunchError(f"{path}: [harnesses.{name}] {key} = {entry[key]!r} names {named}, "
                          f"{'which is not read' if there else 'which does not exist'}: a harness's launcher and "
                          f"adaptor are its class's (galaxia/agents/execution/harnesses/<harness>/), found by its name; take the "
                          f"key out (a harness of your own is named by `class = \"file.py:Class\"`)")


def config_problems(home: str) -> List[str]:
    """What of the home's config.toml no harness can be started with, a line each: each section's key no longer read
    (`check_entry`), or a file that cannot be read -- said as a process that starts harnesses starts (the agent
    layer's daemon), as well as at each launch."""
    try:
        found = entries(home) or {}
    except LaunchError as exc:
        return [str(exc)]
    problems = []
    for name, entry in found.items():
        try:
            check_entry(name, entry, config_path(home))
        except LaunchError as exc:
            problems.append(str(exc))
    return problems


#: The keys of a harness's section that name a class of the user's own (DESIGN.md, "Step 20c"): `class =
#: "module:Class"` or "file.py:Class" (relative to the home), or `file = "file.py"` with `class = "Class"` (the model's
#: settings.py: OWN_CLASS).


def class_spec(entry: Dict[str, Any]) -> str:
    """What a section's OWN_CLASS keys name, as "module:Class" or "file.py:Class"; "" for none."""
    named = str(entry.get("class") or "")
    if named and entry.get("file"):
        return f"{entry['file']}:{named}"
    return named


def _load_class(spec: str, home: str):
    """The class `spec` names: "path.py:Class" (relative to the home, ~ expanded) or "module:Class" (galaxia/utils/
    imports.py's)."""
    target, attr = imports.split(spec, last=True)
    if not target or not attr:
        raise LaunchError(f"class {spec!r} is not \"file.py:Class\" or \"module:Class\"")
    try:
        if target.endswith(".py") and not os.path.isfile(path := imports.file_path(target, home)):
            raise LaunchError(f"class {spec!r}: no file {path}")
        return getattr(imports.module(target, home, f"galaxia_harness_{attr}"), attr)
    except LaunchError:
        raise
    except Exception as exc:  # noqa: BLE001 - the user's own code: what it raised, said
        raise LaunchError(f"class {spec!r} cannot be loaded: {exc}") from exc


def settings(h: Harness, entry: Optional[Dict[str, Any]], name: str = "",
             path: str = home_settings.CONFIG) -> Dict[str, Any]:
    """A harness's settings: its section of config.toml over its class's defaults, without what names its class
    (`class`, `file`: OWN_CLASS; LaunchError for a key no longer read: `check_entry`)."""
    entry = dict(entry or {})
    check_entry(name or h.name, entry, path)
    out = HarnessSection(name or h.name, entry).over(h.defaults)
    if "env" in out and not isinstance(out["env"], dict):
        raise LaunchError(f"{path}: [harnesses.{name or h.name}] env is not a table")
    return out


def extra_env(section: Dict[str, Any]) -> Dict[str, str]:
    """The environment a harness's settings set for it alone (`env`), ~ expanded."""
    return {str(k): os.path.expanduser(str(v)) for k, v in (section.get("env") or {}).items()}


def with_pylib(pythonpath: Optional[str]) -> str:
    """`pythonpath` with PYLIB at its end, once."""
    held = [p for p in (pythonpath or "").split(os.pathsep) if p]
    return os.pathsep.join(held if PYLIB in held else [*held, PYLIB])


# ---------------------------------------------------------------- what the policy takes


def is_typescript(spec: str) -> bool:
    return imports.split(spec, last=True)[0].endswith((".ts", ".js", ".mjs"))


def resolve_adaptor(spec: str) -> str:
    """`spec`, a TypeScript adaptor's path made absolute (relative to REPO)."""
    if not is_typescript(spec):
        return spec
    path, export = imports.split(spec, last=True)
    return f"{os.path.join(REPO, os.path.expanduser(path))}:{export}"


_DECLARED: Dict[Tuple[str, float], Dict[str, Any]] = {}     # a TypeScript adaptor's declarations, by (spec, mtime)


def adaptor_declarations(spec: str) -> Dict[str, Any]:
    """{"name", "outputs", "accepts", "properties"} of the adaptor class `spec` names: imported, if Python
    ("module:Class"); read by node, if TypeScript ("path.ts:Export") -- once for each version of its file."""
    if not is_typescript(spec):
        try:
            cls = imports.load(spec)
        except (ImportError, AttributeError) as exc:
            raise LaunchError(f"adaptor {spec!r} cannot be imported: {exc}") from exc
        if not all(hasattr(cls, a) for a in ("outputs", "accepts")):
            raise LaunchError(f"adaptor {spec!r} is not an Adaptor (outputs, accepts)")
        return {"name": getattr(cls, "name", "") or spec, "outputs": list(cls.outputs), "accepts": list(cls.accepts),
                "properties": list(getattr(cls, "properties", ()))}
    path, export = imports.split(resolve_adaptor(spec), last=True)
    try:
        key = (resolve_adaptor(spec), os.path.getmtime(path))
    except OSError as exc:
        raise LaunchError(f"adaptor {spec!r}: {exc}") from exc
    if key in _DECLARED:
        return _DECLARED[key]
    script = ("const m = await import(process.argv[1]); const c = m[process.argv[2]];"
              "if (!c || !Array.isArray(c.outputs) || !Array.isArray(c.accepts)) { console.error('not an adaptor class"
              " (static adaptorName, outputs, accepts)'); process.exit(2); }"
              "console.log(JSON.stringify({ name: c.adaptorName, outputs: c.outputs, accepts: c.accepts,"
              " properties: c.properties ?? [] }));")
    from pathlib import Path
    try:
        out = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", "--input-type=module",
                              "-e", script, Path(path).as_uri(), export], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"adaptor {spec!r}: node could not read it: {exc}") from exc
    if out.returncode != 0:
        raise LaunchError(f"adaptor {spec!r}: {(out.stderr or out.stdout).strip().splitlines()[-1:] or ['node failed']}")
    _DECLARED[key] = json.loads(out.stdout)
    return _DECLARED[key]


def shown(event_type: dict) -> str:
    """An event type as a problem shows it: its name, and its properties (`!`: required, `*`: identifying)."""
    props = [p["name"] + ("!" if p.get("required") else "") + ("*" if p.get("identifies") else "")
             for p in event_type.get("properties", [])]
    return event_type["name"] + (f" ({', '.join(props)})" if props else "")


def contract(home: str, group: Optional[str], policy: Optional[str] = None, pollers=(), none: bool = False) -> dict:
    """What a run takes, as the home says (ag's `contract`, in this process): the policy, its event types, the outputs
    of each poller and the properties each sets, where the pollers come from, the model. LaunchError for a policy or
    poller the home does not know."""
    from galaxia.agents.context.building import ConfigError, contract as asked, home as ag_home
    from galaxia.agents.context.store import paths
    with paths.at(home):
        try:
            return asked(ag_home(home), group, policy, list(pollers), none)
        except ConfigError as exc:
            raise LaunchError(str(exc)) from exc


def contract_problems(adaptor: str, group: Optional[str], home: str, policy: Optional[str] = None, pollers=(),
                      none: bool = False, warn=None) -> List[str]:
    """Why the policy this run would use cannot take what the adaptor and the group's pollers output -- nothing, if it
    can. It takes an event type it declares, with the properties it declares, and every one it requires: an adaptor's
    or a poller's events carry the properties it sets (`properties`). `warn` is told what is no problem but worth
    saying (no model set)."""
    asked = contract(home, group, policy, pollers, none)
    if asked.get("llm_problem"):
        raise LaunchError(asked["llm_problem"])
    if not asked.get("model", True) and warn:
        warn("no LLM model set: the context model's calls will fail until one is -- "
             "`galaxia config model gemini/gemini-3.8-flash`, say (or GALAXIA_LLM_MODEL)")
    types = {t["name"]: t for t in asked["event_types"]}
    declared = adaptor_declarations(adaptor)
    adaptor_name = declared.get("name") or adaptor
    problems, mismatched = [], []
    extra = sorted(set(declared["outputs"]) - set(types))
    if extra:
        problems.append(f"adaptor {adaptor_name} outputs: {', '.join(extra)}")
    for poller, outputs in asked["pollers"].items():
        extra = sorted(set(outputs) - set(types))
        if extra:
            problems.append(f"poller {poller} outputs: {', '.join(extra)}")
    sources = [(f"adaptor {adaptor_name}", declared["outputs"], declared.get("properties") or [])]
    sets = asked.get("poller_properties", {})
    sources += [(f"poller {poller}", outputs, sets.get(poller, [])) for poller, outputs in asked["pollers"].items()]
    for source, outputs, props_set in sources:
        for name in outputs:
            if name not in types:
                continue
            props = {p["name"]: p.get("required") for p in types[name].get("properties", [])}
            undeclared = sorted(set(props_set) - set(props))
            missing = sorted(p for p, required in props.items() if required and p not in props_set)
            if undeclared:
                mismatched.append(f"{source} sets {', '.join(undeclared)} on {name}, which declares "
                                  f"{', '.join(props) or 'no property'}")
            if missing:
                mismatched.append(f"{source} does not set {', '.join(missing)}, which {name} requires")
    problems = problems + mismatched
    if problems:
        where = {"default": "the pollers are [groups] context_sources: choose others with --poller (or --no-pollers), or change it",
                 "gatherer": f"the pollers are the gatherer's: edit its gatherer.toml (`galaxia config show {group}`)",
                 "given": "the pollers are the ones --poller named"}.get(asked.get("pollers_from"), "")
        problems = [f"the policy {asked['policy']} does not take what this run would send it:",
                    *(f"  {p}" + ("" if p in mismatched else f"   (not among {asked['policy']}'s event types)")
                      for p in problems),
                    f"{asked['policy']} takes: {', '.join(shown(t) for t in asked['event_types'])}",
                    *([where] if asked["pollers"] and where else [])]
    return problems


# ---------------------------------------------------------------- the session it opens


def paired_channel(home: str, group: str, session: str) -> Optional[str]:
    """The channel the harness's own session `session` is kept in where that is not its own id -- a run a platform
    started kept it under the platform's (`--channel`), its turns' `model_call` events naming the session -- as the
    group's database says; None: none such (it is kept under its own id), or no database to read."""
    from galaxia.core import home as homes          # (step 42: the log is in the home's data folder)
    path = next((p for p in (homes.log_db(home),) if os.path.isfile(p)), None)
    if path is None:
        return None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        try:
            row = conn.execute("SELECT e.p_channel FROM events e JOIN event_types t ON t.event_type_id = e.event_type_id "
                               "WHERE t.name = 'model_call' AND e.p_channel IS NOT NULL "
                               "AND json_extract(e.payload_json, '$.session') = ? ORDER BY e.row_id DESC LIMIT 1",
                               (session,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def claim(home: str, group: str, session: str, pid: int) -> Optional[str]:
    """Process `pid` -- the harness, once exec'd -- opens `session`, unless another process that still runs has it
    open (another terminal, the platform's agent mid-turn): then LaunchError. The platform's agent between its turns
    yields: it is stopped, and the session taken over (what is said of it, returned). Where a process cannot be told
    (neither Linux nor macOS), or on a client's node (claims.py's `kept`), nothing is recorded. On a copy whose server is
    not reached the claim cannot be made: LaunchError, nothing launched."""
    import galaxia.agents.execution.runtime.claims as claims
    from galaxia.utils.processes.recorded import identity
    if not claims.kept(home):
        return None
    from galaxia.agents.execution.runtime import local_claims
    process = identity(pid)
    if process is None:
        try:                                             # (a home that decides its own claims never opens a session
            decided = local_claims.active(home)          #  for a process it cannot tell: as before on every other)
        except local_claims.Unavailable as exc:
            raise LaunchError(f"session {session} cannot be opened: {exc}") from exc
        if decided:
            raise LaunchError(f"session {session} cannot be opened: the process opening it cannot be identified on "
                              f"this machine, which decides which process has it")
        return None
    import sqlite3
    try:
        got = claims.claim(session, process, "launcher", home=home)    # (execution's, in agents.db: step 22.5b)
    except sqlite3.OperationalError as exc:
        if not claims.server_not_reached(exc):
            raise
        # The home's data a copy, its server not reached: the claim is the server's to keep, and can be neither made
        # nor checked now. Nothing is launched without one -- two processes must never write one session -- and the
        # launch says so plainly (its message, where one was given, is told not sent: the runner's `_not_given`).
        raise LaunchError(f"session {session} cannot be opened while this machine's server is not reached: which "
                          f"process has it open is kept there. An agent already running goes on; start or resume "
                          f"this one once the server is back") from exc
    except local_claims.Unavailable as exc:            # (a home that decides its own claims, and cannot decide this one)
        raise LaunchError(f"session {session} cannot be opened: {exc}") from exc
    if got["claimed"]:
        claims.told(group, home)
    if got.get("claimed") is False:
        held = got.get("holder") or {}
        raise LaunchError(f"session {session} is already open in another process: "
                          f"{claims.named(held.get('pid'), held.get('opened_at'))}. Close it there, or go on in that "
                          f"one (the platform's chat gives a session up between its turns)")
    if got.get("took_over"):
        return f"session {session}: took it over from the platform's idle agent ({got['took_over'].get('pid')})"
    return None


# ---------------------------------------------------------------- the one launch path


def launch(name: str, run: Run, home: str, entry: Optional[Dict[str, Any]] = None, *, check: bool = True,
           policy: Optional[str] = None, pollers: Sequence[str] = (), no_pollers: bool = False,
           token: bool = False) -> Launch:
    """The harness `name` started for `run` (module doc): its class and settings, the contract checked (`check`; with
    the policy and pollers a new group is made with, where given), the environment it runs in (its settings' `env`, the
    home, the agent's own Python modules), the class's launch -- again in the channel a platform keeps its session in,
    where it resumes one so kept -- and the session claimed for `run.pid` (not in a dry run). `entry`: its section of
    config.toml, else read from the home's. `token` (a run started outside the platform: `galaxia <harness>`, step
    32.3a): its run given a token (`_tokened`). LaunchError where it cannot be started; the notes say what was set
    up."""
    path = config_path(home)
    from . import stub
    if os.environ.get(STAND_IN_BEFORE) and not stub.on():
        raise LaunchError(f"{STAND_IN_BEFORE} is set, which no longer stands a stand-in in a harness's place: set "
                          f"{stub.VARIABLE}=1 for the stub (or a command of your own), or unset {STAND_IN_BEFORE}; "
                          f"nothing is launched meanwhile")
    if entry is None:
        entry = (entries(home) or {}).get(name) or {}
    from .registry import instance
    h = instance(name, entry, home)
    section = settings(h, entry, name, path)
    notes: List[str] = []
    warnings: List[str] = []
    stand_in = getattr(h, "stand_in", False)              # the stub's: nothing real runs, nothing to check
    if not h.adaptor and not stand_in:
        raise LaunchError(f"[harnesses.{name}]: its class, {type(h).__name__}, names no adaptor")
    run.adaptor = resolve_adaptor(h.adaptor) if h.adaptor else ""
    if check and not stand_in:
        problems = contract_problems(run.adaptor, run.group, home, policy, pollers, no_pollers, warn=warnings.append)
        if problems:
            raise LaunchError("\n    ".join(problems))
    env = {**run.env, **extra_env(section), "GALAXIA_HOME": home}
    env["PYTHONPATH"] = with_pylib(env.get("PYTHONPATH"))
    if env.pop("GALAXIA_GROUP", None):
        # The harness's setup falls back on it; launched here, the group is the run's alone.
        notes.append("GALAXIA_GROUP is ignored here (it is not passed on): use --group, or [start] group")
    run.env = env
    run.command = [os.path.expanduser(str(c)) for c in section["command"]]
    if not run.command:
        raise LaunchError(f"[harnesses.{name}] command is empty in {path}")
    if run.machine is not None and not h.machine_route:
        notes.append(f"its machine tools are its own: {h.label or name} has no way to give them to an executor")
        if not run.dry_run:
            forget(home, run.machine.agent)              # (a run before's word of one, and its run token, taken back)
        run.machine = None
    if run.machine is not None:
        run.machine.harness = run.machine.harness or name
    out = h.launch(run, section, home)
    if run.machine is not None and not run.dry_run:      # the relay told, before the harness first reaches it (it runs
        try:                                             # once launched): as its launch left it (its version)
            register(home, run.machine)
        except (OSError, ValueError) as exc:
            raise LaunchError(f"its machine tools could not be given to its executor: {exc}") from exc
    if not run.channel and out.session and run.group and h.picks_session_id:
        kept = paired_channel(home, run.group, out.session)     # a session a platform kept under its own id,
        if kept and kept != out.session:                             # resumed here: kept there still
            run.channel = kept
            out = h.launch(run, section, home)
    if token and not run.dry_run:
        out = _tokened(h, run, section, home, out)
    out.notes = [*notes, *out.notes]
    out.warnings = [*warnings, *out.warnings]
    own = run.channel or out.session                     # the channel the run's session is kept in, where known
    if own and run.pid and not run.dry_run:
        said = claim(home, run.group or own, own, run.pid)
        if said:
            out.notes.append(said)
    return out


def _tokened(h: Harness, run: Run, section: Dict[str, Any], home: str, out: Launch) -> Launch:
    """(step 32.3a) A run started outside the platform (`galaxia <harness>`) given its run's token, as the runtime gives
    every run it starts one: minted for the id its session is kept under (the run's channel, else its session) and put
    in its environment (GALAXIA_RUN_TOKEN) with that id (GALAXIA_AGENT, as the platform's runs have it), so its
    commands' `galaxia actors` are answered as it. Where its arguments name no session, one is named for it first, as
    the platform names its runs': a harness that picks its id at its first call kept under a new channel of the run's
    (`--channel`), another told a new session's id (its launcher's `named_session`: Claude Code's `--session-id`),
    and launched again so (a fork too: Claude Code keeps it under the id it is given). A harness that can be told no id
    (none of `picks_session_id` and no `named_session`) runs with no token: said, and its `galaxia actors` refused
    as it, saying why."""
    import uuid
    from galaxia.utils import run_token
    if not (run.channel or out.session):
        new = str(uuid.uuid4())
        if h.picks_session_id:
            run.channel = new
            out = h.launch(run, section, home)
        else:
            named = getattr(h, "named_session", lambda *a: None)(list(run.args), new, run.env, run.cwd)
            if named is not None:
                run.args = named
                out = h.launch(run, section, home)
    own = run.channel or out.session
    if not own:
        out.warnings.append(f"its session's id isn't known at launch ({h.label or 'this harness'} can't be told one), "
                            "so its run has no run token: `galaxia actors` in it is refused as it -- start it from "
                            "Galaxia, or give it `--channel <a name>`, for one")
        return out
    import galaxia.agents.execution.runtime.run_tokens as run_tokens      # (execution's, in agents.db, as its claim)
    out.env = {**out.env, run_token.VAR: run_tokens.mint(own, home), "GALAXIA_AGENT": own}
    out.notes.append(f"its run token given (GALAXIA_RUN_TOKEN), for {own}")
    return out


def describe(name: str, home: str, entry: Optional[Dict[str, Any]] = None) -> List[str]:
    """For `galaxia config`: a harness's class, settings and what they resolve to, a line each; a problem as its line."""
    try:
        from .registry import instance
        h = instance(name, entry, home, stand_in=False)
        section = settings(h, entry, name, config_path(home))
    except LaunchError as exc:
        return [f"problem:  {exc}"]
    lines = [f"class:    {type(h).__module__}:{type(h).__name__}" + ("" if (entry or {}).get("class") else " (built in)")]
    if h.adaptor:
        try:
            declared = adaptor_declarations(resolve_adaptor(h.adaptor))
            lines.append(f"adaptor:  {h.adaptor}  outputs: {', '.join(declared['outputs'])}"
                         f"  sets: {', '.join(declared.get('properties') or []) or '-'}")
        except LaunchError as exc:
            lines.append(f"problem:  {exc}")
    lines.append(f"command:  {' '.join(map(str, section['command']))}")
    if section.get("env"):
        lines.append(f"env:      {sorted(section['env'])}")
    return lines + h.describe(section, {**os.environ, **extra_env(section)})


def template_section(h: Harness) -> str:
    """A built-in harness's section of config.toml, its defaults written out, each with its note: as `ag` first writes
    [cli] (galaxia/cli/config.py)."""
    def value(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return str(v)
        if isinstance(v, (list, tuple)):
            return "[" + ", ".join(value(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{" + ", ".join(f"{k} = {value(x)}" for k, x in v.items()) + "}"
        return json.dumps(str(v))
    lines = [f"[harnesses.{h.name}]"]
    for key, v in h.defaults.items():
        line = f"{key:<8} = {value(v)}"
        note = h.setting_notes.get(key)
        lines.append(f"{line:<28}# {note}" if note else line)
    return "\n".join(lines) + "\n"
