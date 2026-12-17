"""THE AGENT SERVICE (DESIGN.md, "Step 22: the agent layer by its parts"; "As built (22.4a)"): its process, and the
handlers of agent_api.json by area -- the one part that holds the others, handed them as it starts (process.py's
`build`), and reaches each through its interface (protocols/execution.py, organization.py, knowledge.py).

    process     `python -m lighthouse.agents.service` (__main__.py): the agent service's process -- its socket, its
                connections, its calls back to the application -- and the wiring: `build`, `start_watching`,
                `shutdown`, the one place the agent layer's parts are made and handed to one another
    callers     who calls it -- the platform, or an agent (its `lighthouse actors`) -- and as whom a call is answered
    client      the platform's client of it: found, started, reached over its socket (or, in-process, built here)
    files       where a home's agent service is (its socket, lock, pid file, log), whether it runs, `stop`
    handlers/   AgentAPI's calls in this process (LocalAgentAPI), one module per area; parts.py what they reach the
                parts by (AgentParts: execution, organization, knowledge, and what the service made of them)
    actors      what agents do to one another (`lighthouse actors send | new | when | watches | unwatch`: Coordination)
    listing     what `lighthouse actors list | coordinators | show | who` read; how an agent is shown to another
    watches     the watches (`lighthouse actors when`): their table in agents.db and their telling
    messages    the envelope a message between agents goes in, and a watch's news, and who each is from (its Sender)
    guide       what a coordinator agent is told on every run: coordinator.md, filled with its scope's words
    terminal    an agent's terminal output after a byte, through execution
    environment what ties a process to an agent, to leave out
    where       Lighthouse's home, which the agent layer keeps to in this process

Nothing is imported here: `python -m lighthouse.agents.service` loads its process, the platform its `client`.
"""
