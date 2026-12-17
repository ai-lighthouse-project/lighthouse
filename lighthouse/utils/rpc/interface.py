"""An interface as data (the package's doc, "Interfaces"): a JSON file -- its ops, each one's parameters and answer by
type, its errors, who may call it -- that the server checks each request against, and its clients are generated from
(generate.py). The format generalises the agent layer's AgentAPI definition of before (since step 22.3 in this format
itself: lighthouse/agents/protocols/agent_api.json), whose type expressions it takes as they are. Standard library only.

    {
      "interface": "<name>",            what the hello names: a client of another interface is refused
      "version": "<major>.<minor>",     a client of the same major and a minor no newer is served (`compatible`):
                                        an op or a field added moves the minor, anything else the major
      "doc": "...",
      "callers": {"<kind>": "doc"},     the kinds of caller there are (none: one kind, anyone); an op's "callers" names
                                        those that may make it, the connection's kind as the server's `caller` tells
      "errors": {"<kind>": {"doc"}},    its own errors, beside rpc's (errors.py's KINDS)
      "types": {"<Name>": ...},         its named types: an alias {"alias": T}, an enum {"enum": [{"value", "doc"}]},
                                        a record {"fields": [{"name", "type", "doc"?, "optional"?, "default"?}],
                                        "extra"?: T, "tag"?: "..."} (a JSON object of those fields; "optional": may be
                                        left out, never null unless its type says so; "extra": the type of any other
                                        key), a union {"union": [record, ...]} (told apart by each member's "tag"
                                        field). `"class": true` on a record or an enum: a value of its own class each
                                        side, made JSON and back by values.py (Python: a dataclass -- `"frozen"`: not
                                        changed once made, its lists tuples; a field's "default" its own -- or a str
                                        Enum); without, a record is a JSON object as it comes (a TypedDict), an enum
                                        its values (a Literal)
      "ops": {"<name>": {
          "doc": "...",
          "params": [{"name", "type", "doc"?, "default"?, "keyword"?}],     in order; one with no default is
                                        required; "keyword": named alone, never by its place (Python's keyword-only:
                                        after the others, a required one after one with a default)
          "returns": T,                 its answer's type (a feed's: each item's); none: null
          "feed"?: true,                answered by a feed of items
          "tell"?: true,                answered by nothing
          "ordered"?: false,            run beside the lanes, never behind a request in one (a stop, a ping of its own)
          "key"?: "<param>",            the parameter its header's key is (the generated clients fill it in)
          "lane"?: "<param>",           ... and its lane
          "errors"?: ["<kind>"],        the errors it raises, of the interface's own or rpc's
          "callers"?: ["<kind>"],       who may make it (none: every caller)
          "served"?: false              declared, not served yet: answered Invalid by the server itself (no handler),
                                        left out of the generated clients
          "inline"?: true               answered on its connection's reading thread, as it is read: a handler that
                                        never waits (server.py, "Inline and later")
          "for_agents"?: "..."         what a model is told of it where it is a tool an agent calls -- what it
                                        does, when to use it, its parameters, in plain words (the `doc` stays its
                                        developers'); the generated clients carry none of it
      }},
      "callbacks"?: {"<service>": {"doc", "ops": {"<name>": {...}}}}
                                        what the server asks of its client (calls back, over the client's connection:
                                        server.py's `Request.ask`, link.py's `call`), by the service the client
                                        answers them as -- the op `<service>.<name>` on the wire; each op as above
      "generated"?: {"python": "<file>", "typescript": "<file>" | [{"file", "client"?: false}, ...]}
                                        where generate.py writes its clients, beside this file (a TypeScript file
                                        with "client": false its types alone)
    }

A type expression: "string" "integer" "number" "boolean" "null" "any" "bytes" (base64 text) "object" (a JSON
object), a named type, {"list": T} {"tuple": [T, ...]} {"map": T} (text keys) {"optional": T} (T or null)
{"either": [T, ...]} (one of them, told apart by its shape).

    Interface.load(path) / Interface(data)   the data, checked as a whole (ValueError: each fault said)
    interface.args(op, given)  the arguments of a request, as its handler takes them: checked, defaults put in
                               (Invalid: what is wrong)
    interface.check(value, T)  what a JSON value has that T does not say: [] for none
    compatible(server, client) whether a server of version `server` serves a client of version `client`
    RESERVED                   the ops every server answers itself, which no interface declares
"""

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, cast

