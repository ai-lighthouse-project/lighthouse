"""`python -m lighthouse_app.generate`: the `lighthouse` object's calls, typed, written from the interface's definition
(lighthouse_interface's data/definition.json, as its definition.py loads it) to calls.py -- a class per part of the
unbound object (`Lighthouse<Part>`: the app's own calls and its registrations) and of the bound one (`Here<Part>`: each
call of an instance), each call a method with its parameters typed, its answer's type, and the definition's doc --
which the library's object is made of, so an editor shows what each call takes. Also system.py, the system tier's
calls (definition.SYSTEM), apart, for Lighthouse's own apps alone. `--check`: exit 1 (saying so) when calls.py or
system.py is not what the definition makes now; tests/test_lighthouse_definition.py checks it too. What is written by hand
-- each part's registrations and the library's own calls -- is parts.py's, which each class subclasses
(`<Side><Part>Own`, when parts.py has one). It lives here, not in the interface, as what it writes is this library's.

Standard library only."""

import os
import sys
from typing import Dict, List, Tuple

from lighthouse_interface import definition

from . import parts

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "calls.py")
OUT_SYSTEM = os.path.join(HERE, "system.py")        # the system tier's, apart: no app but Lighthouse's own sees them
#: The calls of the unbound object: what is the app's, not one instance's (the definition's `unbound`).
UNBOUND = definition.UNBOUND
#: The parts the unbound object has though no call of theirs is the app's own: those it registers handlers on.
TYPES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "object": "Dict[str, Any]",
         "array": "List[Any]", "any": "Any", "bytes": "bytes", "null": "None"}

HEAD = '''"""The `lighthouse` object's calls, typed: GENERATED from the interface's definition by `python -m
lighthouse_app.generate` -- not edited by hand (`--check`, and tests/test_lighthouse_definition.py, fail when it is stale).
Each part a class, each call a method:

    Lighthouse<Part>     the unbound object's part (`lighthouse.<part>`): the app's own calls, and the handlers it registers
                      (parts.py's Lighthouse<Part>Own); an instance's call asked of it raises Invalid
    Here<Part>        the bound object's part (`lighthouse.at(instance).<part>`, `here`): each call of the instance's
    LighthouseParts      the unbound object's parts, as app.py's Lighthouse has them
    HereParts         the bound object's, as app.py's Here has them

A call blocks until it is answered; one answered by a stream returns a Stream. Its failure raises Refused (or Busy),
NotFound, Gone, Invalid, or a LighthouseError of another kind."""

from typing import Any, Dict, List, Optional

from lighthouse_interface.protocol import Stream

from . import parts
'''


SYSTEM_HEAD = '''"""Lighthouse's system tier, typed: GENERATED from the interface's definition (its system tier) by
`python -m lighthouse_app.generate` -- not edited by hand (`--check`, and tests/test_lighthouse_definition.py, fail when it is stale).
What only Lighthouse's own apps -- first party: shipped with it, in its repository's apps/ -- may call: versioned with
Lighthouse itself, no promise kept to any other app, free to change in any commit. Any other app is refused each call,
whatever its manifest asks.

    pane = system.at(here)          # here: lighthouse.at(instance); the calls of that instance
    pane.agents.view(channel)       # a call as the public ones are made: its parameters in order, a Stream for a stream
    system.of(lighthouse).agents.now(channel, group=group)     # bound to no instance: the backend's own

A system call named as a public one (agents.send) is the system tier's when such an app makes it: its own parameters,
its reach. `lighthouse.has(name)` says whether this platform serves one to the app."""

from typing import Any, Dict, List, Optional

from lighthouse_interface.protocol import Stream

from . import parts
'''


def _type(kind: str) -> str:
    return TYPES.get(kind, "Any")


def _class(name: str) -> str:
    return "".join(w.capitalize() for w in name.split("_"))


def _doc(c: definition.Call) -> str:
    said = c.doc or c.name
    if c.capability:
        said += f" (capability `{c.capability}`)"
    return said


def _wrap(text: str, indent: str, width: int = 120) -> List[str]:
    """`text` as docstring lines of at most `width`."""
    words, lines, line = text.split(), [], ""
    for w in words:
        if line and len(indent) + len(line) + 1 + len(w) > width - 6:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}" if line else w
    lines.append(line)
    return [indent + ln for ln in lines]


def _sdk(raw: str) -> str:
    """A parameter's name in the SDK (parts.SDK_NAMES: `agent` for the wire's `channel`)."""
    name = raw.rstrip("?")
    return parts.SDK_NAMES.get(name, name)


