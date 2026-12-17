"""`python -m lighthouse.utils.rpc.generate <interface.json> ... [--check]`: an interface's clients written from its data
(interface.py's format), where its "generated" says, beside its file -- `python`: its types (TypedDicts of JSON as it
comes, a number whole or not; Literals; aliases), its errors' classes, its handlers' Protocol (what a server of it
implements: every op, those not served yet among them), a Protocol of each service its client answers (its
`callbacks`), a Client (client.py's, its calls typed: each op served) and, for an interface with no calls back, an
AsyncClient (aio.py's); `typescript`: its types, each op's arguments' type and a client class over client.ts's
RpcClient, imported by its path -- or, a file given as {"file", "client": false}, its types alone (for a package that
reads its answers: Chat's backend's of agent_api). An interface whose records or enums have classes of their own
(`"class": true`: AgentAPI's) names its values module in "generated" (`values`: its Base, plain, typed, new_list,
new_dict): its records dataclasses, its enums str Enums, its bytes bytes, a parameter named alone keyword-only, and its
Client makes each call's arguments plain and its answer (each item of a feed) its type again. `--check`: exit 1,
saying which, where a file is not what the data makes now -- a test runs it for every interface of the tree. Standard
library only.

    python_made(interface) / typescript_made(interface, out)   the texts
    outputs(interface) -> {path: text}                         what it writes
"""

import json
import keyword
import os
import re
import sys
import textwrap
from typing import Any, Dict, List, Mapping, Sequence, cast

from .interface import REQUIRED, Interface, Op, Param

HERE = os.path.dirname(os.path.abspath(__file__))
CLIENT_TS = os.path.join(HERE, "client.ts")
WIDTH = 120
PY = {"string": "str", "integer": "int", "number": "float", "boolean": "bool", "null": "None", "any": "Any",
      "bytes": "str", "object": "Dict[str, Any]"}
TYPING = ("Any", "ClassVar", "Dict", "Iterator", "List", "Literal", "Mapping", "NotRequired", "Optional", "Protocol",
          "Sequence", "Tuple", "Type", "TypedDict", "Union", "cast")
TYPING_LINE = "<typing>"
VALUES_LINE = "<values {}>"
TS = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null",
      "any": "unknown", "bytes": "string", "object": "Record<string, unknown>"}


def _q(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _rel(interface: Interface) -> str:
    """The interface's file, as the generated files name it: from the tree's root where it is in it."""
    path = interface.path or "<data>"
    root = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
    rel = os.path.relpath(path, root)
    return path if rel.startswith("..") else rel


def camel(name: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", name) if part)


# -------------------------------------------------------------------------------------------- Python


#: Python's names of the primitives where the interface's values are of classes of their own (`_values`): bytes are
#: bytes, made base64 text and back by its values module; a parameter's map a Dict, as `typed` makes it
PY_TYPED = {**PY, "bytes": "bytes"}
_typed_values = False                                   # (set while an interface of classed values is written)


def py(expr: Any, where: str = "answer") -> str:
    """A type expression as a Python annotation (a parameter's lists Sequences, its maps Mappings)."""
    if isinstance(expr, str):
        return (PY_TYPED if _typed_values else PY).get(expr, expr)
    expr = cast(Dict[str, Any], expr)
    if "optional" in expr:
        return f"Optional[{py(expr['optional'], where)}]"
    if "list" in expr:
        return f"{'Sequence' if where == 'param' else 'List'}[{py(expr['list'], where)}]"
    if "tuple" in expr:
        return f"Tuple[{', '.join(py(e, where) for e in expr['tuple'])}]"
    if "map" in expr:
        return f"{'Mapping' if where == 'param' and not _typed_values else 'Dict'}[str, {py(expr['map'], where)}]"
    if "either" in expr:
        return f"Union[{', '.join(py(e, where) for e in expr['either'])}]"
    raise ValueError(f"not a type expression: {expr!r}")


def _doc(text: str, indent: int) -> List[str]:
    pad = " " * indent
    text = (text or "").replace("\\", "\\\\").replace('"""', '\\"\\"\\"').strip() or "(no words yet)"
    if text.endswith('"'):
        text = text[:-1] + '\\"'
    lines = textwrap.wrap(text, WIDTH - indent, initial_indent='"""', break_long_words=False, break_on_hyphens=False)
    if len(lines[-1]) + 3 <= WIDTH - indent:
        lines[-1] += '"""'
    else:
        lines.append('"""')
    return [pad + line for line in lines]


def _comment(text: str, indent: int = 0) -> List[str]:
    pad = " " * indent
    return [f"{pad}#: {line}" for line in textwrap.wrap(text, WIDTH - indent - 3, break_long_words=False,
                                                         break_on_hyphens=False)]


def _wrapped(head: str, items: Sequence[str], tail: str, indent: int) -> List[str]:
    lines: List[str] = []
    line = head
    for n, item in enumerate(items):
        piece = item + (", " if n < len(items) - 1 else "")
        if len(line) + len(piece.rstrip()) > WIDTH and line != head:
            lines.append(line.rstrip())
            line = " " * indent + piece
        else:
            line += piece
    if len(line) + len(tail) > WIDTH:
        lines.append(line.rstrip())
        line = " " * indent
    lines.append(line + tail)
    return lines


def _default(value: Any) -> str:
    if isinstance(value, list):
        items = cast(List[Any], value)
        return "(" + "".join(_default(v) + ", " for v in items).rstrip(" ") + ")" if items else "()"
    if isinstance(value, str):
        return _q(value)
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_q(k)}: {_default(v)}" for k, v in cast(Dict[str, Any], value).items()) + "}"
    return repr(value)


