"""The context-management toolkit: what a policy composes a context from.

Part of lighthouse.agents.context.policies because only policies use it; the manager knows nothing of it, and it imports
nothing of the manager (lighthouse.agents.context.interface alone). A policy of one's own may use it as the built-in does.

A tool computes something and returns or stores it; it decides nothing about what goes into a context or what runs
next. Those decisions are a policy's (lighthouse/agents/context/policies/<policy>/), which composes the tools in its own
`read`, `build` and `check`. Nothing here imports a policy.

    history.py       Entry, Turn, Task: a channel's history, by type -- loading its rows (rows, split, turns,
                     arrange, other_requests, opens_turn), what came in with a request (batch_start, batch_at), and
                     helpers over turns and tasks (messages, by_turn, task_turns, full_entries, message_entries,
                     task_tokens, locate)
    type_groups.py   TypeGroups: how a policy groups the event types it knows; the tools take one
    properties.py    the standard properties read off a read, a row or properties: channel_of, channel_filter,
                     cwd_of, same_place (the Property declarations are the interface's event_types)
    answers.py       reading JSON out of a model's answer (the object with a key; (a, b) pairs)

    segmentation.py  turns -> named tasks                     (model calls)
    summarize.py     what each task established               (model calls; RETENTION, what is kept of it)
    boundary.py      does the new message start a new task?   (a model call)
    ranking.py       earlier tasks by relevance to the work now (a model call)
                     Each declares what it is told as its own `Params` (model, effort,
                     timeout, its sizes); a policy's config builds them.

    render.py        entries and tasks as text; fitting a task into a budget   (pure)

Background work is not here: a policy starts it through the `jobs` it is given (lighthouse.agents.context.interface.Jobs),
which the context side runs in a worker of its own.

What a policy makes of the tools' results -- which sections, in what words; which tables, what is kept -- is the
policy's (e.g. lighthouse/agents/context/policies/proactive_context_manager/read/sections.py and tables.py). The tools
return tasks, a ranking, a verdict, text.

(lighthouse.agents.context.policies.tools, the toolkit's name until step 22, imported for a plugin until step 22.5b's full
restart; no home's plugin named it.)
"""
