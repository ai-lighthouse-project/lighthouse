"""Core (DESIGN.md, "Steps 16-21: one repo, the plan", 3.1-3.4): what both layers reach the same way, and what knows
nothing of agents or panels -- the home's layout (home.py), the supervisor (supervisor/: a process of its own, run as a
script by its path, never imported -- this file imports nothing, so none of core is loaded in it) and its clients
(clients/), and, from step 19, the log service."""
