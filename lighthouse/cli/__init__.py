"""`lighthouse`: Lighthouse's one command (DESIGN.md, "Steps 16-21", 3.9) -- the platform, its clients, the settings,
and a harness's agent attached to your terminal. Every command is on one home: the one `--home DIR` names, given
first, else LIGHTHOUSE_HOME, else ~/.lighthouse.

    lighthouse [start] [browser | desktop] [--port N] [--no-open]
                                           the platform: its supervisor, and through it the log service, the agent
                                           service, the context and hook servers and the web server; then its page
                                           opened in your browser (the default) or in the desktop app
    lighthouse stop [--all]                the web server stopped (--all: everything, every agent)
    lighthouse restart [--log] [--db-watch] [--machines] [--agents] [--context] [--hooks] [--web]
                                           what is named started again on the code now on disk, the rest left running
    lighthouse status                      what runs (an instance's server too)
    lighthouse server start | run | stop | status [--folder F]
                                           a split home's server: the folder holding its data (by default the home's
                                           data folder: data.json), run by a supervisor of its own with the log service
                                           and db-watch alone (server.py); the home, its instance, runs the rest
    lighthouse update [--plan] [--force] [--yes]
                                           Lighthouse onto its repository's newer commits: what changes, what restarts
                                           and what that closes said first; the tests they can affect run, then the
                                           update, on its own (update.py; Settings' Update does the same)
    lighthouse migrate-galaxia [--dry-run] [--user DIR]
                                           once, with nothing of Lighthouse's running: this machine's Lighthouse folders
                                           from before the rename moved to their names now, what they hold said as now
                                           (migrate_galaxia.py; every machine of one Lighthouse, in the same stop)
    lighthouse home                        the home
    lighthouse claude | codex | antigravity | pi | opencode [--group NAME] [--channel ID] [what to ask]
                                           an agent of that harness started by the agent service (in the group named,
                                           else [start] group's) and attached to this terminal: what you type goes to
                                           it, what it prints comes here; closing the terminal detaches, the agent
                                           goes on (the Sidebar, Chat)
    lighthouse attach <agent>              this terminal attached to an agent that runs
    lighthouse machines [list] | add NAME [--home DIR] REACH... | remove NAME | watch
                                           the machines other than this one, each a supervisor reached through a link
                                           (REACH: the command that runs a Python 3 there, as ssh vm python3)
    lighthouse client [list] | connect SERVER [--as NAME] [--home DIR] REACH... | stop SERVER
                                           this machine a client of the Lighthouse home on SERVER (no home here): what it
                                           places here runs here, its page shown here (lighthouse/cli/client.py)
    lighthouse relay [PAGE] [--no-move]    a Lighthouse on another machine opened here with only its page's port
                                           forwarded (PAGE: http://localhost:4200): each app's port listened on here,
                                           passed through the page's (lighthouse/cli/relay.py); where Lighthouse isn't
                                           installed here, `curl -s PAGE/relay.py | python3 -` does the same
    lighthouse attach --link [--home DIR]  a link's far end on this machine, on standard input and output (what
                                           another machine's home reaches this one by: lighthouse/core/link)
    lighthouse agents ...                  from an agent's shell or yours: the other agents, and how to message them
                                           and the coordinators over you (lighthouse agents --help)
    lighthouse apps | tasks | groups ...   the apps and their tools, the tasks, the groups (each its --help)
    lighthouse config                      the settings: config.toml's [start] and [harnesses]
    lighthouse config list | groups | show <group> | new <group> [--policy P] | model [NAME]
                                           the policies there are, the groups, a group's settings, a new group, the
                                           context model

Every setting is in <home>/config.toml: the context manager's -- the policy a new group gets, the model the policies
call, your own policies -- [context] and [context.model]; a new group's context sources, [groups]; how a harness
starts, [start] and [harnesses.<name>] (a built-in harness's class found by its name -- claude, codex, antigravity,
pi, opencode: lighthouse/agents/execution/harnesses/<folder>/ -- one of your own named by its `class`, "file.py:Class"
relative to the home); how agents run, [agents]. Each group's own: groups/<name>.toml. Where LIGHTHOUSE_STUB_HARNESS
is set, the stub stands in for every harness (lighthouse/agents/execution/harnesses/stub/): nothing real runs.
"""
