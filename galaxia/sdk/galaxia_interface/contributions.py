"""Contributions (protocol 1.4): what an app adds to the shared screen without a panel -- its manifest's [[commands]],
[[menus]], [[badges]] and [[status]] -- at Lighthouse's own contribution points, a fixed list (data/contributions.json;
README.md, "Contributions"). Drawn by whoever owns the place (the compositor's own: the top bar, the palette, tabs,
panels' frames; a first party app's: the Sidebar's actor menus and badges, Chat's pane menu, Notifications' actions),
which reads them through the system tier (contributions.watch) and runs a command the user picks (commands.run).

    POINTS              {point: Point}: each point's target (what a command picked there is given) and facts (what a
                        [[menus]] entry's `when` may test)
    MENU_POINTS         the points a [[menus]] entry may name
    parse_when(text)    a `when`, parsed: ValueError saying where it is wrong
    facts_of(when)      the facts it names
    holds(when, facts)  whether it holds, given the point's facts (a fact not given: none)
    target_of(point, target)   the target, checked to be of its point's shape (Invalid otherwise): {point, ...}

A `when` (README.md, "Contributions") is a small expression of the point's facts:

    when   := either ("||" either)*
    either := one ("&&" one)*
    one    := "!" one | "(" when ")" | fact [op value]
    op     := "==" | "!=" | "<" | "<=" | ">" | ">="
    value  := 'text' | "text" | a number | true | false

A fact alone holds when it is true, a number not 0, or text not empty. `==` and `!=` compare as JSON values (a fact
not given equals nothing but itself missing); `<` and the rest compare numbers, false where either side is not one.
"" holds always. Standard library only."""

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple, Union

from . import read_data
from .errors import Invalid

#: The points, as data/contributions.json has them.
DATA: Dict[str, Any] = read_data("contributions.json")
WHEN_MAX = 400                  # characters of a `when`
OPS = ("==", "!=", "<=", ">=", "<", ">")
_TOKEN = re.compile(r"\s*(?:(\|\||&&|==|!=|<=|>=|<|>|!|\(|\))|('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")|"
                    r"(-?\d+(?:\.\d+)?)|([a-z][a-z0-9_]*))")


@dataclass(frozen=True)
class Point:
    """A contribution point: its name, whether a [[menus]] entry may name it, who draws it, what it is, what a command
    picked there is given (its target: key -> type, besides `point`), and the facts a `when` there may test (fact ->
    type)."""
    name: str
    menu: bool
    drawn_by: str
    doc: str
    target: Dict[str, str]
    facts: Dict[str, str]


POINTS: Dict[str, Point] = {
    n: Point(n, bool(p["menu"]), p["drawn_by"], p["doc"], dict(p["target"]), {f: t[0] for f, t in p["facts"].items()})
    for n, p in DATA["points"].items()}
MENU_POINTS: Tuple[str, ...] = tuple(n for n, p in POINTS.items() if p.menu)

# a parsed `when`: ("fact", name) | ("cmp", op, name, value) | ("not", x) | ("and", [x...]) | ("or", [x...]) | ("true",)
When = Tuple[Any, ...]
_JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def _tokens(text: str) -> List[Tuple[str, Any, int]]:
    out, at = [], 0
    while at < len(text):
        if text[at:].strip() == "":
            break
        m = _TOKEN.match(text, at)
        if m is None or m.end() == at:
            raise ValueError(f"at {at + 1}: {text[at:at + 12]!r} is not part of a `when`")
        op, quoted, number, word = m.groups()
        start = m.start(m.lastindex)
        if op:
            out.append(("op", op, start))
        elif quoted:
            out.append(("value", re.sub(r"\\(.)", r"\1", quoted[1:-1]), start))
        elif number:
            out.append(("value", float(number) if "." in number else int(number), start))
        elif word in ("true", "false"):
            out.append(("value", word == "true", start))
        else:
            out.append(("fact", word, start))
        at = m.end()
    return out


class _Parser:
    def __init__(self, text: str):
        self.text, self.toks, self.i = text, _tokens(text), 0

    def peek(self) -> Tuple[str, Any, int]:
        return self.toks[self.i] if self.i < len(self.toks) else ("end", None, len(self.text))

    def fail(self, why: str) -> None:
        raise ValueError(f"at {self.peek()[2] + 1}: {why}")

    def take(self, kind: str, value: Any = None) -> bool:
        k, v, _ = self.peek()
        if k == kind and (value is None or v == value):
            self.i += 1
            return True
        return False

    def either(self) -> When:
        parts = [self.both()]
        while self.take("op", "||"):
            parts.append(self.both())
        return parts[0] if len(parts) == 1 else ("or", tuple(parts))

    def both(self) -> When:
        parts = [self.one()]
        while self.take("op", "&&"):
            parts.append(self.one())
        return parts[0] if len(parts) == 1 else ("and", tuple(parts))

    def one(self) -> When:
        if self.take("op", "!"):
            return ("not", self.one())
        if self.take("op", "("):
            inner = self.either()
            if not self.take("op", ")"):
                self.fail("a \")\" to close the \"(\"")
            return inner
        k, v, _ = self.peek()
        if k != "fact":
            self.fail("a fact's name, \"!\" or \"(\"" + ("" if k == "end" else f", not {v!r}"))
        self.i += 1
        k2, op, _ = self.peek()
        if k2 == "op" and op in OPS:
            self.i += 1
            k3, value, _ = self.peek()
            if k3 != "value":
                self.fail(f"a value after {op}: 'text', a number, true or false")
            self.i += 1
            return ("cmp", op, v, value)
        return ("fact", v)