def _records_in_order(types: Mapping[str, Any]) -> List[str]:
    from .interface import names
    records = [n for n, t in types.items() if "fields" in t]
    done: List[str] = []

    def visit(name: str, seen: Sequence[str]) -> None:
        if name in done or name in seen:
            return
        for f in types[name]["fields"]:
            for r in sorted(names(f["type"])):
                if r in records:
                    visit(r, [*seen, name])
        done.append(name)
    for name in records:
        visit(name, [])
    return done


def _field_docs(fields: Sequence[Mapping[str, Any]]) -> str:
    said = [f"`{f['name']}`: {f['doc']}" for f in fields if f.get("doc")]
    return (" Its fields: " + "; ".join(said) + ".") if said else ""


def _py_record(name: str, kind: Mapping[str, Any]) -> List[str]:
    """A record of JSON as it comes: a TypedDict, its fields in order (those left out NotRequired), a number whole or
    not (Number), each field's doc under it; a field named by a word Python keeps (`from`) makes it by TypedDict's
    call, its docs in its __doc__."""
    fields = list(kind["fields"]) + ([{"name": "tag", "type": "string"}] if kind.get("tag") else [])

    def annotation(f: Mapping[str, Any]) -> str:
        made = re.sub(r"\bfloat\b", "Number", py(f["type"]))     # (a number as it came: whole or not)
        if f["name"] == "tag" and kind.get("tag"):
            made = f"Literal[{_q(kind['tag'])}]"
        return f"NotRequired[{made}]" if f.get("optional") else made
    doc = str(kind.get("doc") or "")
    if "extra" in kind and kind["extra"] != "any":                # (what other keys there may be, said)
        doc += f" (And any other key, a {kind['extra']}: {kind.get('extra_doc', 'its older form')}.)"
    if any(not f["name"].isidentifier() or keyword.iskeyword(f["name"]) for f in fields):
        head = f"{name} = TypedDict({_q(name)}, {{"
        out = _wrapped(head, [f"{_q(f['name'])}: {annotation(f)}" for f in fields], "})", len(head))
        return out + [f"{name}.__doc__ = ("] + [f"    {_q(line)}" for line in
                                                 textwrap.wrap(doc + _field_docs(fields), WIDTH - 6,
                                                               break_long_words=False, break_on_hyphens=False,
                                                               drop_whitespace=False)] + [")"]
    out = [f"class {name}(TypedDict):"]
    out += _doc(doc, 4)
    for f in fields:
        out.append(f"    {f['name']}: {annotation(f)}")
        if f.get("doc"):
            out += _doc(f["doc"], 4)
    return out


