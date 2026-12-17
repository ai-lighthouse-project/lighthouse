"""Commands' login shell, taken once (DESIGN.md, "Step 23", 4; 2026-12-09): a command runs as `bash -lc <command>`,
its login profile read each time (0.19 s a command on a Mac, against 0.00 s for a shell that reads none). So the
state a login shell has once its profile ran -- its variables (exported or not), functions (and which are exported),
aliases, options, traps, umask -- is taken once (DUMP), written as a file a shell reads (`build`), and each command runs
as `bash --noprofile -lc <command>` with that file its BASH_ENV: still a login shell, its profile not read, the file
read in its place before the command, the same way.

It must give a command exactly what `bash -lc` would, and nothing else. So a snapshot is used only once a shell that
read it says the same as the login shell did, compared over the whole of DUMP (`take`'s probe); and it is taken again
once a profile file changes (MARKED: their times) or FRESH seconds after it was taken, whatever they say. It is one
for each command's environment and folder (a profile may read either). Where it cannot be used -- the profile prints
something (every command's output would start with it), moves to another folder, or a shell that read the file says
anything else than the login shell did -- the command runs with `bash -lc` as before, and the executor's log says so,
once for each reason."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

#: The profile files a login shell may read: a snapshot is taken again once one of them changes (or appears, or
#: goes). "~" is its environment's HOME.
MARKED = ("/etc/profile", "/etc/bashrc", "/etc/bash.bashrc", "/etc/profile.d", "~/.bash_profile", "~/.bash_login",
          "~/.profile", "~/.bashrc")
FRESH = 300.0              # a snapshot is taken again this long after, whatever its files say
TAKE_WAIT = 30.0           # how long a login shell may take to say its state
MOST = 32                  # the most snapshots kept (environments and folders)
#: The shell's own variables: each shell sets its own, so a snapshot neither keeps nor compares them.
OWN = {"BASH", "BASHOPTS", "BASHPID", "BASH_ALIASES", "BASH_ARGC", "BASH_ARGV", "BASH_ARGV0", "BASH_CMDS",
       "BASH_COMMAND", "BASH_EXECUTION_STRING", "BASH_LINENO", "BASH_LOADABLES_PATH", "BASH_REMATCH", "BASH_SOURCE",
       "BASH_SUBSHELL", "BASH_VERSINFO", "BASH_VERSION", "COLUMNS", "COMP_WORDBREAKS", "DIRSTACK", "EPOCHREALTIME",
       "EPOCHSECONDS", "EUID", "FUNCNAME", "GROUPS", "HISTCMD", "LINENO", "LINES", "OLDPWD", "OPTERR", "OPTIND",
       "PIPESTATUS", "PPID", "PWD", "RANDOM", "SECONDS", "SHELLOPTS", "SHLVL", "SRANDOM", "UID", "_"}
#: What a shell says of its state, each part tagged, NUL-separated (the login shell's, and a probe's).
DUMP = r"""for __v in $(builtin compgen -v); do
  case " $LIGHTHOUSE_SHELL_OWN " in *" $__v "*) continue;; esac
  __d=$(builtin declare -p "$__v" 2>/dev/null) || continue
  __f=${__d#declare }; __f=${__f%% *}
  case "$__f" in *r*) continue;; esac
  builtin printf 'VAR\0%s\0' "$__d"