from .errors import KINDS, Invalid

PRIMITIVES = ("string", "integer", "number", "boolean", "null", "any", "bytes", "object")
#: Answered by every server itself (server.py): the hello, a ping; and a pool's front's status (core/services)
RESERVED = ("hello", "ping", "pool")
NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


class _Required:
    def __repr__(self) -> str:
        return "REQUIRED"


REQUIRED: Any = _Required()


@dataclass(frozen=True)
class Param:
    name: str
    type: Any
    doc: str = ""
    default: Any = REQUIRED
    keyword: bool = False       # named alone (Python's keyword-only)


@dataclass(frozen=True)
class Op:
    name: str
    doc: str = ""
    params: Tuple[Param, ...] = ()
    returns: Any = "null"
    feed: bool = False
    tell: bool = False
    ordered: bool = True
    key: Optional[str] = None
    lane: Optional[str] = None
    errors: Tuple[str, ...] = ()
    callers: Optional[Tuple[str, ...]] = None
    served: bool = True
    group: str = ""
    inline: bool = False
    for_agents: str = ""        # what a model is told of it, as an agent's tool (module doc)

    def param(self, name: str) -> Optional[Param]:
        return next((p for p in self.params if p.name == name), None)


def version_of(text: Any) -> Tuple[int, int]:
    """"<major>.<minor>" as numbers. ValueError for what is not one."""
    found = re.fullmatch(r"(\d+)\.(\d+)", str(text))
    if not found:
        raise ValueError(f"a version is <major>.<minor>, not {text!r}")
    return int(found.group(1)), int(found.group(2))


def compatible(server: str, client: str) -> bool:
    """Whether a server of version `server` serves a client of version `client`: the same major, the client's minor
    no newer than the server's (what the client may ask is all there)."""
    try:
        (s_major, s_minor), (c_major, c_minor) = version_of(server), version_of(client)
    except ValueError:
        return False
    return s_major == c_major and c_minor <= s_minor


@dataclass
class Interface:
    """An interface's data, checked (module doc)."""

    data: Dict[str, Any]
    path: Optional[str] = None
    name: str = field(init=False)
    version: str = field(init=False)
    ops: Dict[str, Op] = field(init=False)
    types: Dict[str, Any] = field(init=False)
    callers: Dict[str, str] = field(init=False)
    errors: Dict[str, Any] = field(init=False)
    callbacks: Dict[str, Dict[str, Op]] = field(init=False)

    def __post_init__(self) -> None:
        faults = _faults(self.data)
        if faults:
            raise ValueError(f"{self.path or 'the interface'}: " + "; ".join(faults))
        self.name = self.data["interface"]
        self.version = self.data["version"]
        self.types = dict(self.data.get("types") or {})
        self.callers = dict(self.data.get("callers") or {})
        self.errors = dict(self.data.get("errors") or {})
        self.ops = {name: _op(name, spec) for name, spec in self.data["ops"].items()}
        given_callbacks = cast(Dict[str, Dict[str, Any]], self.data.get("callbacks") or {})
        self.callbacks = {service: {name: _op(name, spec)
                                    for name, spec in cast(Dict[str, Any], given.get("ops") or {}).items()}
                          for service, given in given_callbacks.items()}

    @classmethod
    def load(cls, path: str) -> "Interface":
        with open(path, encoding="utf-8") as fh:
            return cls(json.load(fh), os.path.abspath(path))

    @property
    def doc(self) -> str:
        return str(self.data.get("doc") or "")

    def check(self, value: Any, expr: Any, path: str = "$") -> List[str]:
        """What `value` (a JSON value, as the wire carries it) has that `expr` does not say: [] for none."""
        out: List[str] = []
        _check(value, expr, path, self.types, out)
        return out

    def args(self, op: Op, given: Any) -> Dict[str, Any]:
        """A request's arguments as `op`'s handler takes them: by name, its defaults put in. Invalid: they are not an
        object, one is missing or not of the op's, or a value is not of its type."""
        if not isinstance(given, dict):
            raise Invalid(f"{op.name}: its arguments are an object, not {type(given).__name__}")
        given = cast(Dict[str, Any], given)
        names = {p.name for p in op.params}
        unknown = sorted(set(given) - names)
        if unknown:
            raise Invalid(f"{op.name} takes no {', '.join(unknown)}", {"unknown": unknown})
        out: Dict[str, Any] = {}
        problems: List[str] = []
        for p in op.params:
            if p.name in given:
                problems += self.check(given[p.name], p.type, p.name)
                out[p.name] = given[p.name]
            elif p.default is REQUIRED:
                problems.append(f"{p.name}: missing")
            else:
                out[p.name] = p.default
        if problems:
            raise Invalid(f"{op.name}: " + "; ".join(problems[:10]), {"problems": problems})
        return out