def _method(c: definition.Call) -> List[str]:
    what = c.name.split(".", 1)[1]
    params: List[str] = []
    for raw, kind in c.params.items():
        name = _sdk(raw)
        params.append(f"{name}: Optional[{_type(kind)}] = None" if raw.endswith("?") else f"{name}: {_type(kind)}")
    answer = "Stream" if c.stream else _type(c.returns)
    sig = f"    def {what}(self{''.join(', ' + p for p in params)}) -> {answer}:"
    if len(sig) > 120:
        sig = f"    def {what}(\n" + "".join(f"        {p},\n" for p in ["self", *params]) + f"    ) -> {answer}:"
    given = ", ".join(f'"{r.rstrip("?")}": {_sdk(r)}' for r in c.params)
    doc = _wrap(_doc(c), "        ")
    doc[0] = '        """' + doc[0].lstrip()
    doc[-1] += '"""'
    body = f'        return self._call("{c.name}", {{{given}}})'
    if len(body) > 120:
        body = f'        return self._call("{c.name}", {{\n' + "".join(
            f'            "{r.rstrip("?")}": {_sdk(r)},\n' for r in c.params) + "        })"
    named = any(_sdk(r) != r.rstrip("?") for r in c.params)   # (its `channel` too: parts.renamed)
    return [*(["    @parts.renamed"] if named else []), sig, *doc, body]


def _parts() -> Tuple[List[str], List[str]]:
    """The parts of the bound object (each with a call of its own) and of the unbound one (those, and the parts
    parts.py registers handlers on)."""
    bound = sorted({c.name.split(".", 1)[0] for c in definition.CALLS.values() if c.where != definition.PANEL})
    own = sorted({n[len("Lighthouse"):-len("Own")].lower() for n in dir(parts)
                  if n.startswith("Lighthouse") and n.endswith("Own")})
    return bound, sorted(set(bound) | set(own))


def _side(side: str, part: str, calls: List[definition.Call]) -> List[str]:
    cls = f"{side}{_class(part)}"
    base = f"{cls}Own"
    base = f"parts.{base}" if hasattr(parts, base) else "parts.Part"
    out = ["", "", f"class {cls}({base}):", f'    _part = "{part}"']
    for c in calls:
        out += [""] + _method(c)
    return out


def system_text() -> str:
    """system.py as the definition's SYSTEM makes it now."""
    by: Dict[str, List[definition.Call]] = {}
    for c in definition.SYSTEM.values():
        if c.where != definition.PANEL:
            by.setdefault(c.name.split(".", 1)[0], []).append(c)
    lines = SYSTEM_HEAD.rstrip("\n").split("\n")
    for part in sorted(by):
        out = ["", "", f"class System{_class(part)}(parts.Part):", f'    _part = "{part}"']
        for c in by[part]:
            out += [""] + _method(c)
        lines += out
    lines += ["", "", "class System:", '    """The system tier\'s calls of one instance (`at`), part by part."""', ""]
    lines += [f"    {p}: System{_class(p)}" for p in sorted(by)]
    lines += ["", "    def __init__(self, session: Any, instance: Any) -> None:"]
    lines += [f"        self.{p} = System{_class(p)}(session, instance)" for p in sorted(by)]
    lines += ["", "", "def at(here: Any) -> System:",
              '    """The system tier\'s calls of `here`\'s instance (here: lighthouse.at(instance))."""',
              "    return System(here._session, here.instance)", "", "",
              "def of(lighthouse: Any) -> System:",
              '    """The system tier\'s calls bound to no instance -- the backend\'s own, as an app whose panels are bound to',
              "    none makes them (Chat's: every agent's pane), each naming its agent's group (`group`).\"\"\"",
              "    return System(lighthouse._session, None)", ""]
    return "\n".join(lines)


def module_text() -> str:
    """calls.py as the definition makes it now."""
    bound, unbound = _parts()
    by: Dict[str, List[definition.Call]] = {}
    for c in definition.CALLS.values():
        if c.where != definition.PANEL:
            by.setdefault(c.name.split(".", 1)[0], []).append(c)
    lines = HEAD.rstrip("\n").split("\n")
    for part in unbound:
        lines += _side("Lighthouse", part, [c for c in by.get(part, []) if c.name in UNBOUND])
    for part in bound:
        lines += _side("Here", part, by[part])
    for side, names in (("Lighthouse", unbound), ("Here", bound)):
        lines += ["", "", f"class {side}Parts:",
                  f'    """The {"unbound" if side == "Lighthouse" else "bound"} object\'s parts, made for its session '
                  f'(and instance)."""', ""]
        lines += [f"    {p}: {side}{_class(p)}" for p in names]
        lines += ["", "    def _make_parts(self, session: Any, instance: Any = None) -> None:"]
        lines += [f"        self.{p} = {side}{_class(p)}(session, instance)" for p in names]
    lines += ["", "", "#: The calls of the unbound object: the app's own, not one instance's.",
              "UNBOUND = (" + ", ".join(f'"{n}"' for n in UNBOUND) + ")", ""]
    return "\n".join(lines)


def main(argv: List[str]) -> int:
    made = [(OUT, module_text()), (OUT_SYSTEM, system_text())]
    if "--check" in argv:
        stale = 0
        for out, text in made:
            try:
                with open(out, encoding="utf-8") as fh:
                    there = fh.read()
            except OSError:
                there = ""
            if there != text:
                print(f"{out} is not what lighthouse_app's definition makes: run `python -m lighthouse_app.generate`",
                      file=sys.stderr)
                stale = 1
        return stale
    for out, text in made:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
