"""The home's settings, read in one place (DESIGN.md, "Step 20c": settings read in one place; 3.11 Settings; the
glossary's "settings"): config.toml and each group's gatherer.toml, opened, parsed and written by this package alone --
every reader of the agent layer and of ag asks it (tests/test_settings_files.py holds it so).

The agent layer's settings (lighthouse/agents/settings/ since step 22.5b: context's settings/ before), which every part
reads -- a group's settings and the policies, the context's, are most of both files; the agent layer's own sections (an
agent's start, `lighthouse <harness>`'s group, each harness's section) are typed in the model (model/settings.py), which
every part imports. The sections keep their names until step 21's home move renames them; the types use those names
already, each mapped from today's key in one place (context.py's and agents.py's KEYS).

    files.py      the files themselves: the only module that opens them; parsed, written whole, edited in place
    context.py    the context's settings: a group's (GroupSettings), the policies and pollers (PolicyEntry,
                  PollerEntry), the context model (ModelSettings)
    agents.py     the agent layer's: an agent's start (AgentSettings), `lighthouse <harness>`'s (StartSettings), each
                  harness's section (HarnessSection); the file whole, as AgentAPI's `config` shows it and changes it
    text.py       the files' text edited in place, keeping comments and other lines
    errors.py     ConfigError (and BadSetting): the one settings error

When each is read -- unchanged by this package, each reader as before:
    read anew at each call, a change applying at once: an agent's start (its folder trusted, `[platform]
        trust_folders`), what a message opens (`[agents] chat`), whether a launch turns its harness's own subagent
        tool off (`[agents] subagents`), the harnesses a start offers and a launch's harness ([harnesses]), `ag`'s
        own run, AgentAPI's `config`, the context sources' group settings (every CONFIG_CHECK seconds: asking.py)
    read again when its mtime changed (a stat at each call): config.toml's context sections ([policies], [pollers],
        [context.model]: ag's home, per process); the view's group policy is read at each home read, parsed again
        when its bytes changed
    read again at each model call: a group's gatherer.toml (its policy fixed once its reads were made by one)
    read once a process: harnesses of the user's own (`class`: the registry, per home), a policy's or the LLM's
        own module (ag's home): a change of their code needs their processes restarted
"""

from .errors import BadSetting, ConfigError
from .files import CONFIG, GROUP, HARNESSES, config_file, group_file
from .context import (CLI_MODELS, DEFAULT_POLICY, LLM_KEYS, GroupSettings, ModelSettings, PolicyEntry, PollerEntry)
from .text import set_keys

__all__ = ["BadSetting", "ConfigError", "CONFIG", "GROUP", "HARNESSES", "config_file", "group_file", "CLI_MODELS",
           "DEFAULT_POLICY", "LLM_KEYS", "GroupSettings", "ModelSettings", "PolicyEntry", "PollerEntry", "set_keys"]
