"""KNOWLEDGE (DESIGN.md, "Step 22: the agent layer by its parts"): what is known of agents, all of it derived from the
log -- delete its caches (agents.db's saved agent states and home index) and nothing is lost. It changes nothing: the
agent service's handlers read through it (protocols/knowledge.py's Knowledge: part.py's KNOWN), and AgentAPI's reads
are its functions; general facts only -- turns and bubbles, the History view's layout, avatars and folders are the
apps' and the platform's. It imports of the other parts nothing (tests/test_layers.py, but the exceptions named there):
what it reads of the agents started here it is handed (protocols/execution.py's Started), and the facts only execution
has the agent service puts beside its own.

    agents/    who exists: every agent started here (its session) or seen in the log, the home at once and an agent
               read alone (home.py: home_index.py keeps each database's agents up to date from where it last read;
               records.py types an agent's record as the read fills it), what an agent's records say beside the
               reducer (agent_records.py), the home's reads of the log (home_reads.py), where each agent of the home
               is (placement.py; which group each app instance sits in is the platform's, since step 22.4c)
    state/     the reducer and its follower: each agent's status now, the feed of its changes (status.py), what it
               asks the user
    history/   an agent's events a page at a time and a group's, a call's parts, its files and images, the read log
               (reads.py) and the tasks (tasks.py: both read by the context side's own SQL until 22.6 asks the context
               service), the files a shell call says it changes (calls.py's `writes`: what tells Chat's backend a
               script that writes files -- the kind of work each call does is Chat's, since step 22.4c), what a
               call did to files (call_files.py: what the call says, step 39), what the context sources are handed (watched.py: context/sources/' in 22.6)
    feed       the agent layer's own change feed: the hub every change is rung on -- counted, told to what knowledge
               keeps of it and to the state follower -- and what rings it (the log service's feed, the context
               service's, a check of the files); the page's streams wait on the platform's hub, which these changes
               ring through AgentAPI's `rings` (since step 22.4c the only one with streams)
    part       the part as the agent service holds it (KNOWN)

Each function takes what it reads of the other parts (the agents started here, the state follower, a read's `given`)
as arguments: knowledge keeps none of theirs.
"""
