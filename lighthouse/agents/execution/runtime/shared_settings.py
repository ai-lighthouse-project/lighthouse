"""The settings every Lighthouse instance of one server shares (DESIGN.md, step 43, I4; execution's, as instances.py: the
settings package opens the files, this keeps them in step with the server's database): config.toml's keys that say how
a group is run -- SHARED -- and each group's file, groups/<g>.toml, kept in the server's agents.db (`shared_settings`),
so every instance runs a group by the same rules. Each instance's files stay what every reader reads, as before: this
module keeps them in step with the server's rows -- an instance's change pushed there, another's written into its files
-- so nothing else changes, and code of before (a rollback) finds them current.

What stays each instance's own, in its own file and never in the database (PER_INSTANCE): what names a path or a port on
its machine, or runs code there -- [harnesses.*] whole (commands, hook ports, log and trace folders, and `env`, which
can hold an API key: no secret goes into a database every instance reads), [agents] trust_folders, [platform], [context]
workers, [context.model]'s api_base/url, key_env, class, file, module, log_prompts and options, [context.policies.*],
and plugins/ -- and every key SHARED does not name.

    sharing(home)        whether `home` shares its settings: an instance of a split home's server. A whole home -- its
                         own server's only instance -- keeps its files alone, as before.
    switch(home)         an instance's first sync: what the server has not yet taken from its files (the first instance
                         to switch gives them), else the server's written into its files -- a file of its that differed
                         kept beside it as <file>.before-shared, and said: no setting is lost
    sync(home)           this instance's changes since it last synced pushed (a key it changed wins over the server's
                         where both did), then the server's newer ones written into its files -> what it did, in words
    WATCH                how often the agent service syncs (process.py's `_watch_settings`)

What this instance last took from the server or gave it -- each name's version, body and its file's mtime and size --
is kept in its home's STATE file: a file that changed since is this instance's own change, to push.
"""

import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple, cast

from lighthouse.agents import db
from lighthouse.agents.settings import files
from lighthouse.agents.settings.text import drop_key, set_key

TABLE = "shared_settings"

db.table(TABLE, """CREATE TABLE IF NOT EXISTS shared_settings (
    name        TEXT PRIMARY KEY,
    body        TEXT NOT NULL,
    version     INTEGER NOT NULL,
    written_at  REAL NOT NULL,
    written_by  TEXT NOT NULL
)""")

#: config.toml's keys every instance shares, by section: how a group is run, what a new one gets, where an agent starts.
SHARED: Dict[str, Tuple[str, ...]] = {
    "context": ("policy",),
    "context.model": ("model", "max_context_tokens", "format"),
    "groups": ("context_sources",),
    "start": ("group", "harness", "detach_key"),
    "agents": ("chat", "subagents"),
}
CONFIG = "config"               # the row of config.toml's SHARED keys (its body: their values, JSON)
GROUP = "group/"                # a group's row: "group/<key>" (its body: the file's text)
STATE = "settings_shared.json"  # in the instance's home
BEFORE = ".before-shared"
WATCH = 1.0


def sharing(home: str) -> bool:
    from lighthouse.core import home as homes
    return homes.is_instance(home)


# ---------------------------------------------------------------- config.toml's shared keys


def _section(cfg: Dict[str, Any], dotted: str) -> Optional[Dict[str, Any]]:
    at: Any = cfg
    for part in dotted.split("."):
        at = cast(Dict[str, Any], at).get(part) if isinstance(at, dict) else None
    return cast(Dict[str, Any], at) if isinstance(at, dict) else None


def shared_values(text: str) -> Dict[str, Dict[str, Any]]:
    """config.toml's SHARED keys that `text` sets, by section (a ValueError where it is not TOML)."""
    cfg = files.parse(text)
    out: Dict[str, Dict[str, Any]] = {}
    for section, keys in SHARED.items():
        table = _section(cfg, section) or {}
        got = {k: table[k] for k in keys if k in table}
        if got:
            out[section] = got
    return out


def with_values(text: str, values: Dict[str, Dict[str, Any]]) -> str:
    """`text` with its SHARED keys as `values` says -- each set (its comment kept), or removed where `values` has none --
    everything else as it was; `text` itself where nothing differs."""
    try:
        now = shared_values(text)
    except ValueError:
        now = {}
    for section, keys in SHARED.items():
        for key in keys:
            want = (values.get(section) or {}).get(key, _NONE)
            have = (now.get(section) or {}).get(key, _NONE)
            if _same(want, have):
                continue
            text = drop_key(text, section, key) if want is _NONE else set_key(text, section, key, want)
    return text


