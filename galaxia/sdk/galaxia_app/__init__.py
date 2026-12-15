"""galaxia_app: what a Lighthouse app is written with (the SDK). An app runs in its own process and talks to Lighthouse only
through this library, over its stdin and stdout; its panel through the panel kit. Both carry the calls the interface
defines once -- galaxia_interface (beside this package; its data the platform's, galaxia/platform/protocols/): the
definition as data, the wire protocol, the manifest's format, the capability rules, the formats -- which this library
is built on and the platform reads too.

    app             the `galaxia` object (Lighthouse, Here), its handlers, `connect`
    calls           the object's calls, typed: a class per part, generated from the definition (generate.py)
    system          the system tier's calls, typed apart: Lighthouse's own apps' alone (generate.py)
    parts           what each part builds on: its registrations, and the library's own calls (agents.tell, events.on)
    testing         FakeGalaxia: an app run against an in-memory Lighthouse, recording what it did
    conformance     `python -m galaxia_app.conformance -- <the app's command>`: an app checked against the protocol
    environment     an app's own Python environment, as Lighthouse installs the app: `python -m galaxia_app.environment
                    make FOLDER` (the TypeScript platform's installer runs it; the Python one calls it)

And, moved to galaxia_interface and re-exported here under their old names (galaxia_app.manifest is
galaxia_interface.manifest): definition, protocol, frames, errors, events, manifest, capabilities, links, schedules.

Standard library only: an app installs this package and nothing of the platform. Everything an app uses is importable
from here. An app's backend is a plain program:

    from galaxia_app import Invalid, Response, connect

    def setup(galaxia):
        @galaxia.tools.handle("add")
        def add(here, args, caller):
            return "kept"

        @galaxia.requests.get("count")
        def count(here, query):
            return {"notes": 0}

    if __name__ == "__main__":
        galaxia = connect()
        setup(galaxia)
        galaxia.run()

Imported in a process the platform started (NAME_ENV in its environment), it takes the protocol's stdin and stdout at
once: a print, from then on, lands in the app's log; and a test harness's clock is held from then on too (CLOCK_ENV)."""

import os as _os
import sys as _sys


def _interface_beside() -> None:
    """In a checkout of Lighthouse this package is galaxia/sdk/galaxia_app, and the interface it is written against is
    galaxia/sdk/galaxia_interface, beside it: their folder, sdk/, put first on sys.path, so `galaxia_interface` is this
    checkout's copy, whatever else is installed -- as galaxia's __init__ does for both, and as an app's process on
    Lighthouse's Python needs, given this folder alone on its PYTHONPATH. Installed (a wheel, an app's own environment)
    the two are packages side by side in site-packages, and nothing is done."""
    sdk = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if _os.path.basename(sdk) != "sdk" or not _os.path.isfile(_os.path.join(sdk, "galaxia_interface", "__init__.py")):
        return
    had = _sys.modules.get("galaxia_interface")
    where = _os.path.dirname(_os.path.abspath(getattr(had, "__file__", "") or ""))
    if had is not None and where != _os.path.join(sdk, "galaxia_interface"):
        raise ImportError(f"galaxia_interface was imported from {where} before galaxia_app from {sdk}: put {sdk} "
                          f"first on PYTHONPATH, so that the interface is the one this galaxia_app is written against")
    if sdk in _sys.path:
        _sys.path.remove(sdk)
    _sys.path.insert(0, sdk)


_interface_beside()

from galaxia_interface.errors import Busy, GalaxiaError, Gone, Invalid, NotFound, Refused  # noqa: E402,F401
from galaxia_interface.events import context_stream, environment_update  # noqa: E402,F401
from galaxia_interface.protocol import VERSION as PROTOCOL_VERSION, Stream  # noqa: E402,F401

from .app import (LIBRARY, NAME_ENV, REGISTERED, UNBOUND, Caller, Galaxia, Here, Instance,  # noqa: E402,F401
                  Link, Request, Response, ToolResult, __version__, connect, held_clock, take_stdio)
from .parts import Follower  # noqa: E402,F401

#: (RENAME.md, stage C1) by their names since the rename to Lighthouse: the same
Lighthouse, LighthouseError = Galaxia, GalaxiaError

if _os.environ.get(NAME_ENV):          # a process the platform started: the protocol's stdin and stdout taken now,
    take_stdio()                         # before anything is printed (app.py's take_stdio), and a test harness's clock
    held_clock()                         # held before the app's modules take time.time (held_clock)

__all__ = ["Galaxia", "Here", "Instance", "Caller", "ToolResult", "Request", "Response", "Link", "Stream", "Follower",
           "GalaxiaError", "Lighthouse", "LighthouseError", "Refused", "Busy", "NotFound", "Gone", "Invalid", "context_stream", "environment_update",
           "connect", "PROTOCOL_VERSION", "LIBRARY", "REGISTERED", "UNBOUND", "__version__"]
