"""The supervisor (DESIGN.md, "Steps 16-21: one repo, the plan", 3.2): core's process that runs every other process of a
home and holds agents' terminals -- supervisor.py, beside this, run as a script by its path (`python -I -S`: never
imported, so neither lighthouse/core/__init__.py nor anything else of core is loaded in it); it imports of Lighthouse only
its standard-library utilities, lighthouse/utils/terminal and lighthouse/utils/processes. Its clients reach it over its
socket: lighthouse/core/clients/supervisor.py."""
