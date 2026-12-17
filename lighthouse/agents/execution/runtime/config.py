"""ag's own settings: the home's config.toml (<home>/config.toml), which ag makes and reads -- never imported, ag
is run as a command (the context code's, launch.py's `home_command`). Read (`read`: AgentAPI's `config`) and written here, as the
application's Settings page shows and edits them through AgentAPI:

    [context.model]      the context model: set through `ag model`, as from the command line (`set_model`: AgentAPI's
                        `set_model`)
    [context] policy  the policy a new group gets       (`set_defaults`: AgentAPI's `set_defaults`)
    [groups] context_sources   the pollers a new group gets
    [cli] group      the group `ag <harness>` files into when none is named
    [start] harness  the harness a new agent starts on where its start names none (step 25: Settings' General)
    the rest            the catalog of policies and pollers, and each harness's launcher: shown,
                        and edited as the file itself      (`save_text`: AgentAPI's `save_config`)

Every write keeps the file's other lines, comments included, and is refused when the file would not
parse, or when it changed since the page read it (`version`, a hash of its text): ConfigError -- BadSetting, where
what was asked is not a setting ag takes. The file is read, parsed and written by the settings alone
(lighthouse/agents/settings/agents.py); `ag model` runs as a command of its own."""

import os
import subprocess
from typing import Any, Dict, List, Optional

from lighthouse.agents import settings
from lighthouse.agents.settings import agents as home_settings
from lighthouse.agents.settings import text as settings_text
from lighthouse.agents.execution.runtime import launch
from lighthouse.agents.model.agent import GroupId
from lighthouse.core import home

#: The environment variables that override the model's settings in the file, for the processes that have them.
LLM_ENV = (("LIGHTHOUSE_LLM_MODEL", "model"), ("LIGHTHOUSE_LLM_URL", "api_base"), ("LIGHTHOUSE_LLM_KEY", "key"))
GROUP_NAME = home_settings.GROUP_NAME      # the group names ag takes, as its own command checks them

#: The settings' one error (lighthouse/agents/settings/errors.py): why config.toml was not written, or ag's model
#: not set -- the file is not as it was read, there is none yet, or ag could not be run or would not set it; and
#: BadSetting, of those, what was asked not a setting ag takes (a policy or poller it does not have, a group's name it
#: would not take, a text that does not parse).
ConfigError = settings.ConfigError
BadSetting = settings.BadSetting

#: The file's text edited in place (the settings' text.py), by these names as before.
set_key = settings_text.set_key
_toml = settings_text.toml_scalar
_header = settings_text.header
_value_end = settings_text.value_end
_version = home_settings.version


def path() -> str:
    return settings.config_file(home.HOME)


def read() -> Dict[str, Any]:
    """The settings as the page shows them: the file's text and `version`, and what it says, read by the settings
    (agents.py's `view`) -- `error` when it does not parse. `exists` is False before ag first ran here."""
    return home_settings.view(path(), {var: os.environ[var] for var, _ in LLM_ENV if os.environ.get(var)}, _sources())


def _sources() -> List[str]:
    """The context sources there are, by name (the apps with a [context_source], first-party ones too): what a new group
    may have on."""
    from lighthouse.agents.context.sources import found
    try:
        return sorted(found.find(home.HOME))
    except OSError:
        return []


def set_defaults(version: str, policy: Optional[str] = None, pollers: Optional[List[str]] = None,
                 group: Optional[GroupId] = None, harness: Optional[str] = None) -> Dict[str, Any]:
    """[context] policy, [groups] context_sources, [start] group and harness (one of the harnesses Lighthouse has; "":
    none set): each given set, the rest of the file kept."""
    from lighthouse.agents.execution import harnesses
    home_settings.set_defaults(path(), version, policy, pollers, group, _sources(), harness,
                               list(harnesses.HARNESSES))
    return read()


def save_text(text: str, version: str) -> Dict[str, Any]:
    """config.toml replaced by `text`, as the reader edited it."""
    home_settings.save(path(), text, version)
    return read()


def set_model(model: str, api_base: Optional[str] = None, key_env: Optional[str] = None) -> str:
    """[context.model] set by the context code's `model` (`ag model`'s) -- which makes config.toml if there is none --
    run on this Python (launch.py's `home_command`), in its agents' environment (`agent_env`): what it says the model
    now runs on. `api_base` / `key_env` None: left as they are; "": removed. ConfigError: it could not be run, or would
    not set it (its words)."""
    arguments = [model]
    for flag, value in (("--api-base", api_base), ("--key-env", key_env)):
        if value is not None:
            arguments += [flag, value.strip()]
    try:
        done = subprocess.run([*launch.home_command(), "model", *arguments], env=launch.agent_env(),
                              capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConfigError(f"could not run ag: {exc}") from exc
    if done.returncode != 0:
        raise ConfigError((done.stderr or done.stdout).strip() or f"ag model exited {done.returncode}")
    return done.stdout.strip()
