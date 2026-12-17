"""Policies: each one a way of turning a group's database into a context.

    toolkit/        the toolkit every policy may compose its context from: history,
                    segmentation, summaries, boundary checks, ranking, rendering,
                    reading JSON out of a model's answer
    proactive_context_manager/
                    the built-in policy: earlier history as sections at decreasing detail,
                    built in the background; the two outside types any context source
                    returns -- `environment_update` notified when the conversation refers
                    to its subject, `context_stream` shown where it arrived; and the user's
                    requests to the session's other channels, shown during a task

A policy imports lighthouse.agents.context.interface -- the contract -- and nothing of the context
manager (lighthouse.agents.context.manager): everything it works with is given to it.
At construction, whichever of format, llm (with its default model), options,
tokenizer and jobs it takes; set by the manager, `tokenizer` (when not given) and
`gatherers`, which opens a group's store outside a read; on each call, the group's
store (lighthouse.agents.context.interface.GathererStore), which holds what policies share -- the
events, their types, the made items, the read log -- and gives a sqlite3
connection's methods for the tables the policy keeps itself. Background work
goes through `jobs` (lighthouse.agents.context.interface.Jobs), which runs the policy's method of
that name in another process. A policy knows events by their types alone:
the event types it works from (the standard ones: the interface's event_types.EVENT_TYPES),
grouped, resolved to the group's ids.

To add a policy, write a lighthouse.agents.context.interface.Policy subclass -- in a file of the
home's plugins/ folder, or in any importable package -- and name it in config.toml:
`[context.policies.<name>] class = "module:Class"` (or `file = "mine.py"`, `class = "MyPolicy"`),
then a group's `policy = "<name>"`.
"""
