"""The settings' errors, one class for all (DESIGN.md, "Step 20c": one ConfigError; three before -- ag's home's, ag's
command's and the runtime's -- now each the name of this one). Standard library only.

    ConfigError   a setting that cannot be read, resolved or written as asked: a file that is not TOML or not shaped as
                  its section must be, a policy or poller (or the LLM) that cannot be loaded or built, a group that asks
                  for what is not allowed, config.toml not as it was read (or none yet), `ag model` that could not run
    BadSetting    of those, what was asked is not a setting the agent layer takes: a policy or poller it does not have,
                  a group's name it would not take, a text that does not parse (AgentAPI's Invalid; any other
                  ConfigError its Refused)
"""


class ConfigError(ValueError):
    """A setting that cannot be read, resolved or written as asked (module doc)."""


class BadSetting(ConfigError):
    """What was asked is not a setting the agent layer takes (module doc)."""
