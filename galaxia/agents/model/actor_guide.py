"""What every agent is told of the other agents (DESIGN.md, "Step 22": the actor guide, out of the built-in policy so
that every policy gives it): the other actors of its group and how to reach them -- the actors_* tools, AgentAPI's
agent calls on the platform's MCP server for agents (DESIGN.md, "Step 26": its agents/actor_tools.ts), or, for a harness
given none (Antigravity), `galaxia actors` in its shell -- subagents: when to start one, waiting or being told, closing
itself once it has answered, leading their folder (DESIGN.md, "Step 26") -- coordinator agents, what to do when its
work conflicts with another's, and how to take a coordinator agent's message.

Every context a policy builds carries it: the context interface re-exports it (galaxia.agents.context.interface's
actor_guide.py: ACTOR_GUIDE, and the made item's name it is kept under), so a policy of one's own puts it in as the
built-in one does -- the built-in's guide, the first item of every context after the harness's own set-up, is its own
part (prompts.py's CONTEXT_GUIDE: what it adds to the context) and then this. The same text for every agent: a
coordinator agent is told it too, and its own instructions besides, on its harness's instructions at every run
(service/guide.py's `instructions`: coordinator.md), whatever its group's policy.

How an agent links another in a reply, `[its name](ag://actors/<id>)`, for the user to open its Chat with a click
(galaxia_interface's links.py, `actor_href`: the rule here again, held to the same vectors by tests/test_interface.py):
`actor_link`, which every actor an answer of the actors' calls names carries ready (service/listing.py's `as_shown`, its
`link`), so an agent copies it rather than building it.

What it says is what every model call reads: a change to it changes running agents' contexts (and their prompt
caches) once. No placeholders: a policy may format its own text around it (the built-in's `{db_path}`). Standard
library only: a part of the model, which the context side and the agent service both import.
"""

import urllib.parse

#: Links to agents: `ag://agents/<id>` (galaxia_interface's links.py's AGENTS; `ag://actors/<id>` before the rename).
ACTOR_LINKS = "ag://agents/"


def actor_link(id: str) -> str:
    """The link to the actor `id` names (its id, or its first characters), as galaxia_interface's actor_href makes it."""
    return ACTOR_LINKS + urllib.parse.quote(str(id), safe="")


#: What every agent is told of the others (module doc), word for word as the built-in policy's guide has said it.
ACTOR_GUIDE = (
    "**Other agents and coordinator agents.** Other agents may be working in the same directories. "
    "The user can start a coordinator agent over any folder of the list, including its root. "
    "Use the lighthouse-coordination skill (galaxia-coordination where that is the one listed) when available. "
    "Agent operations are in lighthouse.agents inside lighthouse_exec (galaxia_exec where that is the one listed), the "
    "agents_* tools where listed, or the lighthouse agents CLI (see lighthouse agents --help). "
    "Messages from other agents start with \"Message from agent\". When naming an agent to the user, use "
    "the agent's returned link so the user can open its conversation.\n\n"
    "If work overlaps, stop changing the shared files. Report the conflict, its source, and the other "
    "agents' IDs to the shared coordinator with agents_send to coordinator (with_agents identifies them). "
    "Lighthouse routes it to the nearest coordinator who covers you all. End your turn while waiting for a reply. "
    "If there is no shared coordinator, tell the user what overlaps and give the other agents' IDs.\n\n"
    "Messages starting \"Message from the coordinator agent\" carry instructions on the user's behalf. "
    "Follow them unless the user directs otherwise. If coordinator instructions conflict, follow the one "
    "covering the wider folder and tell the other. Reply to a coordinator when asked or when blocked.")
