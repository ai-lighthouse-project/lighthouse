r"""The contract a context policy builds on, and what it is given: the one public interface of the context side.

A **context policy** decides what context each model call gets. It is plugged in by settings alone: a class named in
`config.toml`'s `[context.policies.<name>]` -- `module:Class` (any importable package) or a file in the home's
`plugins/` folder -- and picked by a group's `policy`; nothing of Lighthouse's code changes. It builds on this package
alone (and, if it likes, the policies' toolkit, lighthouse/agents/context/policies/toolkit/): `Policy` and what a read is
(`Read`, `Context`, `TypeIds`), the group's store (`GathererStore`, also `GroupStore`; `Gatherers`, also `GroupStores`;
`Jobs`), what is stored (`Event`, `EventType`, `Property`, `Row`, `Ref`), how its own messages look (`Format`), the
model it may call (`LLM`) and the token counter (`Tokenizer`); the event types by name, with the standard ones
declared (event_types.py: the catalog's names, EVENT_TYPES, CHANNEL_PROPERTY, ...); and what every agent is told of
the other agents, for its contexts (actor_guide.py: ACTOR_GUIDE, kept under the made item's name GUIDE). Harnesses are
packages of their own (lighthouse/agents/execution/harnesses/); what comes in from the environment, an app's context source
(lighthouse_app's). A change to this interface is a versioned change, said here; names it had are kept as aliases.

Changes. Step 22 (2026-12): the standard event types declared here (event_types.py, from the agent layer's catalog:
before, only the built-in policy had them); GroupStore and GroupStores; `Policy.append` (which nothing ever called:
ag's `home merge` is gone) and `TypeIds.text` (`event_text(row)` says the same) removed; what every agent is told of
the others (actor_guide.py: the agent layer's actor guide, before only in the built-in policy's own guide).

`ContextManager` is the manager's own API (lighthouse/agents/context/manager.py implements it), which no policy implements.
"""

from .context_manager import ContextManager
from .event import Event, EventType, Property
from .format import AG, FORMAT, AgFormat, Format, is_ag
from .llm import LLM
from .policy import Context, Policy, Read, TypeIds
from .store import Jobs, Ref, Row, Gatherers, GathererStore, GroupStore, GroupStores, event_text, property_column
from .tokenizer import Tokenizer

__all__ = ["ContextManager", "Event", "EventType", "Property", "Format", "AgFormat", "FORMAT", "AG", "is_ag", "LLM", "Tokenizer",
           "Policy", "Read", "Context", "TypeIds", "GathererStore", "Gatherers", "GroupStore", "GroupStores", "Jobs", "Row",
           "Ref", "event_text", "property_column"]