# -- a record or an enum of its own class (`"class": true`): a value of it made JSON and back by the interface's
#    values module (its "generated" says which: `Base`, `plain`, `typed`, `new_list`, `new_dict`)


def _member(value: str) -> str:
    return value.upper().replace("-", "_")


def _py_enum(name: str, kind: Mapping[str, Any]) -> List[str]:
    out = [f"class {name}(str, enum.Enum):"]
    out += _doc(str(kind.get("doc") or name), 4)
    for v in kind["enum"]:
        out.append(f"    {_member(v['value'])} = {_q(v['value'])}")
        if v.get("doc"):
            out += _doc(v["doc"], 4)
    return out


def _frozen_type(expr: Any) -> str:
    """A field's annotation in a frozen record: its lists tuples (a value of it is not changed once made)."""
    if isinstance(expr, dict) and "list" in expr:
        return f"Tuple[{_frozen_type(cast(Dict[str, Any], expr)['list'])}, ...]"
    if isinstance(expr, dict) and "optional" in expr:
        return f"Optional[{_frozen_type(cast(Dict[str, Any], expr)['optional'])}]"
    if isinstance(expr, dict) and "map" in expr:
        return f"Dict[str, {_frozen_type(cast(Dict[str, Any], expr)['map'])}]"
    return py(expr)


def _field_default(f: Mapping[str, Any], types: Mapping[str, Any], frozen: bool) -> str:
    """A dataclass field's default, as Python writes it (" = ..."), from the data's JSON default; "" for none."""
    if "default" not in f:
        return ""
    value, kind = f["default"], f["type"]
    if isinstance(value, list):
        if value:
            raise ValueError(f"a list's default is empty ({f['name']})")
        return " = ()" if frozen else " = field(default_factory=new_list)"
    if isinstance(value, dict):
        record = types.get(kind) if isinstance(kind, str) else None
        if record is not None and "fields" in record and record.get("class"):
            own = {d["name"]: d.get("default", "(none)") for d in record["fields"]}
            if own != value:
                raise ValueError(f"{f['name']}'s default is not {kind}'s own")
            return f" = field(default_factory={kind})"
        if value:
            raise ValueError(f"a map's default is empty ({f['name']})")
        if record is not None and "fields" in record:                # (a record of JSON as it comes, empty)
            return f" = field(default_factory=lambda: cast({kind}, {{}}))"
        return " = field(default_factory=new_dict)"
    if isinstance(value, str) and isinstance(kind, str) and "enum" in types.get(kind, {}) \
            and types[kind].get("class"):
        return f" = {kind}.{_member(value)}"
    return f" = {_q(value) if isinstance(value, str) else repr(value)}"      # (a number as JSON wrote it: 0.0 a float)


def _py_class(name: str, kind: Mapping[str, Any], types: Mapping[str, Any]) -> List[str]:
    frozen = bool(kind.get("frozen"))
    out = ["@dataclass(frozen=True)" if frozen else "@dataclass", f"class {name}(Base):"]
    out += _doc(str(kind.get("doc") or name), 4)
    if kind.get("tag"):
        out.append(f"    TAG: ClassVar[str] = {_q(kind['tag'])}")
    for f in kind["fields"]:
        annotation = _frozen_type(f["type"]) if frozen else py(f["type"])
        out.append(f"    {f['name']}: {annotation}{_field_default(f, types, frozen)}")
        if f.get("doc"):
            out += _doc(f["doc"], 4)
    return out


# -- ops


def _params(params: Sequence[Param], extra: Sequence[str] = ()) -> List[str]:
    """A method's parameters after self: in order, those named alone (keyword) after a `*`, then `extra` (named
    alone too)."""
    parts: List[str] = []
    starred = False
    for p in params:
        if p.keyword and not starred:
            parts.append("*")
            starred = True
        made = f"{p.name}: {py(p.type, 'param')}"
        if p.default is not REQUIRED:
            made += f" = {_default(p.default)}"
        parts.append(made)
    if extra:
        if not starred:
            parts.append("*")
        parts += list(extra)
    return parts


