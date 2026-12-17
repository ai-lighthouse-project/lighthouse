"""The settings files' text edited in place (DESIGN.md, 3.11: writes keep comments and other lines), as the two writers
of config.toml have always edited it -- each moved here as it was. Standard library only; no file is opened here.

    set_keys(lines, table, values)   ag's home's (`ag model`): keys of [table] set, removed or left, each line's comment
                                     kept, a missing table added after its parent's keys
    set_key(text, section, key, value)   AgentAPI's (`set_defaults`): one key set, its comment kept, a missing section
                                     added at the end
    drop_key(text, section, key)     (step 43, I4) one key's line removed from [section], the rest kept (shared.py's)
    toml_value(v)                    a value as TOML writes it (ag's: a group's file); toml_scalar(v): AgentAPI's
"""

import json
import re
from typing import Any, Dict, Iterator, List, Optional, Tuple, cast

from . import files
from .errors import ConfigError

_HEADER = re.compile(r"^\s*\[\s*([^\]]+?)\s*\]\s*(#.*)?$")


def toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(toml_value(x) for x in cast(List[Any], v)) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(x)}" for k, x in cast(Dict[str, Any], v).items()) + " }"
    raise ConfigError(f"cannot write {v!r} to TOML")


def set_keys(lines: List[str], table: str, values: Dict[str, Optional[str]]) -> List[str]:
    """`lines` of a TOML file with keys of `[table]` set to strings (None: as it is; "": the key's line removed),
    touching nothing else: a key's line keeps its comment, a new key goes after the table's header (or its last key),
    and a missing table is added after its parent's keys, or at the end."""
    lines = list(lines)
    headers = [(i, m.group(1)) for i, l in enumerate(lines) for m in [_HEADER.match(l)] if m]
    start = next((i for i, name in headers if name == table), None)
    if start is None:
        if not any(v for v in values.values()):
            return lines
        parent = table.rsplit(".", 1)[0]
        at = next((i for i, name in headers if name == parent), None)
        if at is None:
            pos = len(lines)
        else:
            pos = next((i for i, _ in headers if i > at), len(lines))
            while pos > at + 1 and not lines[pos - 1].strip():
                pos -= 1
        lines[pos:pos] = ["", f"[{table}]"]
        start = pos + 1
    for key, value in values.items():
        if value is None:
            continue
        end = next((i for i, _ in _headers_after(lines, start)), len(lines))
        pattern = re.compile(rf"^(\s*{re.escape(key)}\s*=\s*)(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^#\s]*)(\s*#.*)?$")
        found = next((i for i in range(start + 1, end) if pattern.match(lines[i])), None)
        if value == "":
            if found is not None:
                del lines[found]
            continue
        quoted = json.dumps(value)
        if found is not None:
            m = pattern.match(lines[found])
            assert m is not None
            line, comment = m.group(1) + quoted, (m.group(3) or "").strip()
            if comment:                                          # the comment where it was, if it fits
                line += " " * max(1, m.start(3) + len(m.group(3)) - len(m.group(3).lstrip()) - len(line)) + comment
            lines[found] = line
        else:
            keys = [i for i in range(start + 1, end) if re.match(r"^\s*[A-Za-z0-9_-]+\s*=", lines[i])]
            lines.insert((keys[-1] if keys else start) + 1, f"{key} = {quoted}")
    return lines


def _headers_after(lines: List[str], start: int) -> Iterator[Tuple[int, str]]:
    return ((i, m.group(1)) for i in range(start + 1, len(lines)) for m in [_HEADER.match(lines[i])] if m)


def toml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(toml_scalar(v) for v in cast(List[Any], value)) + "]"
    if isinstance(value, str):
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return str(value)


def header(line: str) -> Optional[str]:
    s = line.strip()
    if s.startswith("[") and not s.startswith("[[") and "]" in s:
        return s[1:s.index("]")].strip()
    return None


def value_end(rest: str) -> int:
    """Where the value that starts `rest` ends: before the first `#` that leaves a value on its own (a `#` inside a
    string does not), else the end."""
    at = rest.find("#")
    while at != -1:
        if not files.problem("x = " + rest[:at]):
            return at
        at = rest.find("#", at + 1)
    return len(rest)


def set_key(text: str, section: str, key: str, value: Any) -> str:
    """`text` with `key` in [section] set to `value`: its line's value replaced, its comment kept; a line added under
    the section's header when it has none, the section added at the end when the file has none."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if header(line) == section), None)
    if start is None:
        return text.rstrip("\n") + f"\n\n[{section}]\n{key} = {toml_scalar(value)}\n"
    end = next((i for i in range(start + 1, len(lines)) if header(lines[i]) is not None), len(lines))
    for i in range(start + 1, end):
        head, eq, rest = lines[i].partition("=")
        if eq and head.strip() == key and not head.lstrip().startswith("#"):
            cut = value_end(rest)
            comment = rest[cut:]
            new = f"{head.rstrip()} = {toml_scalar(value)}"
            lines[i] = new + ((" " * max(1, len(head) + 1 + cut - len(new)) + comment.lstrip()) if comment.strip() else "")
            return "\n".join(lines) + "\n"
    lines.insert(start + 1, f"{key} = {toml_scalar(value)}")
    return "\n".join(lines) + "\n"


def drop_key(text: str, section: str, key: str) -> str:
    """`text` without `key`'s line in [section] (a value on one line, as `set_key` writes it): the rest as it was; `text`
    itself where it has none."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if header(line) == section), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines)) if header(lines[i]) is not None), len(lines))
    for i in range(start + 1, end):
        head, eq, _rest = lines[i].partition("=")
        if eq and head.strip() == key and not head.lstrip().startswith("#"):
            del lines[i]
            return "\n".join(lines) + "\n"
    return text
