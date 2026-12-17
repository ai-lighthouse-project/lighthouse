"""The lighthouse app's backend: `setup(lighthouse)` registers its tools on the `lighthouse` object (connect()'s, or a test's
fake); run as its manifest says (`python -m agent_tools.backend`), it serves them until the platform closes the
connection.

    apps_list, apps_help, apps_mine, apps_call, platform_ls     the apps themselves, and the list (tools.py)
    agents_folders, agents_save, agents_unsave, agents_move,    `lighthouse agents`' list operations, as the command asks
    agents_folder, agents_alone                                 them (tools.py's LIST_OPS)
    agents_send, _new, _close, _wait, _list, _show, _who,       (37.3b) what agents ask of one another (coordination.py),
    _coordinators, _apps, _when, _watches, _unwatch             its watches and subagents kept and looked at (keeper.py)

Each asks the platform for the agent whose call it answers, by the call's id (caller.call): what it may use, reach and
file is the platform's to say, never this app's. A refusal of the platform's is the call's error, in its words."""
import os
import threading
from typing import Optional

from lighthouse_app import connect, system

from . import coordination, tools
from .keeper import Keeper
from .store import FILE, Store


def setup(lighthouse, keeper: Optional[Keeper] = None) -> Keeper:
    """The tools' handlers, registered on `lighthouse`; (37.3b) the keeper of its watches and subagents -> it."""
    if keeper is None:
        keeper = Keeper(system.of(lighthouse), Store(os.path.join(lighthouse.data.folder(), FILE)))
    for name, answer in {**tools.HANDLERS, **coordination.handlers(keeper)}.items():
        lighthouse.tools.handle(name, _bound(answer))
    return keeper


def start(keeper: Keeper) -> threading.Event:
    """What it keeps read back, the agent layer's taken over, and its look running (a thread of its own) -> the event
    that stops it."""
    keeper.read()
    try:
        keeper.handover()
    except Exception:  # noqa: BLE001 - taken over at a later look
        pass
    stopped = threading.Event()
    threading.Thread(target=keeper.run, args=(stopped,), name="lighthouse-keeper", daemon=True).start()
    return stopped


def _bound(answer):
    def handle(here, args, caller):
        return answer(system.at(here), dict(args or {}), caller)
    return handle


def main() -> None:
    lighthouse = connect()
    keeper = setup(lighthouse)
    stopped = start(keeper)
    try:
        lighthouse.run()
    finally:
        stopped.set()


if __name__ == "__main__":
    main()
