"""The proactive context manager: earlier history as sections built in the background, aware of what happens outside
the conversation (file changes, stream messages), with the user's requests to the session's OTHER channels shown
during a task. The built-in policy, known to the settings by its name, `proactive_context_manager` (settings/context.py's
BUILT_IN: this package, its class ProactiveContextManager).

    policy.py     ProactiveContextManager(Policy): its entry points, and who calls each when
    config.py     ProactiveContextManagerConfig: what can be tuned -- when it builds, the budgets of its sections, the
                  models the tools call -- and the config from options
    prompts.py    every text the agent reads (what every agent is told of the others besides: the interface's)
    tables.py     its tables and their operations
    limits.py     counting tokens as the provider does, and the harness's own limit
    events.py     the event types it registers (the standard ones) and the outside types' builders

    read/         one read
      assembly.py           the read itself: the items in order, the group's messages at their rows, what it starts
                            and waits for
      adoption.py           the build it uses: a newer ready one laid out as sections; where the word-for-word part
                            starts
      left_out.py           over the limit: which steps become left-out notes
      sections.py           a build's history sections, as text
      visibility.py         which of the group's other sessions a session is shown
      parallel.py           their requests shown in place, their tasks, the note when a group changes
      external_events.py    file-change notices and messages from a stream
      messages.py           the group's messages as made items: their names, and making one
    build/        what it builds in the background
      builds.py             what gets built, and when: a build (tasks, their summaries, a ranking of earlier ones)
                            and the new-task check
      jobs.py               running them: claiming, starting the worker, waiting, what a failed one leaves behind

Composed from the policies' toolkit (lighthouse/agents/context/policies/toolkit/), for any context source.
"""

from .config import ProactiveContextManagerConfig
from .policy import ProactiveContextManager

__all__ = ["ProactiveContextManager", "ProactiveContextManagerConfig"]