def _signature(op: Op, prefix: str, answer: str, extra: Sequence[str]) -> List[str]:
    head = f"    {prefix}def {op.name}("
    return _wrapped(head, ["self", *_params(op.params, extra)], f") -> {answer}:", len(head))


def _header_args(op: Op) -> List[str]:
    out: List[str] = []
    for header in ("key", "lane"):
        name = getattr(op, header)
        if name:
            out.append(f"{header}={name}")
    return out


def _args_dict(params: Sequence[Param]) -> str:
    return "{" + ", ".join(f"{_q(p.name)}: {p.name}" for p in params) + "}"


def _call_lines(op: Op, aware: str, typed: bool = False) -> List[str]:
    """The body of a client's method: `aware` "" for the threads' client, "await " for asyncio's; `typed`, its values
    made JSON and back (`plain`, `typed`)."""
    args = _args_dict(op.params)
    if typed and op.params:
        args = f"plain({args})"
    headers = _header_args(op)
    if op.tell:
        head = f"        {aware}self.rpc.tell({_q(op.name)}, "
        return _wrapped(head, [args, *headers], ")", len(head))
    kind = "feed" if op.feed else "call"
    answer = _answer_type(op)
    if typed and op.feed:
        head, tail = f"        return _typed_items({answer}, {aware}self.rpc.feed({_q(op.name)}, ", "))"
    elif op.feed:
        head, tail = f"        return {aware}self.rpc.feed({_q(op.name)}, ", ")"
    elif answer == "None":
        head, tail = f"        {aware}self.rpc.call({_q(op.name)}, ", ")"
    elif answer == "Any":
        head, tail = f"        return {aware}self.rpc.call({_q(op.name)}, ", ")"
    elif typed:
        head, tail = f"        return typed({answer}, {aware}self.rpc.{kind}({_q(op.name)}, ", "))"
    else:
        head, tail = f"        return cast({answer}, {aware}self.rpc.{kind}({_q(op.name)}, ", "))"
    return _wrapped(head, [args, *headers, "timeout=timeout"], tail, len(head))


def _answer_type(op: Op) -> str:
    return py(op.returns)


def _protocol(name: str, doc: str, ops: Mapping[str, Op]) -> List[str]:
    """A Protocol of `ops`: each a method, its arguments as Python takes them, its answer (a feed's an Iterator)."""
    out = [f"class {name}(Protocol):"]
    out += _doc(doc, 4)
    for op in ops.values():
        answer = f"Iterator[{py(op.returns)}]" if op.feed else ("None" if op.tell else py(op.returns))
        head = f"    def {op.name}("
        out += [""] + _wrapped(head, ["self", *_params(op.params)], f") -> {answer}:", len(head))
        out += _doc(op.doc + ("" if op.served else " (Not served yet.)"), 8)
        out.append("        ...")
    return out


def _values(interface: Interface) -> str:
    """The module a classed value is made JSON and back by (module doc), where the interface has one."""
    classed = any(k.get("class") for k in interface.types.values())
    module = str(cast(Dict[str, Any], interface.data.get("generated") or {}).get("values") or "")
    if classed and not module:
        raise ValueError(f"{interface.name}: a type of its own class needs \"generated\"'s \"values\": the module of "
                         "its Base, plain and typed")
    return module if classed else ""


def python_made(interface: Interface) -> str:
    global _typed_values
    values = _values(interface)
    _typed_values = bool(values)
    try:
        return _python_made(interface, values)
    finally:
        _typed_values = False


