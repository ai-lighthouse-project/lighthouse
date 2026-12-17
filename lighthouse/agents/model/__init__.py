"""The agent layer's model (DESIGN.md, "Step 19b", "Step 20c": the domain): the typed records its parts pass one another
-- no I/O, the standard library alone; every part of the agent layer imports it, and it imports none of them
(tests/test_layers.py). What AgentAPI takes and answers is the wire's (lighthouse/agents/protocols/agent_api.py, generated
from its data), which the view and api/local map these to and from. A module per concept:

    agent          an agent (Agent, its Role -- COORDINATOR -- its RunPhase, AgentId, GroupId, HarnessName,
                   Driver, the variables its environment names it by) and the default harness (DEFAULT_HARNESS)
    group          a group, and an agent's group of one (ALONE, `alone`, `of_one`)
    scope          a coordinator's scope (Scope, Covering)
    watch          what an agent asked to be told of another (Watch)
    event          a log row as read (Event), and one to insert (NewEvent)
    ask            what an agent asks that an answer from the page answers (Asked), and the answer (Choice)
    job            a model job: the group's context model asked of a prompt in the background (Job)
    records        what an agent's records say beside the reducer, as the store reads them (Reply, HungUp, TakenBack,
                   NewestRead, Typed)
    event_types    every event type and property the agent layer writes or reads
    type_declaration  how an event type is declared: its Propertys and the EventType (the policy interface's)
    standard_types the standard event types, declared: the eight a policy registers to take what the adaptors and
                   the context sources emit (EVENT_TYPES), and the channel, cwd and source properties they carry
    state          an agent's state: StatusCode, Ask, Failing, BackgroundTask, ContextSize, and the reducer's AgentState
                   with its Memory; what a state says (SAYS) and a change of it (StateChanged)
    status         the home's words for a status (the page's)
    actor_guide    what every agent is told of the other agents (ACTOR_GUIDE): the text every policy puts in its
                   contexts, through the context interface
    ports          the platform's interfaces: its side (Application, App, AppInstance, the changes of groups) and the
                   launch contributions' provider (ContributionsProvider, Contributions, ToolServer, Hook, PollerSpec,
                   EDIT)
    errors         AgentAPI's errors (NotFound, Refused, Gone, Invalid)
    roles          a role as AgentAPI says it
    plain          values as JSON takes them, and back (Base, plain, typed)
"""
