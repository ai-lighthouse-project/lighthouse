"""Settings and identity: config, set_model, set_defaults, save_config, whoami, contribute (DESIGN.md, "AgentAPI").

ag's settings are its config.toml, ag's file, read and written by the agent layer (lighthouse/agents/execution/runtime/config.py):
read (`read`), its model set by `ag model`, run as the agent layer runs ag for its agents (`set_model`), a new
group's defaults set and the file saved as the reader edited it (`set_defaults`, `save_text`).
"""

import contextlib
from typing import Any, Callable, Dict, List, Optional

from lighthouse.agents.execution.runtime.config import BadSetting, ConfigError

from lighthouse.agents.model.errors import Invalid, Refused
from lighthouse.agents.protocols.agent_api import ModelSet, Version
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


@contextlib.contextmanager
def _config_errors():
    """config.py's errors made AgentAPI's: what was asked not a setting ag takes, Invalid; any other, Refused."""
    try:
        yield
    except BadSetting as exc:
        raise Invalid(str(exc)) from exc
    except ConfigError as exc:
        raise Refused(str(exc)) from exc


class SettingsCalls:
    parts: AgentParts
    _version: Callable[[], Version]                         # LocalAgentAPI's

    def config(self) -> Dict[str, Any]:
        """config.toml as the page shows it (config.py's `read`): its text and `version`, and what it says -- the
        model ag's policies call, the policies and pollers there are and those a new group gets, ag's [cli] -- with
        `error`, why it does not parse; `exists` False before ag first ran here."""
        return self.parts.runtime.read_settings()

    def set_model(self, model: str, *, api_base: Optional[str] = None, key_env: Optional[str] = None) -> ModelSet:
        """[context.model] set by `ag model`, which makes config.toml if there is none: what ag says the model runs on.
        `api_base` / `key_env` None: left as they are; "": removed. Invalid: no model named. Refused: ag could not be
        run, or would not set it (its words)."""
        model = (model or "").strip()
        if not model:
            raise Invalid("name a model, e.g. claude-code/sonnet or gemini/gemini-3.8-flash")
        with today_errors(), _config_errors():         # a SessionError: no ag to run
            said = self.parts.runtime.set_model(model, api_base, key_env)
        return ModelSet(v=self._version(), said=said)

    def set_defaults(self, version: str, *, policy: Optional[str] = None, pollers: Optional[List[str]] = None,
                     gatherer: Optional[str] = None, harness: Optional[str] = None) -> Dict[str, Any]:
        """(`gatherer`: AgentAPI's name for the group, its wire's until a protocol renames it.) What a new group gets -- [context] policy, [groups] context_sources -- and [cli] group, each given set in
        config.toml as it was read (`version`), the rest of the file kept: config.toml as `config` answers it. Invalid:
        a policy or poller it does not have, a group's name ag would not take. Refused: there is no config.toml yet,
        or it changed since it was read. `harness` (step 25): [start] harness, the harness a new agent starts on where
        its start names none -- one of those Lighthouse has, "" none set."""
        with _config_errors():
            return self.parts.runtime.set_defaults(version, policy, pollers, gatherer, harness)

    def save_config(self, text: str, version: str) -> Dict[str, Any]:
        """config.toml replaced by `text`, as the reader edited the one they read (`version`): as `config` answers it.
        Invalid: the text does not parse. Refused: the file changed since it was read."""
        with _config_errors():
            return self.parts.runtime.save_settings(text, version)
