"""`lighthouse migrate-galaxia` (DESIGN.md, "Lighthouse, not Galaxia"): this machine's Lighthouse folders from before the
rename -- ~/.galaxia, ~/.galaxia-server, ~/.galaxia-clients, ~/.galaxia-node*, ~/.galaxia-standby* -- moved to their
names now (~/.lighthouse, ...), once, offline, and the fields Lighthouse reads that name them, or name its own app or code
by their names of before, said as now. Nothing else is touched: no history, no one's words, no name a person gave.

    lighthouse migrate-galaxia [--dry-run] [--user DIR]
    python3 migrate_galaxia.py [--dry-run] [--user DIR]     # the same file, standard library only (Python 3.9 or newer):
                                                            # where no Lighthouse is installed, e.g. a VM, through its
                                                            # reach: ssh vm python3 - --dry-run < migrate_galaxia.py

--user DIR: the folder the folders are in (~ by default). --dry-run: the preflight and what a run would change, said.

Every machine of one Lighthouse is migrated in the same stop, each by its own run, after the code since the rename is in
place everywhere (it speaks to no process of before: its sockets', settings', headers' and routes' names changed). A
record here of another machine's folder (a node's home, a standby's) is said by the name that machine's run moves it to;
the run lists the machines named so.

1. PREFLIGHT, before anything moves -- refused, naming each, where:
   - anything of Lighthouse's runs here: a lock in one of the folders held (the supervisor's, the agent service's, the
     log service's); the run holds them all itself from here on, so nothing starts meanwhile;
   - a folder and its name now are both there, or a file or folder below one and its name now (galaxia.db and
     lighthouse.db, apps/galaxia and apps/lighthouse, a copy's queue folder by its key before and now);
   - a change would meet a value there already: an id a key holds (a row of Lighthouse's own app beside one of its name
     now, in instance_apps, connected_apps, connected_launches, items), a JSON key beside its name now (an instance's, a
     manifest's, a record's keys by app), the column instance_apps.galaxia beside instance_apps.lighthouse.
2. MOVE each folder (a rename: nothing copied; a -code checkout moved, never read).
3. THE FIELDS, below each folder, each change made whole or not at all (a file written beside and moved over; a
   database's changes in one transaction):
   - files: galaxia.db (the platform's database: -wal and -shm with it) -> lighthouse.db; apps/galaxia (Lighthouse's own
     app's folder: its data, its agent's) -> apps/lighthouse; the scripts Lighthouse wrote in a bin/ folder (galaxia,
     galaxia-python) -> their names now, running lighthouse; run/galaxia.sock, a socket nothing serves, removed;
   - lighthouse.db: the column instance_apps.galaxia -> lighthouse (its primary key's); Lighthouse's own app's id,
     "galaxia" -> "lighthouse", in grants.app, home_instances.app, own_agents.app, instance_apps.app,
     connected_apps.name, connected_launches.name and an app instance's item ("galaxia:<id>" in items.item);
     home_instances.instance: its "app", its "galaxia" key (the instance that opened it) -> "lighthouse", its "folder"
     where that moved; a manifest kept (instance_apps, connected_apps): its "galaxia" key (the protocol it needs) ->
     "lighthouse", and Lighthouse's own app's "name"; connected_launches.launch: its paths that moved;
   - agents/agents.db: sessions.cwd and instances.home where they moved; shared_settings.body as config.toml is (below);
     home_index and home_index_channels, an index kept by the log's path (`file`): its path now -- the row by the path
     now kept where both are (an index; read again from the start where it has none);
   - a copy's queue of session rows (agents/session-sync/<key>/pending.db): its folder by the key the moved data folder
     has (core/db/copy.py's identity_key), its rows' paths that moved; the copy's own context history
     (agents/context-owner/<key>/) by that key too; its registration (agents/instance-registration.json): its `home`,
     and `copy` by the key now -- as its replica's instances row says, after the same changes there;
   - records Lighthouse writes, their paths that moved (a whole JSON string naming one: data.json's folder, machines.json's
     homes and folders, servers.json, instances.json, copies.json, server-*.json, role.json, client.json, node.json,
     machines_made.json, app_settings.json), and by app id: app_ports.json's, app_settings.json's, app_schedules.json's
     ("galaxia/<schedule>") and servers.json's and instances.json's backends' keys; an installed app's source
     (apps/<app>/.ag-installed.json) at its address now;
   - settings (config.toml, groups/*.toml, and their copies in agents.db's shared_settings and settings_shared.json): a
     `policy` or `class` naming Lighthouse's module (galaxia.<package> -> lighthouse.<package>) and machine_tools
     "galaxia_exec" -> "lighthouse_exec", line by line, comments as they were.
4. Claude Code's transcripts of an agent whose working folder moved (<home>/apps/<app>/agent, Lighthouse's own app's
   among them) linked at the folder's name now (<user>/.claude/projects/<folder>): the agent resumed there.

Left as they are: history -- the log (log.db), the context side's database (agents/context.db), the agent layer's
states and what it found (agent_states, git_found, git_read), the index's kept words, an agent's unsent messages
(agents/pending/) -- the names people gave (groups, folders, labels, an instance's name: the agent layer gives a whole home
its folder's at its next start), what an app keeps (apps/<app>/ but its source), the folders that keep their names (a
checkout named galaxia), backups beside a folder (~/.galaxia.<anything>), what a running home has (run/, made again as
it starts), logs, uploads, the user's plugins (said: theirs to change).

RECOVERY. Each change is whole or not made, and the run is ordered so that running it again finishes what an earlier run
began: one stopped halfway (killed, a disk full, an error) is run again, as it is, and a run that finds nothing to do
says so. Nothing is undone: what was moved and changed stays so; the preflight's refusals are the user's to settle (a
folder or a row by the name now, made by a Lighthouse started meanwhile, which the run will not overwrite or merge).
A copy's replica is changed as its server's database is, by the same rules: the change log the server keeps for its
copies names keys alone and sends each row as it is now, so the server's changes made here reach every copy as they
are; a copy never writes its server's rows. What an instance owes its server (the session rows queued for it) is
changed here before it is sent.
"""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

