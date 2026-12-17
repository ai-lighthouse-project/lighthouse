"""Values as JSON takes them, and back (DESIGN.md, "AgentAPI"): the model's dataclasses turn into JSON-ready values
(`to_dict`, `plain`) and are made again from them (`from_dict`, `typed`), nested dataclasses and enums included --
dataclasses as objects, enums as their values, tuples as lists, bytes as base64 text (a terminal's output, an image). A
dataclass that is one of several a value may be (a Union of them: the application's GroupChange) names itself with its
class's TAG, as the object's "tag", which `typed` picks the class by. Standard library only."""

import base64
import collections.abc
import dataclasses
import enum
import functools
import types
import typing
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple, TypeGuard, cast


#: A field's empty list or dict, made anew for each record (`field(default_factory=new_list)`): `list` and `dict`
#: themselves, typed for the checks (a field's own type says what they hold).
new_list = cast(Callable[[], List[Any]], list)
new_dict = cast(Callable[[], Dict[Any, Any]], dict)


class Base:
    """Turned into JSON-ready values (`to_dict`) and back (`from_dict`), nested dataclasses and enums included."""

    def to_dict(self) -> Dict[str, Any]:
        return _plain(self)

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> Any:
        return _typed(cls, value)


_type_of = cast(Callable[[Any], Any], type)       # (a value's exact type, any)

#: An empty JSON object, read only: what `value.get(key) or NO_OBJECT` reads a key of where there is none.
NO_OBJECT: Mapping[str, Any] = types.MappingProxyType({})

#: A JSON object as it crosses a boundary untyped by design (a payload as stored, the wire's object, a harness's or the
#: supervisor's JSON): its keys text, its values any JSON.
JsonObject = Dict[str, Any]


def as_object(value: Any) -> Optional[Dict[str, Any]]:
    """`value` where it is a JSON object (a dict), else None: a JSON value read as an object, typed."""
    return cast(Dict[str, Any], value) if isinstance(value, dict) else None


def as_list(value: Any) -> Optional[List[Any]]:
    """`value` where it is a JSON array (a list), else None."""
    return cast(List[Any], value) if isinstance(value, list) else None


def is_object(value: Any) -> TypeGuard[Dict[str, Any]]:
    """Whether `value` is a JSON object (a dict) -- `isinstance(value, dict)`, read by the checks as one of text keys."""
    return isinstance(value, dict)


def is_list(value: Any) -> TypeGuard[List[Any]]:
    """Whether `value` is a JSON array (a list) -- `isinstance(value, list)`, typed for the checks."""
    return isinstance(value, list)


#: The values JSON holds as they are, by their exact type: most of what a large answer holds (the home's read).
PLAIN_TYPES = frozenset((str, int, float, bool, type(None)))


def _plain(value: Any) -> Any:
    kind = _type_of(value)                                 # the commonest first, by their exact type: the same answer
    if kind in PLAIN_TYPES:
        return value
    if kind is dict:
        return {k: _plain(v) for k, v in value.items()}
    if kind is list:
        return [_plain(v) for v in value]
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(value).decode("ascii")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        names, tag = _fields(kind)                         # (TAG: one of a Union's, module doc)
        made = {n: _plain(getattr(value, n)) for n in names}
        return {"tag": tag, **made} if tag else made
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in cast(Sequence[Any], value)]
    if isinstance(value, collections.abc.Mapping):
        return {k: _plain(v) for k, v in cast(Mapping[Any, Any], value).items()}
    return value


@functools.lru_cache(maxsize=None)
def _fields(kind: Any) -> Tuple[Tuple[str, ...], Any]:
    """A dataclass's fields' names, in order, and its TAG, worked out once."""
    names: Tuple[str, ...] = tuple(f.name for f in dataclasses.fields(kind))
    return names, getattr(kind, "TAG", None)


@functools.lru_cache(maxsize=None)
def _record(kind: Any) -> Tuple[Dict[str, Any], FrozenSet[str]]:
    """A dataclass's fields' types and names, worked out once: a call's answer may hold thousands of its records."""
    names: FrozenSet[str] = frozenset(f.name for f in dataclasses.fields(kind))
    return typing.get_type_hints(kind), names


def _typed(kind: Any, value: Any) -> Any:
    """`value`, as JSON gave it, made `kind` again."""
    if value is None or kind is Any:
        return value
    origin, args = typing.get_origin(kind), typing.get_args(kind)
    if origin is typing.Union:                                  # Optional[X]; one of several, by its tag
        inner = [a for a in args if a is not type(None)]
        if len(inner) == 1:
            return _typed(inner[0], value)
        tagged: Dict[Any, Any] = {getattr(a, "TAG", None): a for a in inner if dataclasses.is_dataclass(a)}
        said: Any = value
        if isinstance(said, dict) and cast(Dict[str, Any], said).get("tag") in tagged:
            return _typed(tagged[cast(Dict[str, Any], said)["tag"]], value)
        return value
    if origin in (list, List, collections.abc.Sequence):
        return [_typed(args[0], v) for v in value] if args else list(value)
    if origin in (tuple, Tuple):
        if len(args) == 2 and args[1] is Ellipsis:              # Tuple[X, ...]: any number of X
            return tuple(_typed(args[0], v) for v in value)
        return tuple(_typed(a, v) for a, v in zip(args, value)) if args else tuple(value)
    if origin in (dict, Dict, collections.abc.Mapping):
        if len(args) != 2 or args[1] is Any:
            return dict(value)
        return {k: _typed(args[1], v) for k, v in value.items()}
    if kind is bytes:
        return base64.b64decode(value)
    if isinstance(kind, type) and issubclass(kind, enum.Enum):
        return kind(value)
    if isinstance(kind, type) and dataclasses.is_dataclass(kind):
        hints, names = _record(kind)
        return kind(**{k: _typed(hints[k], v) for k, v in value.items() if k in names})
    return value


plain = _plain          # a value as JSON takes it, by what it is


typed = _typed          # a value JSON gave, made the type it is declared as again
