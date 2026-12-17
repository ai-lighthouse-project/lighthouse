"""The executor's backend: `setup(lighthouse)` registers its tools on the `lighthouse` object (connect()'s, or a test's
FakeLighthouse's); run as its manifest says (`python -m executor.backend`), it serves them until the platform closes
the connection -- its commands, the supervisor's processes, running on whatever becomes of it.

    run, output, input, stop, stop_agent, running     commands.py
    read, write, replace, edit, list, stat, remove,   files.py
    move, mkdir
    grep, glob                                        search.py
    port                                              not yet: a port of its machine reached from the home needs the
                                                      machines part (phase 23.4)

Each answers JSON, or a refusal of its kind (Invalid, NotFound, Refused, Gone), which reaches the agent as its call's
error; one made for the executor at another folder (its `at`) is refused before it is run (places.py's `as_asked`). A
path is reached wherever it leads: what an agent may reach is its harness's to check (places.py). An instance opened
with `folders` (`open {folders}`) keeps them among its own, which it never removes or moves. Its folder is made as it
is opened where it is not there (`~` its user's home on its machine)."""
import os
from typing import Callable, Dict, Optional

from lighthouse_app import Refused, connect

from . import commands, files, places, search

TOOLS = ("run", "output", "input", "stop", "stop_agent", "running", "read", "write", "replace", "edit", "list",
         "stat", "remove", "move", "mkdir", "grep", "glob", "port")


def port(here, args: dict, caller) -> dict:
    raise Refused("port: not yet -- a port of this machine reached from the home needs the machines part, which the "
                  "platform has from phase 23.4")


def setup(lighthouse, supervisor: Optional[Callable] = None,
          environment: Optional[Dict[str, str]] = None) -> commands.Commands:
    """The executor's handlers, registered on `lighthouse` -> its commands (`close()` lets go of the supervisor once it is
    done). `supervisor`: what connects to the supervisor its commands run under (a client of it); by default, the one
    that started this process, as its environment says. `environment`: what each command's environment starts from (by
    default this process's own, less what is its alone)."""
    ran = commands.Commands(supervisor or commands.from_environment(), environment)

    @lighthouse.instances.on_open
    def opened(here, args):
        name = os.path.basename((here.instance.folder or "").rstrip("/"))
        folders = [f for f in args.get("folders") or [] if isinstance(f, str)
                   and os.path.isabs(os.path.expanduser(f))]
        own = places.folder_of(here)
        if own and os.path.isabs(own):
            try:
                os.makedirs(own, exist_ok=True)          # (a folder on another machine, opened before anything is there)
            except OSError:
                pass                                     # (its paths refused, saying it is not there: places.py)
        return {"title": name or "Executor", "data": {"folders": folders}}

    handlers = {"run": ran.run, "output": ran.output, "input": ran.input, "stop": ran.stop,
                "stop_agent": ran.stop_agent, "running": ran.running,
                "read": files.read, "write": files.write, "replace": files.replace, "edit": files.edit,
                "list": files.listing,
                "stat": files.stat, "remove": files.remove, "move": files.move, "mkdir": files.mkdir,
                "grep": search.grep, "glob": search.glob, "port": port}
    for name in TOOLS:
        lighthouse.tools.handle(name, _as_asked(handlers[name]))
    return ran


def _as_asked(fn: Callable) -> Callable:
    """`fn`, refused first where its call was made for the executor at another folder (places.py's `as_asked`)."""
    def handler(here, args, caller):
        places.as_asked(here, args if isinstance(args, dict) else {})
        return fn(here, args, caller)
    return handler


def main() -> None:
    lighthouse = connect()
    ran = setup(lighthouse)
    lighthouse.run()
    ran.close()


if __name__ == "__main__":
    main()