try:
    import fcntl
except ImportError:  # (no Lighthouse runs on Windows)
    fcntl = None  # type: ignore[assignment]

BEFORE, NOW = "galaxia", "lighthouse"
#: A folder of Lighthouse's own in the user's folder, by its name before the rename (a pattern of them too: `-node*`)
FOLDER = re.compile(r"^\.galaxia((?:-(?:server|clients|node|standby)[A-Za-z0-9._-]*)?\*?)$")
#: The same, by its name now
FOLDER_NOW = re.compile(r"^\.lighthouse((?:-(?:server|clients|node|standby)[A-Za-z0-9._-]*)?\*?)$")
OLD_DBS = {"galaxia.db": "lighthouse.db", "galaxia.db-wal": "lighthouse.db-wal", "galaxia.db-shm": "lighthouse.db-shm"}
NEW_DBS = {now: old for old, now in OLD_DBS.items()}
OLD_SCRIPTS = {"galaxia": "lighthouse", "galaxia-python": "lighthouse-python"}
#: A copy of Lighthouse's code it made there (core/machines/remote.py's CODE_MARK, client.py's COMMIT_FILE): their
#: names before -> now. Such a folder is never read: its files are code (some named as records are, machines.json). One
#: of the user's folders (a standby's ~/.galaxia-standby-code) is left as it is, stopped -- its marks and environment
#: too, to go back to -- and the records name it by its name now, where the code of now is put: `folders`
CODE_MARKS = {".galaxia-instance.json": ".lighthouse-instance.json", ".galaxia-commit": ".lighthouse-commit"}
#: An app's schedules' state, in its data folder (lighthouse_app/clock.py's FILE)
SCHEDULES = (".galaxia_schedules.json", ".lighthouse_schedules.json")
#: What the user changes by hand, outside the folders, read alone (`inventory`): service units, launch agents, profiles
OUTSIDE = (".config/systemd/user/*.service", ".config/systemd/user/*.timer", ".config/systemd/user/*.socket",
           "Library/LaunchAgents/*.plist", ".zshrc", ".zprofile", ".zshenv", ".bashrc", ".bash_profile", ".profile",
           ".config/fish/config.fish", "/etc/systemd/system/*.service")

#: Records Lighthouse writes whose whole-string paths are said where they moved
PATH_RECORDS = {"data.json", "machines.json", "machines_made.json", "servers.json", "instances.json", "copies.json",
                "server-return.json", "server-route.json", "server-move.json", "role.json", "client.json", "node.json",
                "app_settings.json"}
#: Records keyed by app id ({app: ...}), and by "<app>/<schedule>"
APP_KEYED = {"app_ports.json", "app_settings.json"}
SCHEDULE_KEYED = {"app_schedules.json"}
#: Records with a `backends` object keyed by app id in each entry of their top object
BACKENDS = {"servers.json": "servers", "instances.json": "instances"}
#: Folders never walked: what is said then, what a running home has, what is no record (session-sync and context-owner:
#: a copy's, moved by `copy_keys`)
SKIP = {"logs", "uploads", "desktop", "google", "windows", "pruned", "sqlite-tmp", "node_modules", ".git", "__pycache__",
        "run", "pending", "context-owner", "session-sync"}
SOURCE = re.compile(r"github\.com/galaxia-hq/galaxia-([a-z][a-z-]*)")
#: settings, line by line: a policy's or class's module; machine_tools' value
SETTING_MODULE = re.compile(r"^(\s*(?:policy|class)\s*=\s*[\"'])galaxia(\.(?:agents|core|cli|utils|platform|sdk|testing)"
                            r"\b)")
SETTING_EXEC = re.compile(r"^(\s*[A-Za-z0-9_-]+\s*=\s*[\"'])galaxia_exec([\"'])")
SECTION = re.compile(r"^\s*\[([^\]]+)\]")


class Refused(Exception):
    pass


# -- names: a moved path, a copy's key, a setting

def folder_now(name: str) -> str:
    return ".lighthouse" + name[len(".galaxia"):] if FOLDER.match(name) else name


def path_now(p: Any) -> Any:
    """`p`, a path into one of the moved folders (absolute, from ~, or relative climbing out of a folder: ../, as the
    home's index keeps a log's path), as it is now -- that folder by its name now, and below it Lighthouse's own app's
    folder (apps/galaxia), the platform's database and the scripts Lighthouse wrote by theirs; any other value as it
    is."""
    if not isinstance(p, str) or not p.startswith(("/", "~/", "../")):
        return p
    parts = p.split("/")
    at = next((i for i, c in enumerate(parts) if FOLDER.match(c)), None)
    if at is None:
        return p
    parts[at] = folder_now(parts[at])
    for j in range(at + 1, len(parts)):
        c, up = parts[j], parts[j - 1]
        if up == "apps" and c == BEFORE:
            parts[j] = NOW
        elif c in OLD_DBS:
            parts[j] = OLD_DBS[c]
        elif up == "bin" and c in OLD_SCRIPTS:
            parts[j] = OLD_SCRIPTS[c]
    return "/".join(parts)


def path_before(p: str) -> str:
    """`path_now` the other way: a path into a moved folder, as it was (what an earlier run moved, found again)."""
    parts = p.split("/")
    at = next((i for i, c in enumerate(parts) if FOLDER_NOW.match(c)), None)
    if at is None:
        return p
    parts[at] = ".galaxia" + parts[at][len(".lighthouse"):]
    for j in range(at + 1, len(parts)):
        c, up = parts[j], parts[j - 1]
        if up == "apps" and c == NOW:
            parts[j] = BEFORE
        elif c in NEW_DBS:
            parts[j] = NEW_DBS[c]
    return "/".join(parts)


def paths_now(value: Any) -> Any:
    """`value` (parsed JSON) with each string that is a moved path said as now (`path_now`); keys as they are."""
    if isinstance(value, dict):
        return {k: paths_now(v) for k, v in value.items()}
    if isinstance(value, list):
        return [paths_now(v) for v in value]
    return path_now(value)


