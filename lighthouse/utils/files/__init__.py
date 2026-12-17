"""A tool call's files (DESIGN.md, "Utilities: `lighthouse/utils/`, the plan"):

    shell.py   what a call says it did to files, read from its words alone: the files a shell command reads and
               changes, a codex patch's, a code-mode script's calls. Standard library only
    rules.json the one list of what is left out or marked (rules.py reads it): hidden folders, __pycache__,
               node_modules and ~/Library always; Lighthouse's home, ~/.claude and ~/.codex unless a call says it writes
               the file (the user's choice 2); temporary folders marked

Nothing is imported here.
"""
