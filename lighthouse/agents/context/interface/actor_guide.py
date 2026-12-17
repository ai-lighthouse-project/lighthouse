"""What every agent is told of the other agents, for a policy to put in its contexts: the agent layer's actor guide
(lighthouse/agents/model/actor_guide.py), re-exported -- the other actors of the agent's group and `lighthouse actors`,
coordinator agents, what to do when its work conflicts with another's, and how to take a coordinator agent's message.
A policy that leaves it out leaves its agents knowing nothing of the others.

    ACTOR_GUIDE   the text, the same for every agent (a coordinator agent is told its own instructions besides, by
                  its harness, whatever the policy); no placeholders
    GUIDE         the name of the made item a context's guide is kept under (`gatherer_guide`, the group's name
                  before step 21, as stored): what the platform's History view shows as the guide

The built-in policy's guide is its own words on the context it builds, then this (its prompts.py: GROUP_GUIDE), the
first item after the harness's own set-up. A policy of one's own puts it where it likes, as an `ag` message:

    from lighthouse.agents.context.interface.actor_guide import ACTOR_GUIDE, GUIDE

    guide = self.format.make_section(ACTOR_GUIDE, GUIDE)
    made = store.make_item(guide, self.tokenizer, properties={"channel": channel}, name=GUIDE)   # one made item
    items.insert(0, guide)
    refs.insert(0, Ref(made_id=made))
"""

from lighthouse.agents.model.actor_guide import ACTOR_GUIDE

#: The made item's name a context's guide is kept under (the read log's, the History view's "Gatherer guide").
GUIDE = "gatherer_guide"

__all__ = ["ACTOR_GUIDE", "GUIDE"]