def identity_key(data_real: str, copy: str) -> str:
    """core/db/copy.py's identity_key: a data folder's (its real path) and its copy's id."""
    return hashlib.sha256(json.dumps([data_real, copy]).encode()).hexdigest()


def claude_key(path: str) -> str:
    """The folder Claude Code keeps a working folder's transcripts in, under its projects/ (each other character -)."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def settings_now(text: str) -> str:
    """A settings file's text (TOML) with Lighthouse's module named now in a `policy` or `class`, and "galaxia_exec" as
    machine_tools' value ([agents]', or a harness's in [agents.machine_tools]) -> "lighthouse_exec"; all else, comments
    among it, as it is."""
    out, section = [], ""
    for line in text.splitlines(keepends=True):
        m = SECTION.match(line)
        if m:
            section = m.group(1).strip()
        line = SETTING_MODULE.sub(r"\1lighthouse\2", line)
        key = line.split("=", 1)[0].strip()
        if (section == "agents" and key == "machine_tools") or section == "agents.machine_tools":
            line = SETTING_EXEC.sub(r"\1lighthouse_exec\2", line)
        out.append(line)
    return "".join(out)


def rename_key(obj: Dict[str, Any], before: str, now: str, where: str, clashes: List[str]) -> Dict[str, Any]:
    """`obj` with its key `before` by its name `now`, in its place; where both are there, `obj` as it is and the clash
    said in `clashes`."""
    if before not in obj:
        return obj
    if now in obj:
        clashes.append(f"{where}: both {before!r} and {now!r}")
        return obj
    return {(now if k == before else k): v for k, v in obj.items()}


def dumps_like(new: Any, old: Any, text: str) -> str:
    """`new` as JSON in the manner `text` (`old` as written) was: compact, as a page writes it; with Python's spaces; or
    indented."""
    body = text.strip()
    for style in ({"separators": (",", ":")}, {}, {"indent": 1}, {"indent": 2}, {"indent": 4}):
        if json.dumps(old, ensure_ascii=False, **style) == body:
            return json.dumps(new, ensure_ascii=False, **style) + text[len(text.rstrip()):]
        if json.dumps(old, **style) == body:
            return json.dumps(new, **style) + text[len(text.rstrip()):]
    return json.dumps(new, ensure_ascii=False, separators=(",", ":"))


# -- the run

class Run:
    """One migration of the folders in `user` (`dry`: the preflight, and what would change said; nothing changed)."""

    def __init__(self, user: str, dry: bool, say: Callable[[str], None] = print):
        self.user, self.dry, self._say = os.path.abspath(user), dry, say
        self.write = not dry
        self.quiet = False                   # (the preflight's pass: nothing said, nothing written)
        self.held: List[int] = []
        self.changed = 0
        self.clashes: List[str] = []
        self.elsewhere: Dict[str, Set[str]] = {}

    def say(self, what: str) -> None:
        self._say(("would: " if self.dry else "") + what)

    def did(self, what: str) -> None:
        """A change, said; the caller makes it after (a failure here leaves it unmade)."""
        if not self.quiet:
            self.changed += 1
            self.say(what)

    @property
    def writing(self) -> bool:
        return self.write and not self.quiet

    def short(self, path: str) -> str:
        return "~" + path[len(self.user):] if path == self.user or path.startswith(self.user + os.sep) else path

    # -- what there is

    def folders(self) -> Tuple[List[Tuple[str, str]], List[str]]:
        """([(a folder of before, its name now)], [a folder by its name now already]) in `user`."""
        before, now = [], []
        for name in sorted(os.listdir(self.user)):
            path = os.path.join(self.user, name)
            code = os.path.isdir(path) and (name.endswith("-code") or self.is_code_copy(path))
            if FOLDER.match(name):
                if os.path.islink(path):
                    self.say(f"left {self.short(path)}: a link (it names {os.path.realpath(path)}, migrated there)")
                elif code:
                    dest = os.path.join(self.user, folder_now(name))
                    there = "the code of now is there already" if os.path.isdir(dest) else \
                        "put the code of now there before it starts (its server's update, or by hand with its marks " \
                        "by their names now)"
                    self.say(f"left {self.short(path)}: a copy of Lighthouse's code of before, kept as it is (its marks "
                             f"and environment too, to go back to); the records name {self.short(dest)}: {there}")
                elif os.path.isdir(path):
                    before.append((path, os.path.join(self.user, folder_now(name))))
            elif FOLDER_NOW.match(name) and os.path.isdir(path) and not os.path.islink(path) and not code:
                now.append(path)                            # (a copy of code by its name now, staged: never touched)
        return before, now

    def walk(self, top: str) -> Iterator[Tuple[str, List[str], List[str]]]:
        """os.walk of `top`, never into SKIP's folders, an installed app's (apps/<app>/: its source alone, `fields`), nor
        a checkout of code (a folder holding .git; a standby's code, <folder>-code)."""
        if top.rstrip("/").endswith("-code"):
            return
        for d, dirs, files in os.walk(top):
            if ".git" in dirs or ".git" in files or set(files) & (set(CODE_MARKS) | set(CODE_MARKS.values())):
                dirs[:] = []
                continue
            dirs[:] = sorted(x for x in dirs if x not in SKIP and not os.path.islink(os.path.join(d, x))
                             and os.path.basename(d) != "apps")
            yield d, dirs, sorted(files)

    def homes(self, top: str) -> List[str]:
        """The folders below `top` that are a home (an agents/ or run/ folder, a data.json or client.json there)."""
        return [d for d, dirs, files in self.walk(top)
                if "agents" in dirs or "data.json" in files or "client.json" in files
                or os.path.isdir(os.path.join(d, "run"))]

    # -- 1. the preflight

    def check_running(self, tops: List[str]) -> None:
        for top in tops:
            for d, dirs, files in os.walk(top):
                dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "logs", "uploads")]
                for lock in (os.path.join(d, f) for f in files if f.endswith(".lock")):
                    fd = os.open(lock, os.O_RDONLY)
                    try:
                        if fcntl is not None:
                            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except OSError:
                        os.close(fd)
                        self.release()
                        raise Refused(f"Lighthouse runs on {self.short(top)} ({self.short(lock)} is held): stop it first "
                                      f"-- `lighthouse stop --all`, `lighthouse server stop`, and quit the desktop app "
                                      f"-- on every machine of it; nothing moved") from None
                    self.held.append(fd)

    def release(self) -> None:
        for fd in self.held:
            os.close(fd)
        self.held = []

    def preflight(self, before: List[Tuple[str, str]], now: List[str]) -> None:
        """Every clash, found before anything moves (module doc, 1) -> Refused naming each."""
        for old, new in before:
            if os.path.lexists(new) and not (os.path.islink(new) and os.path.realpath(new) == os.path.realpath(old)):
                self.clashes.append(f"{self.short(old)} and {self.short(new)} are both there")
        self.quiet = True
        try:
            for top in [old for old, _ in before] + now:
                self.fields(top)
        finally:
            self.quiet = False
        if self.clashes:
            clashes, self.clashes = self.clashes, []
            raise Refused("nothing moved; settle these first (made by a Lighthouse started since the rename? move or "
                          "merge by hand):\n  " + "\n  ".join(dict.fromkeys(clashes)))

    # -- 2. moved

    def move(self, before: List[Tuple[str, str]]) -> None:
        for old, new in before:
            self.did(f"moved {self.short(old)} -> {self.short(new)}")
            if self.writing:
                if os.path.islink(new):
                    os.unlink(new)                       # (a link to it, made by hand: the folder itself there now)
                os.rename(old, new)

    # -- 3. the fields

    def fields(self, top: str) -> None:
        """Every change below `top`, in the order a run again finishes: files named so, then databases and records,
        then a copy's keys and registration (module doc, 3)."""
        for code in self.code_copies(top):
            self.code_copy(code)
        for d, dirs, files in self.walk(top):
            self.named_files(d, dirs, files)
        for d, dirs, files in self.walk(top):
            base = os.path.basename(d)
            for name in files:
                path = os.path.join(d, name)
                if name in ("lighthouse.db", "galaxia.db"):
                    if os.path.getsize(path) > 0:
                        self.platform_db(path)
                elif base == "agents" and name == "agents.db":
                    if os.path.getsize(path) > 0:
                        self.claude_links(path)
                        self.agents_db(path)
                elif name.endswith((".json", ".toml")):
                    self.record(path)
            if base == "apps":
                for app in sorted(os.listdir(d)):
                    self.source(os.path.join(d, app, ".ag-installed.json"))
                    self.rename(os.path.join(d, app, "data", SCHEDULES[0]), os.path.join(d, app, "data", SCHEDULES[1]),
                                f"{app}'s schedules' state")
        for home in self.homes(top):
            self.copy_keys(home)

    # a copy of Lighthouse's code

    @staticmethod
    def is_code_copy(folder: str) -> bool:
        return any(os.path.isfile(os.path.join(folder, m)) for m in (*CODE_MARKS, *CODE_MARKS.values())) \
            and not os.path.exists(os.path.join(folder, ".git"))

    def code_copies(self, top: str) -> List[str]:
        """The copies of Lighthouse's code inside a folder that moves (`top`, never one itself: `folders`), marked so
        (CODE_MARKS); a git checkout never."""
        out = []
        for d, dirs, _ in os.walk(top):
            dirs[:] = [x for x in dirs if x not in SKIP and x not in (".venv", "apps")
                       and not os.path.islink(os.path.join(d, x))]
            if d != top and self.is_code_copy(d):
                out.append(d)
                dirs[:] = []
            elif ".git" in dirs:
                dirs[:] = []
        return out

    def code_copy(self, folder: str) -> None:
        """A copy of Lighthouse's code that moved with the folder it is in: its marks by their names now (what a
        server's update checks before writing there), its mark's paths that moved; its Python environment, its scripts
        naming where it was, removed -- made again as Lighthouse's code is installed there (servers.py's INSTALL makes
        one where there is none). One whose scripts name where it is now is left."""
        for old, new in CODE_MARKS.items():
            self.rename(os.path.join(folder, old), os.path.join(folder, new), "a copy of Lighthouse's code: its mark")
        mark = os.path.join(folder, CODE_MARKS[".galaxia-instance.json"])
        if os.path.isfile(mark) or not self.writing:
            self.json_file(mark if os.path.isfile(mark) else os.path.join(folder, ".galaxia-instance.json"),
                           lambda v, at: paths_now(v))
        venv = os.path.join(folder, ".venv")
        try:
            with open(os.path.join(venv, "bin", "pip"), encoding="utf-8", errors="replace") as fh:
                first = fh.readline()
        except OSError:
            return
        if not os.path.islink(venv) and first.startswith("#!") and not first[2:].startswith(venv + os.sep):
            self.did(f"removed {self.short(venv)} (its scripts name where it was: made again as Lighthouse's code "
                     f"is installed there)")
            if self.writing:
                shutil.rmtree(venv)

    # files named so

    def named_files(self, d: str, dirs: List[str], files: List[str]) -> None:
        base = os.path.basename(d)
        for old, new in OLD_DBS.items():
            if old in files:
                self.rename(os.path.join(d, old), os.path.join(d, new), "the platform's database")
        if base == "apps" and BEFORE in os.listdir(d):
            self.rename(os.path.join(d, BEFORE), os.path.join(d, NOW), "Lighthouse's own app's folder")
        for bin_ in ([d] if base == "bin" else []) + [os.path.join(d, "run", "bin")]:   # (run/ is never walked)
            for old, new in OLD_SCRIPTS.items():
                self.script(os.path.join(bin_, old), os.path.join(bin_, new))
        sock = os.path.join(d, "run", "galaxia.sock")
        if os.path.lexists(sock):
            self.did(f"removed {self.short(sock)} (a socket nothing serves now)")
            if self.writing:
                os.unlink(sock)

    def rename(self, old: str, new: str, what: str) -> None:
        if not os.path.lexists(old):
            return
        if os.path.lexists(new):
            self.clashes.append(f"{self.short(old)} and {self.short(new)} are both there ({what})")
            return
        self.did(f"renamed {self.short(old)} -> {os.path.basename(new)} ({what})")
        if self.writing:
            os.rename(old, new)

    def script(self, old: str, new: str) -> None:
        """A script Lighthouse wrote, running its code by its names before: by its name now, running lighthouse; the old
        one removed where the one by its name now is there (written by the rename's first stage)."""
        def ours(path: str) -> Optional[str]:
            if not os.path.isfile(path) or os.path.islink(path):
                return None
            try:
                with open(path, encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                return None
            return text if re.search(r"\bgalaxia[._]", text) else None

        def running_now(text: str) -> str:
            return re.sub(r"\bgalaxia(?=\.(?:cli|core|agents)\b|_app\b)", NOW, text)
        text_old, text_new = ours(old), ours(new)
        if text_new is not None:
            self.did(f"said as now: {self.short(new)}, running lighthouse")
            if self.writing:
                self.replace(new, running_now(text_new))
        if text_old is None:
            return
        if os.path.lexists(new):
            self.did(f"removed {self.short(old)} ({os.path.basename(new)} is there)")
            if self.writing:
                os.unlink(old)
            return
        self.did(f"renamed {self.short(old)} -> {os.path.basename(new)}, running lighthouse")
        if self.writing:
            mode = os.stat(old).st_mode
            tmp = new + ".migrating"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(running_now(text_old))
            os.chmod(tmp, mode & 0o7777)
            os.replace(tmp, new)
            os.unlink(old)

    @staticmethod
    def replace(path: str, text: str) -> None:
        """`text` in `path`, its mode kept, whole or not at all (a file beside it, moved over it)."""
        mode = os.stat(path).st_mode
        tmp = path + ".migrating"
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(tmp, mode & 0o7777)
        os.replace(tmp, path)

    # databases

    def database(self, path: str, change: Callable[[sqlite3.Connection, List[str]], int]) -> None:
        """`change` (conn, what it says) made on the database at `path` in one transaction, committed whole; not
        writing, read alone (its counts and clashes said)."""
        snapshot = None
        try:
            if self.writing:
                conn = sqlite3.connect(path, timeout=10, isolation_level=None)
            else:
                snapshot, conn = self.snapshot(path)
        except (sqlite3.Error, OSError) as exc:
            self.clashes.append(f"{self.short(path)}: not opened ({exc})")
            return
        conn.create_function("path_now", 1, path_now, deterministic=True)
        said: List[str] = []
        try:
            if self.writing:
                conn.execute("BEGIN IMMEDIATE")
            if change(conn, said):
                self.did(f"said as now: {self.short(path)}: " + "; ".join(said))
            if self.writing:
                conn.execute("COMMIT")
                if conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.DatabaseError as exc:           # (not a database, or not one of the schema it should be)
            if self.writing and conn.in_transaction:
                conn.execute("ROLLBACK")
            self.clashes.append(f"{self.short(path)}: not read ({exc}): left as it was")
        except BaseException:
            if self.writing and conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
            if snapshot:
                shutil.rmtree(snapshot, ignore_errors=True)

    @staticmethod
    def snapshot(path: str) -> Tuple[str, sqlite3.Connection]:
        """(not writing: the preflight, a dry run) The database at `path` as its last commit left it -- its write-ahead
        log's committed transactions too, which a stop cut short can leave there -- read from a copy of its file and
        its log in a folder of the run's own: the original, its -wal and -shm, never opened, nothing beside them made.
        -> (that folder, a connection to the copy)."""
        where = tempfile.mkdtemp(prefix="lighthouse-migrate-")
        copy = os.path.join(where, "db")
        shutil.copyfile(path, copy)
        for end in ("-wal", "-journal"):                    # (a rollback journal a stop cut short: rolled back on it)
            if os.path.isfile(path + end):
                shutil.copyfile(path + end, copy + end)
        return where, sqlite3.connect(copy, timeout=10, isolation_level=None)

    def updated(self, conn: sqlite3.Connection, table: str, sets: str, where: str, args: Tuple[Any, ...] = ()) -> int:
        """UPDATE `table` SET `sets` WHERE `where` (its arguments: those of `sets`, then of `where`), made where writing;
        else the rows it would change counted -> how many."""
        if self.writing:
            return conn.execute(f'UPDATE "{table}" SET {sets} WHERE {where}', args).rowcount
        return conn.execute(f'SELECT count(*) FROM "{table}" WHERE {where}', args[sets.count("?"):]).fetchone()[0]

    @staticmethod
    def columns(conn: sqlite3.Connection, table: str) -> List[str]:
        return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]

    @staticmethod
    def tables(conn: sqlite3.Connection) -> Set[str]:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def json_rows(self, conn: sqlite3.Connection, table: str, column: str, where: str,
                  change: Callable[[Any, str], Any]) -> int:
        """Each row's JSON in `table`.`column` (`where`) changed by `change` (its value, where it is said) -> how many
        rows changed (where writing: written back in the manner they were)."""
        n = 0
        for rowid, text in conn.execute(f'SELECT rowid, "{column}" FROM "{table}" WHERE {where}').fetchall():
            try:
                value = json.loads(text)
            except (TypeError, ValueError):
                continue
            new = change(value, f"{table}.{column} of row {rowid}")
            if new != value:
                n += 1
                if self.writing:
                    conn.execute(f'UPDATE "{table}" SET "{column}" = ? WHERE rowid = ?', (dumps_like(new, value, text),
                                                                                          rowid))
        return n

    def platform_db(self, path: str) -> None:
        """lighthouse.db (galaxia.db before its file is renamed): module doc, 3."""
        where = self.short(path)

        def change(conn: sqlite3.Connection, said: List[str]) -> int:
            n, tables = 0, self.tables(conn)
            apps_cols = self.columns(conn, "instance_apps") if "instance_apps" in tables else []
            if BEFORE in apps_cols and NOW in apps_cols:
                self.clashes.append(f"{where}: instance_apps has both columns {BEFORE} and {NOW}")
                return 0
            if BEFORE in apps_cols:
                n += 1
                said.append(f"the column instance_apps.{BEFORE} -> {NOW}")
                if self.writing:
                    conn.execute(f"ALTER TABLE instance_apps RENAME COLUMN {BEFORE} TO {NOW}")
                    apps_cols = self.columns(conn, "instance_apps")
            instance_key = [c for c in (NOW, BEFORE) if c in apps_cols][:1]     # (the instance of another Lighthouse)
            # the app's id; where a key holds it, a row of Lighthouse's own app beside one of its name now is a clash
            for table, column, key in (("grants", "app", None), ("home_instances", "app", None),
                                       ("own_agents", "app", None), ("instance_apps", "app", instance_key),
                                       ("connected_apps", "name", []), ("connected_launches", "name", [])):
                if table not in tables or column not in self.columns(conn, table):
                    continue
                if key is not None:
                    on = " AND ".join([f'b."{c}" = a."{c}"' for c in key] + [f'b."{column}" = ?'])
                    both = conn.execute(f'SELECT count(*) FROM "{table}" a JOIN "{table}" b ON {on} '
                                        f'WHERE a."{column}" = ?', (NOW, BEFORE)).fetchone()[0]
                    if both:
                        self.clashes.append(f"{where}: {table} has {both} row(s) of {BEFORE!r} beside the same of {NOW!r}")
                        continue
                got = self.updated(conn, table, f'"{column}" = ?', f'"{column}" = ?', (NOW, BEFORE))
                if got:
                    n += got
                    said.append(f"{table}.{column}: {got}")
            if "items" in tables:                                # (an app instance's item: "<app>:<id>")
                cut = len(BEFORE) + 2
                both = conn.execute("SELECT count(*) FROM items a JOIN items b ON b.item = ? || substr(a.item, ?) "
                                    "WHERE a.item LIKE ?", (NOW + ":", cut, BEFORE + ":%")).fetchone()[0]
                if both:
                    self.clashes.append(f"{where}: items has {both} app instance(s) of {BEFORE!r} beside the same of "
                                        f"{NOW!r}")
                else:
                    got = self.updated(conn, "items", "item = ? || substr(item, ?)", "item LIKE ?",
                                       (NOW + ":", cut, BEFORE + ":%"))
                    if got:
                        n += got
                        said.append(f"items.item: {got}")

            def instance(value: Any, at: str) -> Any:
                if not isinstance(value, dict):
                    return value
                value = rename_key(value, BEFORE, NOW, f"{where}: {at}", self.clashes)
                if value.get("app") == BEFORE:
                    value = {**value, "app": NOW}
                if "folder" in value:
                    value = {**value, "folder": path_now(value["folder"])}
                return value

            def manifest(value: Any, at: str) -> Any:
                if not isinstance(value, dict):
                    return value
                value = rename_key(value, BEFORE, NOW, f"{where}: {at}", self.clashes)
                return {**value, "name": NOW} if value.get("name") == BEFORE else value

            for table, column, fn in (("home_instances", "instance", instance), ("instance_apps", "manifest", manifest),
                                      ("connected_apps", "manifest", manifest),
                                      ("connected_launches", "launch", lambda v, at: paths_now(v))):
                if table in tables and column in self.columns(conn, table):
                    got = self.json_rows(conn, table, column, f'"{column}" LIKE \'%galaxia%\'', fn)
                    if got:
                        n += got
                        said.append(f"{table}.{column}: {got}")
            return n
        self.database(path, change)

    def agents_db(self, path: str) -> None:
        """agents/agents.db: module doc, 3."""
        def change(conn: sqlite3.Connection, said: List[str]) -> int:
            n, tables = 0, self.tables(conn)
            moved = "{c} LIKE '%/.galaxia%' AND path_now({c}) != {c}"
            for table, column in (("sessions", "cwd"), ("instances", "home")):
                if table in tables and column in self.columns(conn, table):
                    got = self.updated(conn, table, f'"{column}" = path_now("{column}")', moved.format(c=f'"{column}"'))
                    if got:
                        n += got
                        said.append(f"{table}.{column}: {got}")
            for table, same in (("home_index", ""), ("home_index_channels", " AND b.channel = a.channel")):
                if table not in tables or "file" not in self.columns(conn, table):
                    continue
                # (an index kept by the log's path: one by the path now, there already, is the one kept)
                stale = f'SELECT a.rowid FROM "{table}" a WHERE {moved.format(c="a.file")} AND EXISTS ' \
                        f'(SELECT 1 FROM "{table}" b WHERE b.file = path_now(a.file){same})'
                dropped = [r for (r,) in conn.execute(stale)]
                if self.writing and dropped:
                    conn.executemany(f'DELETE FROM "{table}" WHERE rowid = ?', [(r,) for r in dropped])
                got = self.updated(conn, table, "file = path_now(file)", moved.format(c="file")) - (
                    0 if self.writing else len(dropped))
                if got or dropped:
                    n += got + len(dropped)
                    said.append(f"{table}.file: {got}" + (f" ({len(dropped)} by the path before dropped: the index by "
                                                          f"the path now kept)" if dropped else ""))
            if "shared_settings" in tables and "body" in self.columns(conn, "shared_settings"):
                got = 0
                for name, body in conn.execute("SELECT name, body FROM shared_settings").fetchall():
                    if isinstance(body, str) and settings_now(body) != body:
                        got += 1
                        if self.writing:
                            conn.execute("UPDATE shared_settings SET body = ? WHERE name = ?", (settings_now(body), name))
                if got:
                    n += got
                    said.append(f"shared_settings.body: {got}")
            return n
        self.database(path, change)

    def claude_links(self, agents_db: str) -> None:
        """Claude Code's transcripts of each session whose working folder moved, linked at its name now."""
        projects = os.path.join(self.user, ".claude", "projects")
        if not os.path.isdir(projects):
            return
        try:
            where, conn = self.snapshot(agents_db)
            try:
                if "sessions" not in self.tables(conn):
                    return
                cwds = [c for (c,) in conn.execute("SELECT DISTINCT cwd FROM sessions WHERE cwd LIKE '%/.galaxia%' "
                                                   "OR cwd LIKE '%/.lighthouse%'") if isinstance(c, str)]
            finally:
                conn.close()
                shutil.rmtree(where, ignore_errors=True)
        except (sqlite3.Error, OSError):
            return
        for cwd in sorted(cwds):
            old = path_before(cwd)
            new = path_now(old)
            if new == old:
                continue
            was, now = os.path.join(projects, claude_key(old)), os.path.join(projects, claude_key(new))
            if not os.path.isdir(was):
                continue
            if os.path.lexists(now):
                if os.path.realpath(now) != os.path.realpath(was) and not self.quiet:
                    self.say(f"left {self.short(now)}: there already (Claude Code's transcripts of {new}); "
                             f"{os.path.basename(was)} not linked")
                continue
            self.did(f"linked {self.short(now)} -> {os.path.basename(was)} (Claude Code's transcripts of {new})")
            if self.writing:
                os.symlink(os.path.basename(was), now)

    # records

    def record(self, path: str) -> None:
        name, base = os.path.basename(path), os.path.basename(os.path.dirname(path))
        if name.endswith(".toml"):
            if name == "config.toml" or base == "groups":
                self.text(path, settings_now)
            return
        if name == "settings_shared.json":
            self.json_file(path, lambda v, at: {k: ({**e, "body": settings_now(e["body"])} if isinstance(e, dict)
                                                    and isinstance(e.get("body"), str) else e)
                                                for k, e in v.items()} if isinstance(v, dict) else v)
            return
        if name not in PATH_RECORDS | APP_KEYED | SCHEDULE_KEYED | set(BACKENDS):
            return

        def change(value: Any, at: str) -> Any:
            if not isinstance(value, dict):
                return value
            if name in ("machines.json", "instances.json", "servers.json"):
                self.note_elsewhere(value)
            if name in PATH_RECORDS:
                value = paths_now(value)
            if name in APP_KEYED:
                value = rename_key(value, BEFORE, NOW, at, self.clashes)
            if name in SCHEDULE_KEYED:
                for k in [k for k in value if k.startswith(BEFORE + "/")]:
                    value = rename_key(value, k, NOW + k[len(BEFORE):], at, self.clashes)
            top = BACKENDS.get(name)
            if top and isinstance(value.get(top), dict):
                value = {**value, top: {
                    k: ({**e, "backends": rename_key(e["backends"], BEFORE, NOW, f"{at}: {k}.backends", self.clashes)}
                        if isinstance(e, dict) and isinstance(e.get("backends"), dict) else e)
                    for k, e in value[top].items()}}
            return value
        self.json_file(path, change)

    def source(self, path: str) -> None:
        if os.path.isfile(path):
            self.json_file(path, lambda v, at: {**v, "source": SOURCE.sub(
                r"github.com/ai-lighthouse-project/lighthouse-\1", v["source"])}
                if isinstance(v, dict) and isinstance(v.get("source"), str) else v)

    def text(self, path: str, rule: Callable[[str], str]) -> None:
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return
        new = rule(text)
        if new != text:
            self.did(f"said as now: {self.short(path)}")
            if self.writing:
                self.replace(path, new)

    def json_file(self, path: str, change: Callable[[Any, str], Any]) -> None:
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                text = fh.read()
            value = json.loads(text)
        except (OSError, UnicodeDecodeError, ValueError):
            return
        new = change(value, self.short(path))
        if new != value:
            self.did(f"said as now: {self.short(path)}")
            if self.writing:
                self.replace(path, dumps_like(new, value, text))

    def note_elsewhere(self, data: Dict[str, Any]) -> None:
        """The other machines a record names a folder of before on, kept to be listed."""
        entries = []
        if isinstance(data.get("machines"), list):
            entries += [(m.get("name"), [m.get("home"), *(m.get("folders") or [])]) for m in data["machines"]
                        if isinstance(m, dict)]
        for key in ("instances", "servers"):
            if isinstance(data.get(key), dict):
                entries += [(v.get("machine") or (name if key == "servers" else None), [v.get("home"), v.get("code")])
                            for name, v in data[key].items() if isinstance(v, dict)]
        for machine, paths in entries:
            for p in paths:
                if isinstance(p, str) and isinstance(machine, str) and path_now(p) != p:
                    self.elsewhere.setdefault(machine, set()).add(p)

    # a copy's keys and registration

    def copy_keys(self, home: str) -> None:
        """A copy's queue and its own context history, by the key its data folder has now; its queued rows' moved
        paths; its registration's home and key (module doc, 3)."""
        data = home
        try:
            with open(os.path.join(home, "data.json"), encoding="utf-8") as fh:
                folder = json.load(fh).get("folder")
            if isinstance(folder, str) and folder:
                given = os.path.abspath(os.path.expanduser(folder))
                data = next((p for p in (path_now(given), given) if os.path.isdir(p)), given)
        except (OSError, ValueError):
            pass
        try:
            with open(os.path.join(data, "role.json"), encoding="utf-8") as fh:
                role = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(role, dict) or role.get("role") != "copy" or not isinstance(role.get("copy"), str):
            return
        real = os.path.realpath(data)
        new_key = identity_key(path_now(real), role["copy"])          # (`real` by either name: the same keys)
        old_key = identity_key(path_before(real), role["copy"])
        for kind in ("session-sync", "context-owner"):
            if old_key != new_key:
                self.rename(os.path.join(home, "agents", kind, old_key), os.path.join(home, "agents", kind, new_key),
                            f"the copy's {kind}, by its data folder's key now")
        for key in (new_key, old_key):
            queue = os.path.join(home, "agents", "session-sync", key, "pending.db")
            if os.path.isfile(queue) and os.path.getsize(queue) > 0:
                self.queue(queue)
                break
        proof = os.path.join(home, "agents", "instance-registration.json")
        if os.path.isfile(proof):
            self.json_file(proof, lambda v, at: {**v, "home": path_now(v.get("home")),
                                                 "copy": new_key if v.get("copy") == old_key else v.get("copy")}
                           if isinstance(v, dict) else v)

    def queue(self, path: str) -> None:
        """A copy's session rows queued for its server: their paths that moved."""
        def change(conn: sqlite3.Connection, said: List[str]) -> int:
            n, tables = 0, self.tables(conn)
            for table in ("pending", "refused"):
                if table in tables and "row" in self.columns(conn, table):
                    got = self.json_rows(conn, table, "row", "row LIKE '%/.galaxia%'", lambda v, at: paths_now(v))
                    if got:
                        n += got
                        said.append(f"{table}.row: {got}")
            return n
        self.database(path, change)

    # -- the run

    def inventory(self, tops: List[str]) -> None:
        """What the user changes by hand, said, nothing changed: their files outside the folders naming them (service
        units, launch agents, shell profiles), installed apps still saying `galaxia =` (an update to their commit now),
        the apps' Python environments (made again by that update), and Codex's run settings Lighthouse left there."""
        for pattern in OUTSIDE:
            for path in sorted(glob.glob(os.path.join(self.user, pattern))):
                try:
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                hits = sorted(set(re.findall(              # (the command, its path; a folder; a setting)
                    r"(?<![\w.-])(?:[\w~%][\w/~%.-]*/)?galaxia(?= +(?:--?[a-z][\w-]*|start|stop|restart|status|server|"
                    r"client|machines|update|attach|agents|apps|config|home)\b)|[\w/~%-]*/\.galaxia[\w-]*|GALAXIA_\w+",
                    text)))
                if hits:
                    self._say(f"left {self.short(path)}: names Lighthouse by its names before ({', '.join(hits[:6])}"
                              f"{', ...' if len(hits) > 6 else ''}): change it by hand -- folders .lighthouse..., the "
                              f"command lighthouse, settings LIGHTHOUSE_*")
        for top in tops:
            for d, _, _ in self.walk(top):
                if os.path.basename(d) != "apps":
                    continue
                for app in sorted(os.listdir(d)):
                    manifest = os.path.join(d, app, "app.toml")
                    try:
                        with open(manifest, encoding="utf-8") as fh:
                            old_key = re.search(r"^\s*galaxia\s*=", fh.read(), re.M)
                    except OSError:
                        continue
                    venv = " (its Python environment made again with it)" if os.path.isdir(
                        os.path.join(d, app, ".venv")) else ""
                    if old_key:
                        self._say(f"left {self.short(os.path.join(d, app))}: an app written for Lighthouse of before "
                                  f"(`galaxia =`): `lighthouse apps update {app}` once Lighthouse runs{venv}")
        stale = glob.glob(os.path.join(self.user, ".codex", "galaxia-*.config.toml"))
        if stale:
            self._say(f"left {len(stale)} of Lighthouse's Codex run settings by their name before "
                      f"(~/.codex/galaxia-<pid>.config.toml): no run reads them now; delete them when you like")

    def plugins(self, tops: List[str]) -> None:
        for top in tops:
            for d, _, files in self.walk(top):
                if os.path.basename(d) != "plugins":
                    continue
                for name in files:
                    p = os.path.join(d, name)
                    try:
                        with open(p, encoding="utf-8") as fh:
                            found = re.search(r"\b(?:import|from)\s+galaxia", fh.read())
                    except (OSError, UnicodeDecodeError):
                        continue
                    if found:
                        self._say(f"left {self.short(p)}: your plugin imports Lighthouse by its name before "
                                  f"(galaxia...): change it to lighthouse...")

    def run(self) -> int:
        before, now = self.folders()
        if not before and not now:
            self.say(f"nothing to migrate in {self.user}: no Lighthouse folder there")
            self.inventory([])
            return 0
        self.check_running([old for old, _ in before] + now)
        try:
            self.preflight(before, now)
            if self.dry:
                self.move(before)
                for top in [old for old, _ in before] + now:
                    self.fields(top)                          # (said by the folders' names before; nothing written)
                tops = [old for old, _ in before] + now
            else:
                self.move(before)
                tops = sorted({new for _, new in before} | set(now))
                for top in tops:
                    self.fields(top)
            if self.clashes:                                  # (one met only now: said; the rest made)
                raise Refused("left as they were:\n  " + "\n  ".join(dict.fromkeys(self.clashes)))
            self.plugins(tops)
            self.inventory(tops)
        finally:
            self.release()
        for machine in sorted(self.elsewhere):
            paths = ", ".join(sorted(self.elsewhere[machine]))
            self._say(f"named on {machine}: {paths} -- migrate it too, with its own run, in the same stop")
        self._say("done: nothing left to change" if not self.changed else
                  f"{'would change' if self.dry else 'changed'} {self.changed} things")
        return 0


def _account_home() -> str:
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, AttributeError):
        return os.path.expanduser("~")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="lighthouse migrate-galaxia",
                                 description="This machine's Lighthouse folders from before the rename moved to their "
                                             "names now, once, with nothing of Lighthouse's running.")
    ap.add_argument("--user", default=os.path.expanduser("~"), help="the folder they are in (~)")
    ap.add_argument("--dry-run", action="store_true", help="the preflight, and what a run would change; nothing changed")
    a = ap.parse_args(argv)
    user = os.path.abspath(os.path.expanduser(a.user))
    if os.environ.get("GX_TESTING") == "1" and os.path.realpath(user) == os.path.realpath(_account_home()):
        print("lighthouse migrate-galaxia: the user's own folder, and this runs under tests (GX_TESTING=1): refused",
              file=sys.stderr)
        return 1
    if not os.path.isdir(user):
        print(f"lighthouse migrate-galaxia: {user}: no such folder", file=sys.stderr)
        return 1
    try:
        return Run(user, a.dry_run).run()
    except Refused as exc:
        print(f"lighthouse migrate-galaxia: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
