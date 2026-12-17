"""Agy's launcher (DESIGN.md, "Step 20c": its plugin's `launcher` part): how it is started: its arguments, its
environment, its models, its settings. Moved at step 20c from its facts and launch modules and its class's settings.

How Antigravity's CLI (agy) is started (its class's `launch`, for the runtime's agents and `ag antigravity ...` alike):
agy on its Gemini API route, that API pointed at a hook server that runs its hook (hook.py), for this run only:

    --settings '{"modelProvider": "gemini", ...}'     agy calls the Gemini API itself, not Google's Cloud Code API
    GOOGLE_GEMINI_BASE_URL  "http://127.0.0.1:<port>[/h/<gatherer>][/r/<run>][/a/<channel>]/l/<limit><path>"

The hook server relays to where agy would have gone: GOOGLE_GEMINI_BASE_URL as the environment has it, else
https://generativelanguage.googleapis.com. The key (GEMINI_API_KEY), the model and everything else stay as they were;
nothing is written to agy's settings.json (`--settings` is for the session only -- settings given with it are kept,
`modelProvider` set over them). Each agy conversation is a channel in the run's group.

<limit> is where agy compacts by itself, 256,000 tokens (its class's OWN_LIMIT), for the context manager to keep under
(its `harness_limit_fraction` of it).

agy's title call names no conversation: the run (`/r/<run>`, the id of the process agy runs as: `Run.pid`) says which
it is for. A conversation resumed by id (`--conversation <id>`) is claimed for the run (`Launch.session`); a new one is
not.

`--append-system-prompt <text>` is Lighthouse's, not agy's (its facts' `instruction_args`: agy has no option for it):
taken out of agy's arguments and kept for the run, by the run's process, for agy's hook to add after the system
instruction of each of the run's calls:

    <home>/runs/antigravity/<run>.txt

The run's directory is kept the same way, beside them, for the hook to use when agy names none: agy states its
`Command Working Directory:` only when it has a workspace, and run in a folder it does not trust yet, with its first
message given (`--prompt-interactive`), it has none:

    <home>/runs/antigravity/<run>.cwd

A run's files stay while its process does; the next launch clears those whose process is gone (`tidy`). The hook
reads them (hook.py's `Told`, which has its own copy of `path`: the two sides share nothing else).
"""

import json
import os
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple
from ..base import (Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower, Harness, Kind, Part, RenameError,
                   Shape, ToolCall, ToolResult, ask_arg, menu_of, other_view, output_of, picked, rule, typed_in)
from ..base import LauncherBase
import json
import os
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlsplit
from lighthouse.agents.execution.model_calls.relays import HookServers
from ..launching import Launch, LaunchError, Run
from lighthouse.utils.processes import running


#: `command`'s permission modes, as Claude Code names them, in agy's options.
PERMISSIONS = {"auto": ["--mode", "auto"], "acceptEdits": ["--mode", "accept-edits"], "plan": ["--mode", "plan"],
               "bypassPermissions": ["--dangerously-skip-permissions"]}


#: Its Gemini API route, set for a session (`--settings`).


#: An option ag's launcher takes for agy and agy does not (`instruction_args`): what to add to its instructions, for
#: the run -- its hook adds it to the system instruction of each of the run's calls.
APPEND = "--append-system-prompt"


KINDS = ("txt", "cwd")                  # its instructions, its directory


def path(home: str, run: str, kind: str = "txt") -> str:
    return os.path.join(home, "run", "runs", "antigravity", f"{run}.{kind}")


def keep(home: str, run: str, text: Optional[str], kind: str = "txt") -> None:
    """`text` kept as the run's instructions (`kind` "txt") or its directory ("cwd"); None: the run has none (a file
    left by an earlier process of the same id removed)."""
    p = path(home, run, kind)
    if text is None:
        try:
            os.remove(p)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(p + ".tmp", p)


def tidy(home: str) -> None:
    """The files of runs whose process is gone, removed."""
    folder = os.path.dirname(path(home, "0"))
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        run, _, kind = name.partition(".")
        if kind not in KINDS or not run.isdigit():
            continue
        if not running(int(run)):                      # another user's process counts as still there
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


DEFAULT_API = "https://generativelanguage.googleapis.com"
BASE_URL, KEY = "GOOGLE_GEMINI_BASE_URL", "GEMINI_API_KEY"
PROVIDER = {"modelProvider": "gemini"}                          # agy's Gemini API route (its 1.1.13 changelog)


def instructions_of(args: List[str]) -> Tuple[Optional[str], List[str]]:
    """(the run's instructions, `--append-system-prompt`'s -- the last given -- or None; the arguments without it)."""
    out, told, i = [], None, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            out += args[i:]
            break
        if a == APPEND and i + 1 < len(args):
            told, i = args[i + 1], i + 2
            continue
        if a.startswith(APPEND + "="):
            told, i = a[len(APPEND) + 1:], i + 1
            continue
        out.append(a)
        i += 1
    return told, out


def session_args(args: List[str]) -> Tuple[List[str], Optional[str]]:
    """(agy's arguments, `modelProvider: "gemini"` set in its `--settings`, or added; the conversation they resume by
    id, else None). Raises LaunchError for settings that are not inline JSON, or that name another provider."""
    out, settings, session, i = [], {}, None, 0
    while i < len(args):
        a = args[i]
        if a == "--":
            out += args[i:]
            break
        name, _, value = a.partition("=") if a.startswith("--") else (a, "", "")
        if name in ("--settings", "--conversation") and not value and i + 1 < len(args):
            value, i = args[i + 1], i + 1
        if name == "--settings":
            try:                        # shortcut: inline JSON only, not agy's settings-file path; read the file if asked
                settings = json.loads(value)
            except ValueError:
                settings = None
            if not isinstance(settings, dict):
                raise LaunchError("ag takes agy's --settings as an inline JSON object")
            if settings.get("modelProvider", "gemini") != "gemini":
                raise LaunchError("ag hooks agy on its Gemini API route only (modelProvider \"gemini\")")
        elif name == "--conversation":
            session = value
            out += ["--conversation", value]
        else:
            out.append(a)
        i += 1
    return ["--settings", json.dumps({**settings, **PROVIDER}), *out], session


