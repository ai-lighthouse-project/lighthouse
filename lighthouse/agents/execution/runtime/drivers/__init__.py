"""The runtime's drivers (DESIGN.md, "The agent layer"): what holds an agent's process for its runner, and how it is
talked to.

    terminal     its harness's own interactive UI in a pseudo-terminal: what it printed, its screen, what is typed in
    headless     its harness run headless: messages on its stdin, its JSON events read off its stdout
"""
