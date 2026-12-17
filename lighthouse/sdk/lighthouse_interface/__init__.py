"""lighthouse_interface: the `lighthouse` interface, the contract between Lighthouse and its apps -- nothing that runs an app.
What both sides read: the platform (lighthouse/platform/, in TypeScript, as data) and the library apps are written with
(lighthouse_app, beside this package in lighthouse/sdk/), and any other implementation (the panel kit's generator).

The contract as data is the platform's, lighthouse/platform/protocols/ (its README.md the specification): this package
reads it there in a checkout, and in its own copy, data/, where it is installed (a wheel's build copies it in, and so
do the app environment's wheels and an app's copy on another machine) -- PROTOCOLS, whichever it is:

    definition.json         every call and handler of both tiers -- its sides, parameters and their types, what it
                            answers, the capability it needs, whether a stream answers it, its doc, the version it came
                            in -- and the protocol's version, what each minor added
    capabilities.json       what an app may ask in its manifest's [capabilities], each in the words the user is shown,
                            and which only a first party app may ask
    manifest.schema.json    app.toml's format as JSON Schema: its tables and keys, their types, enums and defaults
    contributions.json      (1.4) Lighthouse's contribution points: each one's target and the facts a `when` there tests

The test vectors (its vectors/): cases any implementation must pass, the Python here among them (tests/test_interface.py)

    capabilities.json       a manifest, a call and its context -> allowed, or refused by which kind of error
    manifest.json           an app.toml -> what it says (its defaults applied), or refused at which key
    wire.json               messages and frames, as they go on the wire and back; links, read and matched
    schedules.json          a schedule and a time -> when it was last due, when next
    contributions.json      a `when` at a point -> whether it holds, or refused; a target -> as given

The Python, standard library only:

    definition      the definition, loaded: CALLS, HANDLERS, SYSTEM, PROTOCOL, ADDED, schema(), system_schema()
    protocol        the connection: JSON lines, raw bytes after them, requests both ways, events, streams
    frames          a stream of {head, data} frames over one HTTP body (Response.stream, the kit's lighthouse.stream)
    errors          LighthouseError and its kinds: Refused (and Busy), NotFound, Gone, Invalid
    events          context_stream, environment_update: what an app tells its agents
    manifest        an app's app.toml, read and checked, as plain data
    capabilities    what an app may call, by its manifest: `check`, which the server and FakeLighthouse both use
    contributions   (1.4) the contribution points; a menu's `when`, read and tested; a command's target, checked
    links           `ag://<app>/<path>` links, an app's [[links]] forms
    schedules       an app's [[schedules]], read, and when each is due
    schema          `python -m lighthouse_interface.schema`: the public contract as JSON Schema

    read_data(name)      a file of the data, parsed; DATA its folder (PROTOCOLS)
    read_vectors(name)   a file of vectors/, parsed; VECTORS its folder"""

import json as _json
import os as _os
from typing import Any as _Any

__version__ = "0.1.0"
_HERE = _os.path.dirname(_os.path.abspath(__file__))
#: Its own copy of the contract as data, where it is installed (module doc).
_COPY = _os.path.join(_HERE, "data")
#: The contract as data, in a checkout: lighthouse/platform/protocols/, this package being lighthouse/sdk/lighthouse_interface.
_CHECKOUT = _os.path.join(_os.path.dirname(_os.path.dirname(_HERE)), "platform", "protocols")
#: The contract as data, as this package reads it: its own copy where it has one, else the checkout's.
PROTOCOLS = _COPY if _os.path.isfile(_os.path.join(_COPY, "definition.json")) else _CHECKOUT
#: The interface as data: what any implementation reads.
DATA = PROTOCOLS
#: The cases any implementation must pass.
VECTORS = _os.path.join(PROTOCOLS, "vectors")


def read_data(name: str) -> _Any:
    """The data's <name> (JSON), parsed."""
    with open(_os.path.join(DATA, name), encoding="utf-8") as fh:
        return _json.load(fh)


def read_vectors(name: str) -> _Any:
    """vectors/<name> (JSON), parsed."""
    with open(_os.path.join(VECTORS, name), encoding="utf-8") as fh:
        return _json.load(fh)
