"""Terminals (DESIGN.md, "Utilities: `lighthouse/utils/`, the plan"). Standard library only: the supervisor imports it (a
change here is the supervisor's, live only at a full restart, which ends every agent).

    screen.py  a terminal's screen as what a program printed to it leaves it (Screen): an xterm's cursor moves, scroll
               regions, the alternate screen, wide characters
    ptys.py    a process started in a pseudo-terminal sized before it runs, the terminal resized and its size read, its
               output kept (Pty). (Not "pty.py": a module by the standard library's name beside one that imports it
               would be imported in its place wherever this folder is first on sys.path.)

Nothing is imported here.
"""