class _None:
    pass


_NONE: Any = _None()


def _same(a: Any, b: Any) -> bool:
    if a is _NONE or b is _NONE:
        return a is b
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _merged(server: Dict[str, Dict[str, Any]], before: Dict[str, Dict[str, Any]],
            mine: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The server's values, with each key this instance changed since `before` as this instance has it."""
    out = {s: dict(v) for s, v in server.items()}
    for section, keys in SHARED.items():
        for key in keys:
            was = (before.get(section) or {}).get(key, _NONE)
            now = (mine.get(section) or {}).get(key, _NONE)
            if _same(was, now):
                continue
            if now is _NONE:
                (out.get(section) or {}).pop(key, None)
            else:
                out.setdefault(section, {})[key] = now
    return {s: v for s, v in out.items() if v}


# ---------------------------------------------------------------- the instance's files and what it last synced


def _paths(home: str) -> Dict[str, str]:
    """Each shared setting's file in `home`, by its row's name: config.toml, and every group's file."""
    from lighthouse.core import home as homes
    out = {CONFIG: files.config_file(home)}
    folder = os.path.join(home, homes.GROUPS)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        names = []
    for n in names:
        if n.endswith(files.GROUP) and not n.startswith("."):
            out[GROUP + n[:-len(files.GROUP)]] = os.path.join(folder, n)
    return out


def _group_path(home: str, name: str) -> str:
    from lighthouse.core import home as homes
    return os.path.join(home, homes.GROUPS, name[len(GROUP):] + files.GROUP)


def _stat(path: str) -> Optional[List[float]]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_mtime_ns, st.st_size]


def _load_state(home: str) -> Optional[Dict[str, Any]]:
    try:
        with open(os.path.join(home, STATE), encoding="utf-8") as fh:
            got: Any = json.load(fh)
        return cast(Dict[str, Any], got) if isinstance(got, dict) else None
    except (OSError, ValueError):
        return None


def _save_state(home: str, state: Dict[str, Any]) -> None:
    path = os.path.join(home, STATE)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _body_of(name: str, text: str) -> str:
    return json.dumps(shared_values(text), sort_keys=True) if name == CONFIG else text


def _write_file(path: str, name: str, body: str) -> None:
    """The server's `body` written into the instance's file at `path` (config.toml: its SHARED keys alone)."""
    if name == CONFIG:
        now = files.text(path) or ""
        new = with_values(now, json.loads(body))
        if new != now:
            files.write_whole(path, new)
    else:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if files.text(path) != body:
            files.write_whole(path, body)


def _keep_beside(path: str) -> str:
    """`path` copied beside it as <path>.before-shared (a later one with its time after) -> the copy's path."""
    kept = path + BEFORE
    if os.path.exists(kept):
        kept = f"{path}{BEFORE}-{time.strftime('%Y%m%d-%H%M%S')}"
    files.copy(path, kept)
    return kept


def _differs(name: str, a: str, b: str) -> List[str]:
    """What differs between two bodies of `name`, in words: config's keys, else the file whole."""
    if name != CONFIG:
        return ["its text"] if a != b else []
    va: Dict[str, Dict[str, Any]] = json.loads(a)
    vb: Dict[str, Dict[str, Any]] = json.loads(b)
    return [f"[{s}] {k}" for s, keys in SHARED.items() for k in keys
            if not _same((va.get(s) or {}).get(k, _NONE), (vb.get(s) or {}).get(k, _NONE))]


# ---------------------------------------------------------------- switch and sync


def _me() -> str:
    from lighthouse.agents.execution.runtime import agents
    return agents.own_instance or ""