done
builtin printf 'PWD\0%s\0' "$PWD"
builtin printf 'FLAGS\0%s\0' "$-"
builtin printf 'FUNCS\0%s\0' "$(builtin declare -f)"
builtin printf 'FUNCNAMES\0%s\0' "$(builtin declare -F)"
builtin printf 'ALIASES\0%s\0' "$(builtin alias -p)"
builtin printf 'SHOPT\0%s\0' "$(builtin shopt -p)"
builtin printf 'SET\0%s\0' "$(builtin set +o)"
builtin printf 'TRAPS\0%s\0' "$(builtin trap -p)"
builtin printf 'UMASK\0%s\0' "$(builtin umask)"
builtin printf 'LIMITS\0%s\0' "$(builtin ulimit -a)"
"""
#: The variable DUMP reads OWN from, in its environment alone (never the command's).
OWN_VAR = "LIGHTHOUSE_SHELL_OWN"


def _said(stdout: bytes) -> Optional[Dict[str, object]]:
    """DUMP's output as {tag: text, "VAR": [its entries, sorted]}; None where it is not DUMP's alone (the profile
    printed something)."""
    parts = stdout.decode("utf-8", "replace").split("\0")
    if parts and parts[-1] == "":
        parts.pop()
    if len(parts) % 2 or not parts or parts[0] not in ("VAR", "PWD"):
        return None
    got: Dict[str, object] = {"VAR": []}
    for tag, text in zip(parts[0::2], parts[1::2]):
        if tag == "VAR":
            got["VAR"].append(text)  # type: ignore[union-attr]
        else:
            got[tag] = text
    got["VAR"] = sorted(got["VAR"])  # type: ignore[arg-type]
    return got


def _name(entry: str) -> str:
    """A `declare -p` entry's variable: `declare -x NAME="..."` -> NAME."""
    rest = entry.split(" ", 2)[2] if entry.count(" ") >= 2 else ""
    return rest.split("=", 1)[0]


def build(said: Dict[str, object], env: Dict[str, str]) -> str:
    """The file a shell reads (BASH_ENV) to be in the state `said` (DUMP's, of the login shell started with `env`)."""
    entries: List[str] = list(said["VAR"])  # type: ignore[arg-type]
    names = {_name(e) for e in entries}
    lines = ["# The state of a login shell once its profile ran (the executor's shells.py): read in its place."]
    lines += [e for e in entries if _name(e) != "BASH_ENV"]
    lines += [f"builtin unset {k}" for k in sorted(env) if k.isidentifier() and k not in names and k not in OWN
              and k != "BASH_ENV"]                                  # (its profile unset it)
    lines.append(str(said.get("FUNCS") or ""))
    for line in str(said.get("FUNCNAMES") or "").splitlines():
        flags, _, name = line.rpartition(" ")
        if "x" in flags.split(" ")[-1]:
            lines.append(f"builtin export -f {name}")
    lines.append(str(said.get("ALIASES") or ""))
    lines.append(str(said.get("SET") or ""))                        # (before shopt: `set +o posix` resets some)
    # (`shopt -u compatNN` left out: off is how a shell starts, and saying so is not nothing in bash 5 -- it sets
    # BASH_COMPAT, "", which the login shell never had; one a profile set, `-s`, is kept, after its BASH_COMPAT)
    lines += [line for line in str(said.get("SHOPT") or "").splitlines()
              if not line.endswith((" login_shell", " restricted_shell"))
              and not (line.startswith("shopt -u compat") and line[len("shopt -u compat"):].isdigit())]
    lines.append(str(said.get("TRAPS") or ""))
    lines.append(f"builtin umask {said.get('UMASK')}")
    kept = [e for e in entries if _name(e) == "BASH_ENV"]
    lines.append(kept[0] if kept else "builtin unset BASH_ENV")      # (BASH_ENV as the login shell had it)
    return "\n".join(line for line in lines if line) + "\n"


def _differs(a: Dict[str, object], b: Dict[str, object]) -> Optional[str]:
    """The first part where two DUMPs differ (a variable by its name); None: the same."""
    for tag in sorted(set(a) | set(b)):
        if a.get(tag) == b.get(tag):
            continue
        if tag == "VAR":
            one, two = set(a.get("VAR") or []), set(b.get("VAR") or [])  # type: ignore[arg-type]
            names = sorted({_name(e) for e in one ^ two})
            return "variable " + ", ".join(names[:3])
        return tag.lower()
    return None


def marks(home: Optional[str]) -> Tuple:
    """The profile files' times (MARKED), as they are now."""
    got = []
    for path in MARKED:
        if path.startswith("~/"):
            if not home:
                continue
            path = os.path.join(home, path[2:])
        try:
            st = os.stat(path)
            got.append((path, st.st_mtime_ns, st.st_size))
        except OSError:
            got.append((path, None, None))
    return tuple(got)


