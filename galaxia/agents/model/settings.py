"""The agent layer's settings (DESIGN.md, "Step 20c": settings read in one place; 3.11): what the home's config.toml says
of the agents and their harnesses, as values -- read and parsed by the settings module alone
(galaxia/agents/settings/), which makes these of the file's sections. The context's own settings (a group's
policy, the policies, the context model) are its types there. Standard library only, no I/O.

Named as step 21's home move will name the sections; until then each is read from today's keys (the settings module's
KEYS, the one place that maps them):

    AgentSettings     [platform] (step 21: [agents]): `trust_folders` -- an agent's terminal starts with its folder
                      trusted, unless false -- `chat`, what a message opens for an agent with no terminal open
                      (the runtime's CHAT_MODES; anything else: the runtime's default) -- and `subagents` (step 26),
                      how an agent starts a subagent: "actors" (SUBAGENTS' first, the default), as an actor, through
                      the platform's tools, its harness's own subagent tools off; "harness", with its harness's own
                      tools (anything else: DEFAULT_SUBAGENTS); read at each launch -- and `machine_tools` (DESIGN.md,
                      "Step 33", 33.5), how an agent given an executor reaches its machine: "galaxia_exec"
                      through galaxia_exec alone, or "harness" for the harness's own tools. A string sets the
                      default for every harness; a table may set "default" and individual harness names.
                      "mcp" exposes the executor's tools directly to Codex. If unset, Codex uses MCP and other
                      harnesses use galaxia_exec -- where the executor is not on the machine the agent's run
                      is on. Where it is, and nothing is set or "native" (33.6): the harness's original tools,
                      run by the harness.
    StartSettings     [cli] (step 21: [start]): `group`, the group `lighthouse <harness>` files a run into when none is
                      named (today's key `gatherer`; "." one per session); `detach_key`, the key that detaches a
                      terminal attached to an agent (`lighthouse <harness>`, `lighthouse attach`): "ctrl-\\" (DETACH_KEYS'
                      first, the default) or "none" (no key: closing the terminal detaches); `harness` (step 25), the
                      harness a new agent starts on where its start names none -- the page's "+ Agent" -- as written
                      ("": none set, Claude Code where it runs: the runtime's `start_harness`)
    HarnessSection    [harnesses.<name>] (step 21: [harnesses.<name>]): one harness's section as written -- its
                      launcher's options and, for a harness of the user's own, its class -- over which the harness's
                      class's shipped defaults apply (launching.py's `settings`)
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Mapping, Optional, cast

#: The group a run files into when the settings name none (ag's DEFAULT_GROUP).
DEFAULT_GROUP = "default"
#: [start] detach_key's values: Ctrl-\ detaches (the default: the user's choice 4, 2026-12-01), or no key does.
DETACH_KEYS = ("ctrl-\\", "none")
DEFAULT_DETACH_KEY, NO_DETACH_KEY = DETACH_KEYS
#: [agents] subagents' values (DESIGN.md, "Step 26", 4): a subagent an actor, its harness's own subagent tool off at
#: launch; or the harness's own subagents, as before.
SUBAGENTS = ("actors", "harness")
SUBAGENTS_ACTORS, SUBAGENTS_HARNESS = SUBAGENTS
#: How agents start subagents where the settings say nothing (or what no value of SUBAGENTS is): as actors, since the
#: live checks of step 26.4.
DEFAULT_SUBAGENTS = SUBAGENTS_ACTORS
#: [agents] machine_tools' values (DESIGN.md, "Step 33", 33.5): an agent's machine reached through galaxia_exec alone;
#: or its harness's own machine tools too, as before. The user's word (2026-12-07): galaxia_exec alone, the harness's
#: own kept as this setting.
#: "native" (2026-12-13, DESIGN.md "Step 33", 33.6): an agent whose executor is on the machine it runs on itself keeps
#: its harness's original tools, run by its harness -- no stand-ins, no relay, no galaxia.machine; one whose executor is
#: elsewhere reaches it as DEFAULT_MACHINE_TOOLS says (Codex "mcp", the others "galaxia_exec"). What holds where
#: nothing is set: an executor on the agent's own machine is the usual case, and its harness's own tools the plainest.
MACHINE_TOOLS = ("galaxia_exec", "harness", "mcp", "native")
MACHINE_GALAXIA_EXEC, MACHINE_HARNESS, MACHINE_MCP, MACHINE_NATIVE = MACHINE_TOOLS
#: A mode by its name since the rename to Lighthouse -> the one it is (`of`): "lighthouse_exec" is "galaxia_exec"
MACHINE_RENAMED = {"lighthouse_exec": MACHINE_GALAXIA_EXEC}
#: How a harness other than Codex reaches an executor that is not on its agent's own machine when no mode is configured
#: (on its own machine: MACHINE_NATIVE).
DEFAULT_MACHINE_TOOLS = MACHINE_GALAXIA_EXEC
#: The keys of a harness's section that name a class of the user's own: `class = "module:Class"` or "file.py:Class"
#: (relative to the home), or `file = "file.py"` with `class = "Class"`.
OWN_CLASS = ("class", "file")


@dataclass(frozen=True)
class AgentSettings:
    """[agents]' settings the runtime reads (module doc). `chat` is the value as written where it is text, else
    None: the runtime takes it where it is one of its modes. `subagents` one of SUBAGENTS; `machine_tools` one of
    MACHINE_TOOLS."""
    trust_folders: bool = True
    chat: Optional[str] = None
    subagents: str = DEFAULT_SUBAGENTS
    machine_tools: Optional[str] = None
    machine_tools_by_harness: Mapping[str, str] = field(default_factory=dict[str, str])

    def machine_tools_for(self, harness: str) -> str:
        """How `harness` reaches an executor: never MACHINE_NATIVE, which says so only for an executor that is not on
        the agent's own machine -- what it is where nothing is set (`native_machine_tools_for` says the rest)."""
        fallback = MACHINE_MCP if harness == "codex" else DEFAULT_MACHINE_TOOLS
        mode = self.machine_tools_by_harness.get(harness, self.machine_tools or fallback)
        if mode == MACHINE_NATIVE:
            return fallback
        return DEFAULT_MACHINE_TOOLS if mode == MACHINE_MCP and harness != "codex" else mode

    def native_machine_tools_for(self, harness: str) -> bool:
        """Whether `harness` keeps its original machine tools where its executor is on its own machine
        (MACHINE_NATIVE): said so, or nothing said of it -- the default since 2026-12-13 (the user's word)."""
        return self.machine_tools_by_harness.get(harness, self.machine_tools) in (None, MACHINE_NATIVE)

    @classmethod
    def of(cls, table: object) -> "AgentSettings":
        """Of [agents] as parsed; a section of any other type uses defaults."""
        if not isinstance(table, dict):
            return cls()
        section = cast(Dict[str, Any], table)
        chat = section.get("chat")
        subagents = section.get("subagents")
        machine = section.get("machine_tools")
        machine = MACHINE_RENAMED.get(machine, machine) if isinstance(machine, str) else machine
        modes: Dict[str, str] = {}
        if isinstance(machine, dict):
            configured = {name: MACHINE_RENAMED.get(mode, mode) if isinstance(mode, str) else mode
                          for name, mode in cast(Dict[str, Any], machine).items()}
            modes = {name: mode for name, mode in configured.items() if mode in MACHINE_TOOLS}
        default = modes.pop("default", None)
        if machine in MACHINE_TOOLS:
            default = machine
        return cls(trust_folders=section.get("trust_folders") is not False,
                   chat=chat if isinstance(chat, str) else None,
                   subagents=subagents if subagents in SUBAGENTS else DEFAULT_SUBAGENTS,
                   machine_tools=default, machine_tools_by_harness=modes)