def launch(h, run: Run, settings: Dict[str, Any], home: str) -> Launch:
    """agy on its Gemini API route, GOOGLE_GEMINI_BASE_URL pointed at the hook server -- started if none with its
    upstream is running (not in a dry run)."""
    told, args = instructions_of(run.args)
    args, session = session_args(args)
    if not run.env.get(KEY) and not run.dry_run:
        raise LaunchError(f"agy's Gemini API route needs a key: set {KEY}")
    url = urlsplit(run.env.get(BASE_URL) or DEFAULT_API)
    origin, path = f"{url.scheme}://{url.netloc}", url.path.rstrip("/")
    options = {"adaptor": run.adaptor} if run.adaptor else {}
    server_url, _ = HookServers(home).serving(h.hook, origin, int(settings["port"]), run.dry_run,
                                              f"{BASE_URL} already points at a hook server ag started ({origin})", "",
                                              options)
    named = None if run.dry_run or not run.pid else str(run.pid)              # the process agy runs as
    server_url += (f"/h/{run.group}" if run.group else "") + (f"/r/{named}" if named else "") \
        + (f"/a/{run.channel}" if run.channel else "") \
        + f"/l/{h.OWN_LIMIT}"                       # where it compacts by itself: the context manager keeps under it
    if named:
        tidy(home)
        keep(home, named, told or None)
        keep(home, named, os.path.abspath(run.cwd or os.getcwd()), "cwd")
    return Launch([*run.command, *args], {**run.env, BASE_URL: server_url + path},
                  [f"{BASE_URL}={server_url + path} -> {origin}{path}",
                   f"agy's own limit: {h.OWN_LIMIT} tokens, where it compacts by itself; the context manager keeps "
                   f"under it"], session)


class AgyLauncher(LauncherBase):
    """Agy's launcher part (its harness class's members of it)."""

    def command(self, session: str, resume: bool = False, model: Optional[str] = None,
                permission_mode: Optional[str] = None, fullscreen: bool = True,
                instructions: Optional[str] = None, cwd: Optional[str] = None) -> List[str]:
        """Its own options: `--add-dir <cwd>`, `--model`, the permission mode (PERMISSIONS), the run's instructions
        (`instruction_args`), and `--conversation <id>` to resume. It takes no id for a new conversation: the id is known
        from its first call.

        `--add-dir`: the directory it is started in made its workspace. agy has one otherwise only in a folder the user
        has trusted it with (its settings' `trustedWorkspaces`); in another, it asks first -- and given its first
        message (`first_prompt`), sends that while it asks, telling its model it has no workspace, and naming no
        `Command Working Directory` in its calls. So the session's own directory is trusted, without asking (nothing
        is saved to its settings); it asks as before of any other."""
        return [*(["--add-dir", cwd] if cwd else []), *(["--model", model] if model else []),
                *PERMISSIONS.get(permission_mode or "", []),
                *(self.instruction_args(instructions) if instructions else []),
                *(["--conversation", session] if resume else [])]

    def first_prompt(self, text: str) -> List[str]:
        """`--prompt-interactive=<text>`: agy takes no prompt after `--`. The `=` keeps a message starting with `-` its value."""
        return [f"--prompt-interactive={text}"]

    def instruction_args(self, text: str) -> List[str]:
        """agy has no option that adds to its instructions; ag's launcher takes APPEND for it (not passed on), and its
        hook adds the text after the system instruction of each of the run's calls."""
        return [APPEND, text]

    def models(self, env: Optional[Dict[str, str]] = None) -> dict:
        """The models it lists (`agy models`, on its Gemini API route: GEMINI_API_KEY in `env`); none without a key."""
        env = dict(env or os.environ)
        agy = shutil.which("agy", path=env.get("PATH"))
        if not env.get("GEMINI_API_KEY") or agy is None:
            return {"models": [], "default": None}
        try:
            done = subprocess.run([agy, "--settings", json.dumps(PROVIDER), "models"], env=env, capture_output=True,
                                  text=True, timeout=30, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return {"models": [], "default": None}
        found = []
        for line in done.stdout.splitlines():
            slug, _, title = line.partition("\t")
            if title.strip() and slug.strip() and " " not in slug.strip():
                found.append({"slug": slug.strip(), "name": title.strip(), "description": ""})
        return {"models": found, "default": None}

    hooked_env = ("GOOGLE_GEMINI_BASE_URL",)
    #: Where it compacts by itself (agy 1.4.12, measured): its count of a conversation -- the last call's
    #: promptTokenCount and its own estimate of what came since -- at 256,000 tokens, its model's window (1,048,576)
    #: whatever; no setting or variable changes it.
    OWN_LIMIT = 256_000
    defaults = {"command": ["agy"], "port": 4213, "env": {}}
    setting_notes = {
        "command": "Antigravity's CLI, run on its Gemini API route (needs GEMINI_API_KEY)",
        "port": "the first port a hook server tries",
        "env": "extra environment for agy (and nothing else)",
    }

    def launch(self, run, settings: Dict[str, Any], home: str):
        return launch(self, run, settings, home)