def switch(home: str) -> List[str]:
    """(module doc) -> what it did, in words ([] for nothing)."""
    if not sharing(home):
        return []
    said: List[str] = []
    local: Dict[str, Tuple[str, str]] = {}               # name: (path, body)
    for name, path in _paths(home).items():
        text = files.text(path)
        if text is None:
            continue
        try:
            local[name] = (path, _body_of(name, text))
        except ValueError as exc:
            said.append(f"{path} is not TOML ({exc}): kept as it is, the server's written over it")
            local[name] = (path, "")
    now = time.time()
    with db.transaction(TABLE) as conn:
        rows = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT name, body, version FROM shared_settings")}
        for name, (_path, body) in local.items():
            if name not in rows and body != "":
                conn.execute("INSERT INTO shared_settings (name, body, version, written_at, written_by) "
                             "VALUES (?, ?, 1, ?, ?)", (name, body, now, _me()))
                rows[name] = (body, 1)
                said.append(f"{name}: given to the server")
    state: Dict[str, Any] = {}
    for name, (body, version) in rows.items():
        path = local[name][0] if name in local else (files.config_file(home) if name == CONFIG
                                                       else _group_path(home, name))
        mine = local.get(name, (path, None))[1]
        if mine is not None and mine != body:
            kept = _keep_beside(path)
            what = ", ".join(_differs(name, mine, body)) if mine else "its text"
            said.append(f"{name}: this instance's differed from the server's ({what}): kept as {kept}, the server's "
                        "written in its place")
        if name == CONFIG and not os.path.exists(path):
            continue                                       # (no config.toml yet: written as it is made, at its sync)
        _write_file(path, name, body)
        state[name] = {"version": version, "body": body, "stat": _stat(path)}
    _save_state(home, state)
    return said


def sync(home: str) -> List[str]:
    """(module doc) -> what it did, in words ([] for nothing)."""
    if not sharing(home):
        return []
    state = _load_state(home)
    if state is None:
        return switch(home)
    said: List[str] = []
    changed = False
    # this instance's own changes, pushed
    for name, path in _paths(home).items():
        st = _stat(path)
        kept = state.get(name)
        if kept is not None and kept.get("stat") == st:
            continue
        text = files.text(path)
        if text is None:
            continue
        try:
            body = _body_of(name, text)
        except ValueError:
            continue                                       # (a file mid-edit, not TOML: its next change pushed)
        if kept is not None and kept.get("body") == body:
            kept["stat"] = st
            changed = True
            continue
        with db.transaction(TABLE) as conn:
            row = conn.execute("SELECT body, version FROM shared_settings WHERE name = ?", (name,)).fetchone()
            if row is not None and kept is None:            # a file new here the server has already (config.toml made
                server, version = row[0], int(row[1])       # from its template): the server's, as at a switch
                new = server
            elif row is None:
                new, version = body, 1
                conn.execute("INSERT INTO shared_settings (name, body, version, written_at, written_by) "
                             "VALUES (?, ?, ?, ?, ?)", (name, new, version, time.time(), _me()))
            else:
                server, at = row[0], int(row[1])
                if kept is not None and at != kept.get("version") and name == CONFIG:
                    new = json.dumps(_merged(json.loads(server), json.loads(kept["body"]), json.loads(body)),
                                     sort_keys=True)           # (both changed it: each key as its last changer has it)
                else:
                    new = body
                version = at + 1
                conn.execute("UPDATE shared_settings SET body = ?, version = ?, written_at = ?, written_by = ? "
                             "WHERE name = ?", (new, version, time.time(), _me(), name))
        if new != body:
            if kept is None:
                said.append(f"{name}: this instance's new file differed from the server's ("
                            f"{', '.join(_differs(name, body, new))}): kept as {_keep_beside(path)}, the server's "
                            "written in its place")
            _write_file(path, name, new)
        state[name] = {"version": version, "body": new, "stat": _stat(path)}
        if kept is not None or new == body and row is None:
            said.append(f"{name}: this instance's change given to the server (version {version})")
        changed = True
    # the server's newer ones, written into this instance's files
    with db.reading() as conn:
        rows: List[Tuple[str, int]] = [] if conn is None or not db.has(conn, TABLE) else [
            (str(r[0]), int(r[1])) for r in conn.execute("SELECT name, version FROM shared_settings")]
    newer = [n for n, v in rows if cast(Dict[str, Any], state.get(n) or {}).get("version") != v]
    if newer:
        with db.reading() as conn:
            assert conn is not None
            got = {r[0]: (r[1], r[2]) for r in conn.execute(
                "SELECT name, body, version FROM shared_settings WHERE name IN (%s)" % ",".join("?" * len(newer)),
                newer)}
        paths = _paths(home)
        for name, (body, version) in got.items():
            path = paths.get(name) or (files.config_file(home) if name == CONFIG else _group_path(home, name))
            if name == CONFIG and not os.path.exists(path):
                continue
            kept = state.get(name)
            if kept is not None and kept.get("stat") != _stat(path):
                continue                                   # (changed here meanwhile: pushed at the next sync, merged)
            _write_file(path, name, body)
            state[name] = {"version": version, "body": body, "stat": _stat(path)}
            said.append(f"{name}: the server's version {version} written into this instance's file")
            changed = True
    if changed:
        _save_state(home, state)
    return said
