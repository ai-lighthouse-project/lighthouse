"""Lighthouse's plain libraries: code of no layer, that any layer may use (DESIGN.md, "Utilities: `lighthouse/utils/`, the
plan"). A utility imports nothing of Lighthouse but other utilities, and knows nothing of agents, apps, the home or the log:
the standard library, and the third-party packages it declares (pyproject.toml's dependencies). Core, the agent layer,
the platform and ag may import one. A module comes here when it is general AND used by more than one part.

    files/       a tool call's files: what a shell command reads and changes (shell.py), what a call's records say of
                 them (readings.py), who changed which lately (who.py), what is left out or marked (rules.json)
    terminal/    a terminal's screen read back (screen.py); a process in a pseudo-terminal, sized, resized, its output
                 kept (ptys.py). Standard library only: the supervisor imports it
    processes/   whether a pid runs, a process group ended, on Windows who has a file open and when a process started
                 (the package); whether a process is still the one recorded (recorded.py); which local process sent a
                 TCP request (peer.py). Standard library only: the supervisor may import it
    logstamp.py  each line a process writes to its log stamped with the time
    run_token.py a run's token (step 32.2b): minted, kept only as its hash, carried by a request (a bearer header, else
                 the URL's query), and put out of sight in a line that is logged
    imports.py   what a "module:attr" string names, imported (a class or a factory a setting names: the one loader of
                 every layer), and a callable called with as many of the given arguments as it takes

Nothing is imported here: `import lighthouse.utils.terminal.ptys` loads that module and the standard library alone.
"""
