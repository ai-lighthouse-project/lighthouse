"""The link to another machine (DESIGN.md, "Step 23", 5): many connections over one pipe -- whatever gives one: `ssh vm
...`, `docker exec -i ...`, a local process -- each a channel. Standard library alone, and of Lighthouse nothing: these
files are sent to another machine as they are (lighthouse/core/machines' bundle) and run there by any Python 3.9 or newer.

    channels.py  the frames, and the loop both ends run (Mux): channels over the pipe, each with its window, both ways
    link.py      the near end, on the home: a Mux over the pipe to a machine, and the Unix sockets in the home's
                 run/machines/<name>/ whose connections it carries (Listener)
    attach.py    the far end, on the machine (`lighthouse attach --link`, or run as a script): the machine's supervisor
                 started if none runs, and each channel connected to what it names there

Nothing is imported here.
"""
