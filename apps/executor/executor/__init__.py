"""The executor (apps/executor/; DESIGN.md, "Step 23", 4): the tools that touch a machine -- commands, files, search --
as an app's tools, run on the machine its backend runs on. An instance is a folder there: its commands run in it,
and a relative path starts from it; a path anywhere else is reached too -- what an agent may reach is its harness's
to check (Claude Code's auto-mode check or its user's prompts, Codex's approvals and sandbox). The agent
layer's translations call its tools in place of a harness's own (phase 23.3); the platform routes them to it (23.4).

    backend.py    setup(lighthouse): its tools registered; `python -m executor.backend`, its program
    commands.py   run, output, input, stop: each command a supervisor process of the backend's own
    files.py      read, write, replace, list, stat, remove, move, mkdir: atomic writes, preconditions by sha256
    search.py     grep, glob: ripgrep where installed, else Python's
    places.py     where a path leads: a relative one from the instance's folder; its own folders, never removed
    records.py    what it records -- file_touched (what each call read and changed), executor.ran (a command, its
                  code, how long) -- and the edit guard asked before a write

Of Lighthouse it imports only the app SDK (lighthouse_app) and the supervisor's client (lighthouse.core.clients.supervisor):
it is to run on machines that carry those alone. Standard library otherwise."""
