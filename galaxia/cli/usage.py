"""ag's options and commands, as data: `ag --help` lists them, the parser accepts exactly
these options (tests/context/test_cli.py holds it to that), and the docs' tables are made from
them (docs_build/hooks.py)."""

#: (option, what it does), in the order `ag --help` and the docs list them.
OPTIONS = (
    ("--group NAME", "Join the named group, created if it does not exist. Overrides `[start] group`."),
    ("--group .", "Give each session a new group of its own, named after the session."),
    ("--policy P", "Create the group with policy `P`. Refused if it exists with another policy."),
    ("--poller X", "Create the group with context source `X` (repeatable)."),
    ("--no-pollers", "Create the group with no context sources."),
    ("--channel ID", "Keep the session in channel `ID` of the group, for a harness that picks its session's id only "
                     "at its first call (codex, agy): the session is known by `ID` from its start."),
    ("--dry-run", "Print the command and environment that would run, and run nothing."),
    ("--quiet", "Start the harness without Lighthouse's notes on what it set up. Problems still print."),
    ("-h, --help", "Show this help."),
)

#: (command, what it does).
COMMANDS = (
    ("lighthouse --help", "Show this help."),
    ("lighthouse <harness> [what to ask]", "Start an agent of the harness, in the group --group names (else [start] "
                                        "group), and attach this terminal to it."),
    ("lighthouse attach <agent>", "Attach this terminal to an agent that runs; Ctrl-\\ detaches ([start] detach_key)."),
    ("lighthouse config", "Show where the settings are, and what each harness resolves to."),
    ("lighthouse config model [NAME] [--api-base URL] [--key-env VAR]", "Show or set the context model: the LLM the "
                                                                     "policies call."),
    ("lighthouse status / lighthouse stop [--all]", "Show what runs / stop the platform (--all: everything, every agent)."),
    ("lighthouse agents [show|who|send|new|when ...]", "From an agent's shell: the other agents of its group, a message to one "
                                               "or to the coordinator agent (`lighthouse agents --help`)."),
    ("lighthouse apps [list|help|mine|call ...]", "The apps: every one installed, an app's instructions and tools, the instances "
                                          "this agent may use, and a call of one (`lighthouse apps --help`)."),
    ("lighthouse ls [path]", "From an agent's shell: the platform's folders, agents and apps, walked like a directory."),
    ("lighthouse groups [show|folder|agent|merge|rename ...]", "The home's groups, who shares context with whom, and changes "
                                                        "to them, each said first (`lighthouse groups --help`)."),
    ("lighthouse config groups", "List every group: its policy, context sources, events and last activity."),
    ("lighthouse config show <group>", "Show a group's resolved settings."),
    ("lighthouse config new <group> [--policy P] [--poller X ... | --no-pollers]", "Create a group ahead of use."),
    ("lighthouse config list", "List every available policy and context source, and any problem."),
    ("lighthouse home", "Print the home directory."),
)


def _columns(rows, width: int = 22) -> str:
    """Two columns; an entry wider than `width` puts its description on the next line."""
    out = []
    for a, b in rows:
        b = b.replace("`", "")
        out.append(f"  {a.ljust(width)}{b}" if len(a) < width else f"  {a}\n  {'':{width}}{b}")
    return "\n".join(out)


def help_text(intro: str) -> str:
    """`ag --help`: the package's docstring, then the options and the commands."""
    return f"{intro.strip()}\n\nOptions (before the harness's name):\n{_columns(OPTIONS)}\n\nCommands:\n{_columns(COMMANDS)}"