def _python_made(interface: Interface, values: str) -> str:
    types = interface.types
    typed = bool(values)
    callbacks = interface.callbacks
    served = {name: op for name, op in interface.ops.items() if op.served}
    own_errors = {k: v for k, v in interface.errors.items()}
    lines = [f'"""{interface.name} {interface.version}\'s clients and types: GENERATED from {_rel(interface)} by `python -m',
             'lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is stale).',
             "",
             "    Handlers         what a server of it implements (a Protocol): each op a method, its arguments by name"]
    if callbacks:
        lines += ["    <Service>Callbacks   what its client answers as each service it registers (a Protocol): each",
                  "                     call back a method (`<service>.<op>` on the wire)"]
    if typed:
        lines += ["    Client           its ops over client.py's Client (`connect(path, **options)`): its values made JSON",
                  f"                     and back by {values} (`plain`, `typed`)"]
    elif callbacks:
        lines += ["    Client           its ops over client.py's Client (`connect(path, **options)`)"]
    else:
        lines += ["    Client           its ops over client.py's Client (`connect(path, **options)`); AsyncClient over aio.py's",
                  "                     (`aconnect(path, **options)`, connected on its first call)"]
    lines += ["    ERRORS           its own errors' classes, by kind (rpc's own are rpc's)", '"""', ""]
    out = lines
    if any("enum" in k and k.get("class") for k in types.values()):
        out.append("import enum")
    if any("fields" in k and k.get("class") for k in types.values()):
        out.append("from dataclasses import dataclass, field")
    out += [TYPING_LINE, ""]
    if any("fields" in k and not k.get("class") for k in types.values()):
        out += ["try:", "    from typing_extensions import NotRequired, TypedDict",
                "except ImportError:                                  # (the standard library's, where it is not there)",
                "    from typing import NotRequired, TypedDict", ""]
    out.append("from lighthouse.utils import rpc")
    async_client = not callbacks
    if async_client:
        out.append("from lighthouse.utils.rpc import aio")
    if typed:
        out.append(VALUES_LINE.format(values))
    out += ["", f"INTERFACE = {_q(interface.name)}", f"VERSION = {_q(interface.version)}"]
    if any("fields" in k and not k.get("class") for k in types.values()):
        out += ["", "#: A JSON number as it came, whole or not (json.dumps writes each as it is: 0 is not 0.0)",
                "Number = Union[int, float]"]
    for name, kind in types.items():
        if "alias" in kind:
            out += ["", ""] + _comment(str(kind.get("doc") or name)) + [f"{name} = {py(kind['alias'])}"]
        elif "enum" in kind and kind.get("class"):
            out += ["", ""] + _py_enum(name, kind)
        elif "enum" in kind:
            values_ = ", ".join(_q(v["value"]) for v in kind["enum"])
            out += ["", ""] + _comment(str(kind.get("doc") or name)) + \
                _wrapped(f"{name} = Literal[", values_.split(", "), "]", len(f"{name} = Literal["))
    for name in _records_in_order(types):
        kind = types[name]
        out += ["", ""] + (_py_class(name, kind, types) if kind.get("class") else _py_record(name, kind))
    for name, kind in types.items():
        if "union" in kind:
            out += ["", ""] + _comment(str(kind.get("doc") or name)) + [f"{name} = Union[{', '.join(kind['union'])}]"]
    from .errors import KINDS
    mine = {k: v for k, v in own_errors.items() if k not in KINDS}
    for kind, spec in mine.items():
        out += ["", "", f"class {camel(kind)}(rpc.Error):"]
        said: Dict[str, Any] = cast(Dict[str, Any], spec) if isinstance(spec, dict) else {}
        out += _doc(str(said.get("doc") or kind), 4)
        out.append(f"    kind = {_q(kind)}")
    out += ["", "", "ERRORS: Dict[str, Type[rpc.Error]] = {" + ", ".join(f"{_q(k)}: {camel(k)}" for k in mine) + "}"]
    out += ["", ""] + _protocol("Handlers", f"What a server of {interface.name} implements: each op, its arguments by "
                                "name.", interface.ops)
    for service, ops in callbacks.items():
        doc = str(cast(Dict[str, Any], interface.data["callbacks"][service]).get("doc") or service)
        out += ["", ""] + _protocol(f"{camel(service)}Callbacks", f"What a client of {interface.name} answers as its "
                                    f"service `{service}` (each call back `{service}.<op>` on the wire): {doc}", ops)
    if typed and any(op.feed for op in served.values()):
        out += ["", "", "def _typed_items(kind: Any, feed: Any) -> Iterator[Any]:",
                '    """A feed\'s items, each made `kind` again; the feed closed once no longer read."""',
                "    try:", "        for item in feed:", "            yield typed(kind, item)", "    finally:",
                "        feed.close()"]
    clients = [("", "Client", "rpc.Client", "rpc.Feed[{}]")]
    if async_client:
        clients.append(("await ", "AsyncClient", "aio.AsyncClient", "aio.AsyncFeed"))
    for aware, cls, rpc_cls, feed_cls in clients:
        out += ["", "", f"class {cls}:"]
        out += _doc(f"{interface.name}'s ops, typed, over {rpc_cls}" + (" (connected on its first call)" if aware
                                                                         else "") +
                    (": its values made JSON and back" if typed else "") + ".", 4)
        out += ["", f"    def __init__(self, link: {rpc_cls}) -> None:", "        self.rpc = link"]
        for op in served.values():
            if op.feed:
                answer = f"Iterator[{py(op.returns)}]" if typed else feed_cls.format(py(op.returns))
            else:
                answer = "None" if op.tell else py(op.returns)
            extra = [] if op.tell else ["timeout: Optional[float] = None"]
            out += [""] + _signature(op, "async " if aware else "", answer, extra)
            out += _doc(op.doc, 8)
            out += _call_lines(op, aware, typed)
    out += ["", "", "def connect(path: str, **options: Any) -> Client:",
            f'    """A Client of the {interface.name} server at `path`, connected (client.py\'s options)."""',
            "    return Client(rpc.connect(path, interface=INTERFACE, version=VERSION, errors=ERRORS, **options))", ""]
    if async_client:
        out += ["", "def aconnect(path: str, **options: Any) -> AsyncClient:",
                f'    """An AsyncClient of the {interface.name} server at `path`, connected on its first call (aio.py\'s '
                'options)."""',
                "    return AsyncClient(aio.AsyncClient(path, interface=INTERFACE, version=VERSION, errors=ERRORS, "
                "**options))", ""]
    text = "\n".join(out)
    used = [n for n in TYPING if re.search(rf"\b{n}\b", text.replace(TYPING_LINE, "").replace(
        "from typing import NotRequired, TypedDict", "").replace("from typing_extensions import NotRequired, "
                                                                  "TypedDict", ""))]
    if any("fields" in k and not k.get("class") for k in types.values()):
        used = [n for n in used if n not in ("NotRequired", "TypedDict")]
    line = f"from typing import {', '.join(used)}"
    if len(line) > WIDTH:
        line = "\n".join(_wrapped("from typing import (", used, ")", len("from typing import (")))
    if typed:
        wanted = [n for n in ("Base", "new_dict", "new_list", "plain", "typed") if
                  re.search(rf"\b{n}\b", text.replace(VALUES_LINE.format(values), ""))]
        text = text.replace(VALUES_LINE.format(values), f"from {values} import {', '.join(wanted)}")
    return text.replace(TYPING_LINE, line)