class Snapshots:
    """A backend's snapshots (module doc), each in a file of its own in a folder of its own -- removed at `close`.
    `say` the executor's log (once for each reason a snapshot is not used)."""

    def __init__(self, bash: str, say: Optional[Callable[[str], None]] = None):
        self.bash = bash
        self.say = say or (lambda text: print(f"executor: {text}", file=sys.stderr, flush=True))
        self.folder = tempfile.mkdtemp(prefix="executor-shells-")
        self._lock = threading.Lock()
        self._kept: Dict[str, Tuple[float, Tuple, Optional[str]]] = {}   # key -> (taken, its marks, its file or None)
        self._taking: Dict[str, threading.Lock] = {}
        self._said: set = set()
        self.taken = 0                                                   # (how many were taken: tests')

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)

    def argv(self, command: str, env: Dict[str, str], cwd: str) -> Tuple[List[str], Dict[str, str]]:
        """How `command` runs in `cwd` with `env`: with its login shell's snapshot, else `bash -lc` -> (argv, env)."""
        path = self.snapshot(env, cwd)
        if path is None:
            return [self.bash, "-lc", command], env
        return [self.bash, "--noprofile", "-lc", command], {**env, "BASH_ENV": path}

    def snapshot(self, env: Dict[str, str], cwd: str) -> Optional[str]:
        """The file of the login shell's state for `env` in `cwd` -- taken now where none is kept, or it is stale; None
        where none can be used (module doc)."""
        key = hashlib.sha256(json.dumps([self.bash, cwd, sorted(env.items())]).encode()).hexdigest()[:24]
        now_marks = marks(env.get("HOME"))
        with self._lock:
            lock = self._taking.setdefault(key, threading.Lock())
        with lock:                                     # (commands at once: one takes it, the rest wait for it)
            kept = self._kept.get(key)
            if kept is not None and kept[1] == now_marks and time.monotonic() - kept[0] < FRESH:
                return kept[2]
            path, why = self._take(key, env, cwd)
            if why is not None and why not in self._said:
                self._said.add(why)
                self.say(f"commands run with bash -lc, not a snapshot of it: {why}")
            with self._lock:
                if kept is not None and kept[2] is not None and kept[2] != path:
                    try:
                        os.unlink(kept[2])
                    except OSError:
                        pass
                self._kept[key] = (time.monotonic(), now_marks, path)
                while len(self._kept) > MOST:              # (the oldest let go)
                    old = min(self._kept, key=lambda k: self._kept[k][0])
                    gone = self._kept.pop(old)[2]
                    if gone:
                        try:
                            os.unlink(gone)
                        except OSError:
                            pass
            return path

    def _dump(self, argv: List[str], env: Dict[str, str], cwd: str) -> Tuple[Optional[Dict[str, object]], str]:
        """DUMP said by a shell -> (what it said, else None; why not)."""
        try:
            got = subprocess.run(argv + [DUMP], env={**env, OWN_VAR: " ".join(sorted(OWN | {OWN_VAR, "__v", "__d",
                                                                                           "__f"}))},
                                 cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, timeout=TAKE_WAIT)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, f"its login shell did not say its state ({exc})"
        if got.returncode != 0:
            return None, f"its login shell ended with {got.returncode} saying its state"
        if got.stderr.strip():
            return None, "its profile writes to stderr, which every command's output would start with"
        said = _said(got.stdout)
        if said is None:
            return None, "its profile prints something, which every command's output would start with"
        return said, ""

    def _take(self, key: str, env: Dict[str, str], cwd: str) -> Tuple[Optional[str], Optional[str]]:
        """The snapshot for `env` in `cwd` taken, written, and checked against the login shell -> (its file, None), or
        (None, why it is not used)."""
        self.taken += 1
        said, why = self._dump([self.bash, "-lc"], env, cwd)
        if said is None:
            return None, why
        if os.path.realpath(str(said.get("PWD") or "")) != os.path.realpath(cwd):
            return None, "its profile moves to another folder"
        path = os.path.join(self.folder, f"{key}-{time.monotonic_ns()}.sh")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(build(said, env))
        again, why = self._dump([self.bash, "--noprofile", "-lc"], {**env, "BASH_ENV": path}, cwd)
        differs = None if again is None else _differs(said, again)
        if again is None or differs is not None:
            os.unlink(path)
            return None, (f"a shell that read its snapshot failed: {why}" if again is None else
                          f"a shell that read its snapshot has another {differs} than its login shell")
        return path, None
