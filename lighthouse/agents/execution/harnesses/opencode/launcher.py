"""Opencode's launcher (DESIGN.md, "Step 20c": its plugin's `launcher` part): how it is started: its arguments, its
environment, its models, its settings. Moved at step 20c from its facts and launch modules and its class's settings.

How opencode is started (its class's `launch`, for `ag opencode ...`): opencode, with the context manager's
plugin (setup.ts, beside this) added for this run through
OPENCODE_CONFIG_CONTENT, a config opencode merges over its own -- its other
plugins, its configs and their files stay as they are. opencode drops a
plugin named twice, keeping the last -- this one, merged after your global
and project configs -- so a config that loads this one already is no matter
(though options given it there give way to ag's). The group is the
plugin's `gatherer` option.
An OPENCODE_CONFIG_CONTENT of your own is kept, the plugin added to it.
"""

from ..base import LauncherBase
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from ..launching import Launch, LaunchError, Run


PLUGIN = Path(__file__).resolve().with_name("setup.ts").as_uri()     # opencode's setup


def config_content(existing: str = "", group: Optional[str] = None) -> str:
    """OPENCODE_CONFIG_CONTENT: the one given (if any), with the plugin -- and
    the group as its `gatherer` option."""
    try:
        cfg = json.loads(existing) if existing.strip() else {}
    except ValueError as exc:
        raise LaunchError(f"OPENCODE_CONFIG_CONTENT is not JSON ag can add to: {exc}") from exc
    if not isinstance(cfg, dict):
        raise LaunchError("OPENCODE_CONFIG_CONTENT is not a JSON object")
    plugins = [p for p in cfg.get("plugin") or [] if (p[0] if isinstance(p, list) and p else p) != PLUGIN]
    plugins.append([PLUGIN, {"gatherer": group}] if group else PLUGIN)
    return json.dumps({**cfg, "plugin": plugins})


def launch(h, run: Run, settings: Dict[str, Any], home: str) -> Launch:
    given = run.env.get("OPENCODE_CONFIG_CONTENT", "")
    env = {**run.env, "OPENCODE_CONFIG_CONTENT": config_content(given, run.group)}
    if run.adaptor:
        env["LIGHTHOUSE_ADAPTOR"] = run.adaptor                                           # setup.ts loads it
    return Launch([*run.command, *run.args], env)


def describe(settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
    return [f"plugin: {PLUGIN} (OPENCODE_CONFIG_CONTENT)"]


class OpencodeLauncher(LauncherBase):
    """Opencode's launcher part."""

    defaults = {"command": ["opencode"], "env": {}}
    setting_notes = {"command": "the opencode to run", "env": "extra environment for opencode"}
    environment = (("LIGHTHOUSE_OPENCODE_TIMEOUT_MS", "300000", "How long a model call waits for the Gatherer."),
                   ("LIGHTHOUSE_OPENCODE_COMPACTION", "off", "`allow`: keep OpenCode's own compaction on."))

    def launch(self, run, settings: Dict[str, Any], home: str):
        return launch(self, run, settings, home)

    def describe(self, settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
        return describe(settings, env)