# -------------------------------------------------------------------------------------------- TypeScript


def ts(expr: Any) -> str:
    if isinstance(expr, str):
        return TS.get(expr, expr)
    expr = cast(Dict[str, Any], expr)
    if "optional" in expr:
        return f"{ts(expr['optional'])} | null"
    if "list" in expr:
        inner = ts(expr["list"])
        return f"({inner})[]" if "|" in inner else f"{inner}[]"
    if "tuple" in expr:
        return "[" + ", ".join(ts(e) for e in expr["tuple"]) + "]"
    if "map" in expr:
        return f"Record<string, {ts(expr['map'])}>"
    if "either" in expr:
        return " | ".join(ts(e) for e in expr["either"])
    raise ValueError(f"not a type expression: {expr!r}")


def _ts_doc(text: str, indent: str) -> List[str]:
    lines = textwrap.wrap((text or "").replace("*/", "* /"), WIDTH - len(indent) - 3, break_long_words=False,
                          break_on_hyphens=False)
    if not lines:
        return []
    if len(lines) == 1 and len(lines[0]) + len(indent) + 7 <= WIDTH:
        return [f"{indent}/** {lines[0]} */"]
    return [f"{indent}/** {lines[0]}"] + [f"{indent} * {line}" for line in lines[1:]] + [f"{indent} */"]


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", name) else _q(name)