def parse_when(text: str) -> When:
    """`text` as a `when`: ValueError saying where it is wrong. "" (or only spaces) holds always."""
    if not isinstance(text, str):
        raise ValueError("a `when` is text")
    if len(text) > WHEN_MAX:
        raise ValueError(f"a `when` is {WHEN_MAX} characters at most")
    if not text.strip():
        return ("true",)
    p = _Parser(text)
    got = p.either()
    if p.peek()[0] != "end":
        p.fail(f"{p.peek()[1]!r} after a whole `when`: \"&&\" or \"||\" between its parts")
    return got


def facts_of(when: When) -> List[str]:
    """The facts a parsed `when` names, each once, in order."""
    out: List[str] = []

    def walk(x: When) -> None:
        if x[0] == "fact" or x[0] == "cmp":
            name = x[1] if x[0] == "fact" else x[2]
            if name not in out:
                out.append(name)
        elif x[0] == "not":
            walk(x[1])
        elif x[0] in ("and", "or"):
            for y in x[1]:
                walk(y)
    walk(when)
    return out


_MISSING = object()


def _truthy(v: Any) -> bool:
    if v is _MISSING or v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v != ""
    return bool(v)


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return a == b


def holds(when: Union[str, When], facts: Dict[str, Any]) -> bool:
    """Whether `when` (text, or parsed) holds, given the point's `facts`."""
    x = parse_when(when) if isinstance(when, str) else when
    kind = x[0]
    if kind == "true":
        return True
    if kind == "fact":
        return _truthy(facts.get(x[1], _MISSING))
    if kind == "not":
        return not holds(x[1], facts)
    if kind == "and":
        return all(holds(y, facts) for y in x[1])
    if kind == "or":
        return any(holds(y, facts) for y in x[1])
    _, op, name, value = x
    got = facts.get(name, _MISSING)
    if op == "==":
        return got is not _MISSING and _equal(got, value)
    if op == "!=":
        return got is _MISSING or not _equal(got, value)
    if not (_number(got) and _number(value)):
        return False
    return {"<": got < value, "<=": got <= value, ">": got > value, ">=": got >= value}[op]


def when_refusal(text: str, point: str) -> str:
    """Why `text` is no `when` at `point` -- not one, or naming a fact the point has none of -- or "": it is one."""
    try:
        parsed = parse_when(text)
    except ValueError as exc:
        return str(exc)
    p = POINTS.get(point)
    known = p.facts if p is not None else {}
    unknown = [f for f in facts_of(parsed) if f not in known]
    if unknown:
        return (f"{', '.join(unknown)}: not a fact of {point} (its facts: {', '.join(known) or 'none'})")
    return ""


def target_of(point: str, target: Any) -> Dict[str, Any]:
    """`target` -- what a command was picked on -- checked to be of `point`'s shape: {point, and each of its target's
    keys, of its type}, no other key. Invalid, saying why."""
    p = POINTS.get(point)
    if p is None:
        raise Invalid(f"{point!r}: not a contribution point ({', '.join(POINTS)})")
    if not isinstance(target, dict):
        raise Invalid(f"a target is an object, {{point, ...}}, not {type(target).__name__}")
    if target.get("point", point) != point:
        raise Invalid(f"a target of {target.get('point')!r}, not of {point!r}")
    extra = [k for k in target if k != "point" and k not in p.target]
    if extra:
        raise Invalid(f"{point}'s target has no {', '.join(sorted(extra))} (it has: {', '.join(p.target) or 'nothing'})")
    out: Dict[str, Any] = {"point": point}
    for key, kind in p.target.items():
        v = target.get(key)
        ok = _JSON_TYPES[kind]
        if v is None or not isinstance(v, ok) or (kind in ("integer", "number") and isinstance(v, bool)):
            raise Invalid(f"{point}'s target: {key} is {kind}")
        out[key] = v
    return out


__all__ = ["POINTS", "MENU_POINTS", "Point", "When", "WHEN_MAX", "OPS", "parse_when", "facts_of", "holds",
           "when_refusal", "target_of", "DATA"]