def _op(name: str, spec: Mapping[str, Any]) -> Op:
    params = tuple(Param(p["name"], p["type"], str(p.get("doc") or ""), p["default"] if "default" in p else REQUIRED,
                         bool(p.get("keyword")))
                   for p in spec.get("params") or ())
    callers = spec.get("callers")
    return Op(name, str(spec.get("doc") or ""), params, spec.get("returns", "null"), bool(spec.get("feed")),
              bool(spec.get("tell")), spec.get("ordered", True) is not False, spec.get("key"), spec.get("lane"),
              tuple(spec.get("errors") or ()), tuple(callers) if callers is not None else None,
              spec.get("served", True) is not False, str(spec.get("group") or ""), bool(spec.get("inline")),
              str(spec.get("for_agents") or ""))


# -------------------------------------------------------------------------------------------- the data's own check


def _faults(data: Any) -> List[str]:
    if not isinstance(data, dict):
        return ["not an object"]
    data = cast(Dict[str, Any], data)
    out: List[str] = []
    if not isinstance(data.get("interface"), str) or not data["interface"]:
        out.append("no interface name")
    try:
        version_of(data.get("version"))
    except ValueError as exc:
        out.append(str(exc))
    types: Any = data.get("types") or {}
    if not isinstance(types, dict):
        return out + ["types: not an object"]
    types = cast(Dict[str, Any], types)
    callers: Any = data.get("callers") or {}
    errors: Any = data.get("errors") or {}
    if not isinstance(callers, dict) or not isinstance(errors, dict):
        return out + ["callers and errors: objects"]
    known_errors = set(cast(Dict[str, Any], errors)) | set(KINDS)
    for name, kind in types.items():
        out += [f"type {name}: {f}" for f in _type_faults(kind, types)]
    ops = data.get("ops")
    if not isinstance(ops, dict) or not ops:
        return out + ["no ops"]
    for name, spec in cast(Dict[str, Any], ops).items():
        out += _op_faults(f"op {name}", name, spec, types, callers, known_errors)
    given_callbacks: Any = data.get("callbacks") or {}
    if not isinstance(given_callbacks, dict):
        return out + ["callbacks: an object, {service: {doc, ops}}"]
    for service, given in cast(Dict[str, Any], given_callbacks).items():
        if not NAME.match(service) or not isinstance(given, dict) or \
                not isinstance(cast(Dict[str, Any], given).get("ops"), dict):
            out.append(f"callbacks {service}: a name, and {{doc, ops}}")
            continue
        for name, spec in cast(Dict[str, Any], cast(Dict[str, Any], given)["ops"]).items():
            out += _op_faults(f"callback {service}.{name}", name, spec, types, callers, known_errors)
    return out


