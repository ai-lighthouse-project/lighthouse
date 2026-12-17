"""Machines, in core (DESIGN.md, "Step 23", 5): every machine runs the same supervisor; to anything above core a machine
is a supervisor's socket -- run/supervisor.sock for the home, run/machines/<name>/supervisor.sock for another, reached
through its link (lighthouse/core/link). Standard library, lighthouse.core and lighthouse.utils alone.

    store.py      the list, <home>/machines.json (0600): each {name, reach, home}; the home itself, `local`, never listed
    service.py    the machines service (core's, on rpc: machines.json, its client machines_client.py): add, remove,
                  list, state, watch; a link kept up to each machine, tried again with backoff; who may do what there
                  (the home's supervisor's `whois`, then hello `as` that client there)
    bundle.py     what a machine is sent: the loader (loader.py, run there from one line), then the bundle -- the
                  supervisor, its terminal library, the link's far end -- so a machine needs only Python 3
    jobs.py       machines added and removed by kind, as jobs of steps (step 25): a server over SSH, a gcloud VM, a
                  container, any command; Python checked, a folder copied in (asking first where one is there)
    kinds.py      how each kind is reached: its reach and its transport
    runner.py     commands run from the home (ssh, gcloud, docker, as its user's own); a machine's Python tested
    copying.py    a folder copied onto a machine: git's files, else all, a tar streamed over the transport
    made.py       what it made for each machine it added by kind, <home>/machines_made.json: the only things removed
    servers.py    a Lighthouse home started on a machine (step 27), joined (32.1), this machine lent to it (27.3)
    remote.py     (step 45, R4) a server's Lighthouse instances on other machines, made, removed and updated from it: their
                  code, their homes (a copy's data folder), its machines.json's links and copies.json's copies

Nothing is imported here.
"""