def _ts_types(interface: Interface, indent: str = "\t", open_extra: bool = False) -> List[str]:
    """Its types as TypeScript: each record an interface of its fields (one that may be left out optional, `?`; one
    that may be null `| null`), an enum its values, a union of records its members, each naming itself by its tag.
    `open_extra`: a record's other keys `unknown` whatever its "extra" says (where a key it names is of another type)."""
    out: List[str] = []
    for name, kind in interface.types.items():
        out.append("")
        out += _ts_doc(str(kind.get("doc") or ""), "")
        if "alias" in kind:
            out.append(f"export type {name} = {ts(kind['alias'])};")
        elif "enum" in kind:
            out.append(f"export type {name} = {' | '.join(_q(v['value']) for v in kind['enum'])};")
        elif "union" in kind:
            out.append(f"export type {name} = {' | '.join(kind['union'])};")
        else:
            out.append(f"export interface {name} {{")
            if kind.get("tag"):
                out.append(f"{indent}tag: {_q(kind['tag'])};")
            for f in kind["fields"]:
                out += _ts_doc(str(f.get("doc") or ""), indent)
                out.append(f"{indent}{_key(f['name'])}{'?' if f.get('optional') else ''}: {ts(f['type'])};")
            if "extra" in kind:
                out.append(f"{indent}[key: string]: {'unknown' if open_extra else ts(kind['extra'])};")
            out.append("}")
    return out


def _extra_clashes(interface: Interface) -> bool:
    """Whether a record's other keys (its "extra") are of a type one of its named fields is not: then every record's
    other keys are written `unknown` (TypeScript holds each named field to an index signature's type)."""
    for kind in interface.types.values():
        extra = kind.get("extra")
        if extra is None or ts(extra) == "unknown":
            continue
        fields: List[Dict[str, Any]] = kind.get("fields") or []
        if any(ts(f["type"]) != ts(extra) or f.get("optional") for f in fields):
            return True
    return False


def typescript_types_made(interface: Interface) -> str:
    """Its types alone, as TypeScript (`_ts_types`): for a package that reads its answers (no client)."""
    out = [f"// {interface.name} {interface.version}'s types, as its answers carry them in JSON: GENERATED from "
           f"{_rel(interface)}",
           "// by `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it "
           "is stale).",
           "// Each record an interface of its fields: one that may be left out optional (`?`), one that may be null",
           "// `| null`; an enum its values; a union of records its members, each naming itself by its `tag`."]
    out += _ts_types(interface, "  ", open_extra=True)
    return "\n".join(out) + "\n"