@dataclass(frozen=True)
class StartSettings:
    """[cli]'s own settings (module doc). `group` is the value as written (TOML may hold any type there), else
    DEFAULT_GROUP; `detach_key` one of DETACH_KEYS (the settings module refuses another); `harness` as written, "" for
    none."""
    group: object = DEFAULT_GROUP
    detach_key: str = DEFAULT_DETACH_KEY
    harness: str = ""


@dataclass(frozen=True)
class HarnessSection:
    """One harness's section of the settings, as written (module doc): `entry` its keys and values, the launcher's
    options and the user's own class (OWN_CLASS) -- what the harness's launch and its describe are given."""
    name: str
    entry: Mapping[str, Any]

    @property
    def own_class(self) -> str:
        """What its OWN_CLASS keys name, as "module:Class" or "file.py:Class"; "" for none."""
        named = str(self.entry.get("class") or "")
        if named and self.entry.get("file"):
            return f"{self.entry['file']}:{named}"
        return named

    @property
    def env(self) -> Dict[str, Any]:
        """Its `env` table, {} where it has none (or not a table)."""
        given = self.entry.get("env")
        return cast(Dict[str, Any], given) if isinstance(given, dict) else {}

    def over(self, defaults: Mapping[str, Any]) -> Dict[str, Any]:
        """Its options over a harness's shipped defaults (its class's `defaults`): what its launch is given -- without
        what names its class (OWN_CLASS); a `command` of one word made a list of it."""
        out: Dict[str, Any] = {**defaults, **{k: v for k, v in self.entry.items() if k not in OWN_CLASS}}
        if isinstance(out.get("command"), str):
            out["command"] = [out["command"]]
        return out

    def as_dict(self) -> Dict[str, Any]:
        """The section as a dict of its own (the launch's and the harness classes' form)."""
        return dict(self.entry)
