"""The stub harness: in every harness's place where LIGHTHOUSE_STUB_HARNESS is set -- the tests, the homes the browser
tests and an app's tests serve (lighthouse/testing), a dry run of the platform on a copy of a real home -- so that
nothing real is started or resumed there: no Claude Code, codex or agy, no hook server, no probe of one, no session
claimed. A copy of a home holds live state (actors, watches, terminals saved) and a harness keeps its sessions outside
the home (~/.claude, ~/.codex): a real harness started on a copy would resume the real sessions.

    LIGHTHOUSE_STUB_HARNESS=1            every harness's launch runs the stand-in (stand_in.py, beside this)
    LIGHTHOUSE_STUB_HARNESS="<command>"  ... runs that command instead: a test's own stand-in
    a home marked as a copy           the stand-in, whatever the variable says ("0" among it): the home-level switch
                                      (lighthouse/core/home.py's COPY_MARK, copy.json in Lighthouse's home), which the
                                      supervisor and the agent service honour too

The stub stands in for a harness (`standing_in`): it is that harness for everything but its launch -- its facts, its
screen, its box, its records -- so what the runtime reads of it reads as that harness's; its launch, the one launch
path's (launching.py) last step, runs the stand-in with the run the harness would have been given, as `ag` would have
been given it:

    <stand-in> --gatherer <group> [--channel <channel>] <harness> <its arguments>

in the run's environment (the agent's: LIGHTHOUSE_HOME, the actor and platform it is), nothing more. The stand-in says what it
was given ($LIGHTHOUSE_STUB_LOG), and behaves as a harness enough for the platform: in a terminal its message box drawn
as its harness's, what is typed echoed; headless, each message on its input answered (stand_in.py)."""

import os
import shlex
import sys
from typing import Any, Dict, List

from lighthouse.core import home as homes

from ..base import Harness
from ..launching import Launch, Run

VARIABLE = "LIGHTHOUSE_STUB_HARNESS"
STAND_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stand_in.py")


def copied() -> bool:
    """Whether the home this process runs agents of (LIGHTHOUSE_HOME, or the one LIGHTHOUSE_HOME is in) is marked as a copy."""
    return homes.is_copy(homes.lighthouse_home())


def on() -> bool:
    """Whether the stub stands in for every harness: VARIABLE set, to anything but "" or "0" -- or the home a copy."""
    return os.environ.get(VARIABLE, "").strip() not in ("", "0") or copied()


def command() -> List[str]:
    """What runs in a harness's place: VARIABLE's command, or the stand-in, on this Python, for "1" (and in a copied
    home, for none)."""
    given = os.environ.get(VARIABLE, "").strip()
    if given in ("", "0", "1", "on", "true"):
        return [sys.executable, "-I", "-S", STAND_IN]       # standard library only: no site to load
    return shlex.split(given)


class StubLauncher:
    """What the stub changes of a harness's class (DESIGN.md, "Step 20c": the stub a swapped launcher): its launch, and
    what it would keep running (nothing: no calls, no hook server). Made the first base of a class of the harness's own
    by `standing_in`."""
    stand_in = True
    hook = None

    def launch(self, run: Run, settings: Dict[str, Any], home: str) -> Launch:
        argv = [*command(), "--group", run.group or ".", *(["--channel", run.channel] if run.channel else []),
                self.name, *run.args]
        return Launch(argv, dict(run.env), [f"the stub stands in for {self.label or self.name} ({VARIABLE})"])

    def describe(self, settings: Dict[str, Any], env: Dict[str, str]) -> List[str]:
        return [f"stub: {' '.join(command())} stands in for it ({VARIABLE})"]

    def status(self, settings: Dict[str, Any], home: str) -> List[str]:
        return []

    def stop(self, settings: Dict[str, Any], home: str) -> List[str]:
        return []

    def serving(self, settings: Dict[str, Any], home: str) -> List[str]:
        return []


_MADE: Dict[type, type] = {}


def standing_in(h: Harness) -> Harness:
    """The stub standing in for `h`: `h`'s class, its launch the stub's."""
    cls = type(h)
    if cls not in _MADE:
        _MADE[cls] = type(f"Stub{cls.__name__}", (StubLauncher, cls), {"__module__": cls.__module__})
    stub = _MADE[cls].__new__(_MADE[cls])
    stub.__dict__.update(h.__dict__)
    return stub