def typescript_made(interface: Interface, out_path: str) -> str:
    rel = os.path.relpath(CLIENT_TS, os.path.dirname(os.path.abspath(out_path)))
    rel = rel if rel.startswith(".") else "./" + rel
    cls = f"{camel(interface.name)}Client"
    out = [f"// {interface.name} {interface.version}'s client and types: GENERATED from {_rel(interface)} by",
           "// `python -m lighthouse.utils.rpc.generate` -- not edited by hand (`--check`, and its test, fail when it is",
           "// stale). Plain TypeScript over client.ts's RpcClient (Node and Bun, no dependencies).",
           "",
           f'import {{ type CallOptions, type ClientOptions, RpcClient, type RpcFeed }} from "{rel}";',
           "",
           f"export const INTERFACE = {_q(interface.name)};",
           f"export const VERSION = {_q(interface.version)};"]
    out += _ts_types(interface, "\t", open_extra=_extra_clashes(interface))
    for op in interface.ops.values():
        out += ["", f"/** {op.name}'s arguments. */", f"export interface {camel(op.name)}Args {{"]
        for p in op.params:
            out += _ts_doc(p.doc, "\t")
            out.append(f"\t{_key(p.name)}{'' if p.default is REQUIRED else '?'}: {ts(p.type)};")
        out.append("}")
    out.append("")
    out += _ts_doc(f"{interface.name}'s ops, typed, over client.ts's RpcClient: `{cls}.connect(path)`, connected on "
                   "its first call. A call resolves with its answer, or rejects with an RpcError of the kind it is "
                   "answered with.", "")
    out += [f"export class {cls} {{", "\treadonly rpc: RpcClient;", "",
            "\tconstructor(rpc: RpcClient) {", "\t\tthis.rpc = rpc;", "\t}", "",
            f"\tstatic connect(path: string, options: ClientOptions = {{}}): {cls} {{",
            f"\t\treturn new {cls}(new RpcClient(path, {{ ...options, interface: INTERFACE, version: VERSION }}));",
            "\t}"]
    for op in interface.ops.values():
        required = any(p.default is REQUIRED for p in op.params)
        args_type = f"{camel(op.name)}Args"
        args = f"args: {args_type}" + ("" if required else " = {}")
        headers = [f"{h}: args.{getattr(op, h)} ?? undefined" for h in ("key", "lane") if getattr(op, h)]
        options = "{ " + ", ".join([*headers, "...options"]) + " }" if headers else "options"
        out.append("")
        out += _ts_doc(op.doc, "\t")
        if op.tell:
            out += [f"\t{op.name}({args}, options: CallOptions = {{}}): Promise<void> {{",
                    f"\t\treturn this.rpc.tell({_q(op.name)}, args, {options});", "\t}"]
        elif op.feed:
            item = ts(op.returns)
            out += [f"\t{op.name}({args}, options: CallOptions = {{}}): Promise<RpcFeed<{item}>> {{",
                    f"\t\treturn this.rpc.feed({_q(op.name)}, args, {options}) as Promise<RpcFeed<{item}>>;", "\t}"]
        else:
            answer = ts(op.returns)
            out += [f"\t{op.name}({args}, options: CallOptions = {{}}): Promise<{answer}> {{",
                    f"\t\treturn this.rpc.call({_q(op.name)}, args, {options}) as Promise<{answer}>;", "\t}"]
    out.append("}")
    from .errors import KINDS
    mine = [k for k in interface.errors if k not in KINDS]
    out += ["", "/** Its own errors' kinds (beside rpc's: client.ts's RpcError.kind). */",
            "export const ERRORS = [" + ", ".join(_q(k) for k in mine) + "] as const;", ""]
    return "\n".join(out)


# -------------------------------------------------------------------------------------------- the files


def outputs(interface: Interface) -> Dict[str, str]:
    """{path: its text} of what the interface's "generated" names, beside its file."""
    where = cast(Dict[str, Any], interface.data.get("generated") or {})
    base = os.path.dirname(interface.path or ".")
    out: Dict[str, str] = {}
    if where.get("python"):
        out[os.path.normpath(os.path.join(base, where["python"]))] = python_made(interface)
    given: Any = where.get("typescript") or []
    for each in (cast(List[Any], given) if isinstance(given, list) else [given]):
        spec: Dict[str, Any] = cast(Dict[str, Any], each) if isinstance(each, dict) else {"file": each}
        path = os.path.normpath(os.path.join(base, str(spec["file"])))
        out[path] = typescript_made(interface, path) if spec.get("client", True) is not False else \
            typescript_types_made(interface)
    return out


def main(argv: Sequence[str] = ()) -> int:
    argv = list(argv) or sys.argv[1:]
    check = "--check" in argv
    files = [a for a in argv if a != "--check"]
    if not files:
        print("usage: python -m lighthouse.utils.rpc.generate <interface.json> ... [--check]", file=sys.stderr)
        return 2
    stale = False
    for name in files:
        interface = Interface.load(name)
        for path, text in outputs(interface).items():
            if check:
                try:
                    with open(path, encoding="utf-8") as fh:
                        now = fh.read()
                except FileNotFoundError:
                    now = None
                if now != text:
                    print(f"{path} is not what {name} makes: python -m lighthouse.utils.rpc.generate {name}",
                          file=sys.stderr)
                    stale = True
            else:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
                print(f"wrote {path}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