def _op_faults(where: str, name: str, spec: Any, types: Dict[str, Any], callers: Any,
               known_errors: Any) -> List[str]:
    out: List[str] = []
    if not NAME.match(name) or name in RESERVED:
        out.append(f"{where}: not a name an op may have (lower case, digits, _; not {', '.join(RESERVED)})")
    if not isinstance(spec, dict):
        return out + [f"{where}: not an object"]
    spec = cast(Dict[str, Any], spec)
    given: Any = spec.get("params") or []
    params: List[Any] = cast(List[Any], given) if isinstance(given, list) else []
    seen: List[str] = []
    defaulted = keyword = False
    for p in params:
        if not isinstance(p, dict) or not isinstance(cast(Dict[str, Any], p).get("name"), str) or "type" not in p:
            out.append(f"{where}: a parameter is {{name, type, doc?, default?, keyword?}}")
            continue
        p = cast(Dict[str, Any], p)
        if not NAME.match(p["name"]) or p["name"] in seen:
            out.append(f"{where}: parameter {p['name']!r} (a name, once)")
        seen.append(p["name"])
        if p.get("keyword"):
            keyword = True
        elif keyword:
            out.append(f"{where}: {p['name']}, named by its place, after one named alone (keyword)")
        if "default" in p:
            defaulted = True
        elif defaulted and not p.get("keyword"):
            out.append(f"{where}: {p['name']}, required, after a parameter with a default")
        out += [f"{where}.{p['name']}: {f}" for f in _expr_faults(p["type"], types)]
    out += [f"{where} returns: {f}" for f in _expr_faults(spec.get("returns", "null"), types)]
    if spec.get("feed") and spec.get("tell"):
        out.append(f"{where}: a feed or a tell, not both")
    if spec.get("inline") and spec.get("feed"):
        out.append(f"{where}: inline, a feed: a feed's items wait")
    if "for_agents" in spec and not (isinstance(spec["for_agents"], str) and spec["for_agents"].strip()):
        out.append(f"{where}: its for_agents is what a model is told of it: text")
    for header in ("key", "lane"):
        if header in spec and spec[header] not in seen:
            out.append(f"{where}: its {header} names no parameter of its")
        elif header in spec:
            named = [cast(Dict[str, Any], p) for p in params if isinstance(p, dict)]
            kind: Any = next(p["type"] for p in named if p.get("name") == spec[header])
            if kind not in ("string", {"optional": "string"}):
                out.append(f"{where}: its {header}, {spec[header]}, is text (\"string\", or optional)")
    for error in cast(List[Any], spec.get("errors") or []):
        if error not in known_errors:
            out.append(f"{where}: no error {error!r}")
    for caller in cast(List[Any], spec.get("callers") or []):
        if caller not in callers:
            out.append(f"{where}: no caller {caller!r}")
    return out


def _type_faults(kind: Any, types: Mapping[str, Any]) -> List[str]:
    if not isinstance(kind, dict):
        return ["not an object"]
    kind = cast(Dict[str, Any], kind)
    if "alias" in kind:
        return _expr_faults(kind["alias"], types)
    if "enum" in kind:
        values: Any = kind["enum"]
        listed: List[Any] = cast(List[Any], values) if isinstance(values, list) else []
        ok = bool(listed) and all(isinstance(v, dict) and "value" in v for v in listed)
        return [] if ok else ["an enum's values: [{value, doc}]"]
    if "union" in kind:
        members = kind["union"]
        if not isinstance(members, list) or not members:
            return ["a union's members: a list of records"]
        return [f"union member {m!r}: not a record with a tag" for m in cast(List[Any], members)
                if not (isinstance(m, str) and isinstance(types.get(m), dict) and types[m].get("tag"))]
    if "fields" in kind:
        out: List[str] = []
        fields: Any = kind["fields"]
        for f in cast(List[Any], fields) if isinstance(fields, list) else []:
            if not isinstance(f, dict) or not isinstance(cast(Dict[str, Any], f).get("name"), str) or "type" not in f:
                out.append("a field is {name, type, doc?, optional?}")
            else:
                out += [f"{f['name']}: {x}" for x in _expr_faults(f["type"], types)]
        if "extra" in kind:
            out += [f"extra: {x}" for x in _expr_faults(kind["extra"], types)]
        return out
    return ["neither an alias, an enum, a union nor a record"]


def _expr_faults(expr: Any, types: Mapping[str, Any]) -> List[str]:
    if isinstance(expr, str):
        return [] if expr in PRIMITIVES or expr in types else [f"no type {expr!r}"]
    if not isinstance(expr, dict) or len(cast(Dict[str, Any], expr)) != 1:
        return [f"not a type expression: {expr!r}"]
    expr = cast(Dict[str, Any], expr)
    (key, value), = expr.items()
    if key in ("list", "map", "optional"):
        return _expr_faults(value, types)
    if key in ("tuple", "either") and isinstance(value, list):
        return [f for e in cast(List[Any], value) for f in _expr_faults(e, types)]
    return [f"not a type expression: {expr!r}"]


# -------------------------------------------------------------------------------------------- a value's check

_JSON: Dict[str, Tuple[type, ...]] = {"string": (str,), "integer": (int,), "number": (int, float),
                                      "boolean": (bool,), "bytes": (str,), "object": (dict,)}


def _check(value: Any, expr: Any, path: str, types: Mapping[str, Any], out: List[str]) -> None:
    if isinstance(expr, str):
        _check_named(value, expr, path, types, out)
        return
    expr = cast(Dict[str, Any], expr)
    if "optional" in expr:
        if value is not None:
            _check(value, expr["optional"], path, types, out)
        return
    if "either" in expr:
        tried: List[List[str]] = []
        for e in expr["either"]:
            got: List[str] = []
            _check(value, e, path, types, got)
            if not got:
                return
            tried.append(got)
        out.extend(min(tried, key=len))
        return
    if "list" in expr or "tuple" in expr:
        if not isinstance(value, list):
            out.append(f"{path}: {type(value).__name__}, not a list")
            return
        items = cast(List[Any], value)
        if "list" in expr:
            if expr["list"] != "any":
                for n, v in enumerate(items):
                    _check(v, expr["list"], f"{path}[{n}]", types, out)
        elif len(items) != len(expr["tuple"]):
            out.append(f"{path}: {len(items)} items, not {len(expr['tuple'])}")
        else:
            for n, (v, e) in enumerate(zip(items, expr["tuple"])):
                _check(v, e, f"{path}[{n}]", types, out)
        return
    if "map" in expr:
        if not isinstance(value, dict):
            out.append(f"{path}: {type(value).__name__}, not a map")
            return
        if expr["map"] != "any":
            for k, v in cast(Dict[str, Any], value).items():
                _check(v, expr["map"], f"{path}[{k!r}]", types, out)
        return
    out.append(f"{path}: not a type expression: {expr!r}")


def _check_named(value: Any, expr: str, path: str, types: Mapping[str, Any], out: List[str]) -> None:
    if expr == "any":
        return
    if expr == "null":
        if value is not None:
            out.append(f"{path}: {type(value).__name__}, not null")
        return
    if expr in _JSON:
        if isinstance(value, bool) and expr != "boolean" or not isinstance(value, _JSON[expr]):
            out.append(f"{path}: {type(value).__name__}, not {expr}")
        return
    known = types.get(expr)
    if known is None:
        out.append(f"{path}: no type {expr}")
    elif "alias" in known:
        _check(value, known["alias"], path, types, out)
    elif "enum" in known:
        if value not in [v["value"] for v in known["enum"]]:
            out.append(f"{path}: {value!r}, not one of {expr}")
    elif "union" in known:
        tag = cast(Dict[str, Any], value).get("tag") if isinstance(value, dict) else None
        member = next((m for m in known["union"] if types[m].get("tag") == tag), None)
        if member is None:
            out.append(f"{path}: tag {tag!r}, none of {expr}'s")
        else:
            _check(value, member, path, types, out)
    else:
        if not isinstance(value, dict):
            out.append(f"{path}: {type(value).__name__}, not {expr}")
            return
        record = cast(Dict[str, Any], value)
        fields = {f["name"]: f for f in known["fields"]}
        for name, f in fields.items():
            if name in record:
                _check(record[name], f["type"], f"{path}.{name}", types, out)
            elif not f.get("optional"):
                out.append(f"{path}: no {name} ({expr})")
        extra = set(record) - set(fields) - ({"tag"} if known.get("tag") else set())
        if extra and "extra" in known:
            for k in sorted(extra):
                _check(record[k], known["extra"], f"{path}.{k}", types, out)
        elif extra:
            out.append(f"{path}: {sorted(extra)} not of {expr}")


def names(expr: Any) -> Sequence[str]:
    """The named types an expression refers to, directly."""
    if isinstance(expr, str):
        return [] if expr in PRIMITIVES else [expr]
    found: List[str] = []
    for value in cast(Dict[str, Any], expr).values():
        for e in (cast(List[Any], value) if isinstance(value, list) else [value]):
            found += names(e)
    return found
