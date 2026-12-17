"""`lighthouse agents`: the other agents of this session's group, and the coordinator agents over them -- each asked of
the lighthouse app's tools (actors_<op>: DESIGN.md, "Step 37") through the platform (LIGHTHOUSE_PLATFORM's), as this agent,
as `lighthouse apps call` calls them and the agent's own tools do: the app makes the agent layer's calls as it (37.3c:
AgentAPI 11.0 answers the platform alone), and keeps its watches and the list's folders itself.

    lighthouse agents [--all]                   the agents of the group that are not closed (--all: every one): each one's
                                        id, name, status, harness, directory, what it was last asked and its recap; and
                                        the coordinator agents over this one, the nearest first (a coordinator agent's:
                                        the agents under its folder)
    lighthouse agents coordinators              the coordinator agents over this agent, the nearest first (a coordinator
                                        agent's: and those over folders inside its own)
    lighthouse agents show <agent>              one agent: that, what it said last, the files its latest turn changed
    lighthouse agents who <file>                which agents changed the file in the last day, the latest first (one of another
                                        group by its id and group alone)
    lighthouse agents send <agent> <message>    a message to the agent (- for the message: read from stdin), which it gets in
                                        its conversation now -- as a new turn, or in the one it is running -- saying who
                                        it is from. `coordinator`: the coordinator agent of the nearest folder that holds
                                        this agent and those given --with <agent> (any group's); none: nothing sent
    lighthouse agents new [--like A] [--cwd D] [--harness H] [--model M] [--name N] [--folder F] [--group G] [--<app>]
                       [--subagent [--stay]] <message>
                                        a new agent in the group, started with the message: in D, on H and M, as given,
                                        else as agent A has them, else as this one; in the platform's list, in folder F
                                        (a path, made if new). --<app> (or --app <app>): the agent of a new instance of
                                        an app that starts one of its own, working with the user in that app, in the
                                        platform, on D. --subagent: a subagent of this agent's, for an independent part
                                        of its task -- where it goes, the platform's to say; made the lead of its
                                        folder, this agent is told so. It is closed once it has answered; --stay: open
                                        after its answer, for follow-ups, until this agent closes it once done with it
                                        (unless the user touched it: `show` says so; then the user's to close)
    lighthouse agents apps                      the apps that start an agent of their own (`new --<app>`): each one's name and
                                        what it is
    lighthouse agents when <agent> [--note T]   an update in this agent's conversation once the agent is done (with T, said back)
    lighthouse agents watches | unwatch <n>     what this agent asked to be told and has not been; one of them dropped
    lighthouse agents wait <agent>... [--timeout N]
                                        until each agent is done (as `when` tells it), or N seconds (600): each one's
                                        status and its whole final reply
    lighthouse agents close [<agent>]           this agent closed once its turn is over (a subagent need not: it is closed once
                                        it has answered, unless started with --stay); or an agent it started -- one
                                        started with --stay once done with it, unless the user touched it -- or, a
                                        coordinator agent's, one in its scope -- now
    lighthouse agents save <agent> [--folder F | --no-folder]
                                        the agent saved for later, as the bookmark in the platform's list saves one;
                                        put in folder F too (made if new), or at the top (--no-folder)
    lighthouse agents unsave <agent>            no longer saved (it stays in its folder)
    lighthouse agents folders                   the platform's list as one tree: the folders holding agents this one
                                        reaches (every folder, for a coordinator agent over everything or over a
                                        folder), those agents in each (each with its group), and those at the top
    lighthouse agents folder new <F> | rename <F> <name> | move <F> <G|top> [--group <grp>] | split <F> | delete <F>
                                        a folder made (empty), renamed, put in folder G (or at the top), or deleted
                                        (what was in it moved up into the folder it was in); --group: everything in it
                                        then put in that group, the folder's group setting that group; split: a new
                                        group named after it, the same -- these two only when the user asks
    lighthouse agents move <agent>... <F|top> [--group <group>]
                                        agents, of any groups, put in folder F (made if new), or at the top; --group:
                                        each then put in that group too, staying where it is filed (only when the user
                                        asks)
    lighthouse agents alone <agent>             the agent taken out of every group, staying where it is filed (only when
                                        the user asks)

A folder is named by its path: its name after those of the folders it is in, joined by "/" (`Harnesses/Codex`), from
the list's top -- a coordinator agent's over a folder, from its folder down; `top` is the top (its folder). A group is
no folder: folders only organise the platform's list, and an agent shares its group's context whatever folder it is
in.
`lighthouse groups set <F> <group> --move` puts everything in a folder in one group.

An agent is named by its id (or its first characters), its name, or `coordinator` for the nearest coordinator agent
over this one. Who asks is the
agent the command's session was started as (LIGHTHOUSE_AGENT, which the platform sets in every session it starts: the id
every part of Lighthouse knows the agent by), else that session as its harness says (CLAUDE_CODE_SESSION_ID,
CODEX_THREAD_ID: a harness the platform did not start -- a codex thread's id is not the agent's), else `--as <id>`: the
platform answers it as that agent, and only with the agents it reaches -- where the run it asks from carries that
agent's run token (LIGHTHOUSE_RUN_TOKEN, which the agent service gives each run it launches: a bearer header on the
platform's routes; step 32.2b), else not as one whose run was given one. The platform is LIGHTHOUSE_PLATFORM's (which it
sets too), else the platform serving the home names itself there (<home>/platform.json:
lighthouse/agents/context/platform.py). `--json` prints its answer as JSON, as the tool answers it: a field that is null
left out (37.3c)."""

import argparse
import errno
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from typing import List, Optional

from lighthouse.agents.execution import harnesses
from . import config

ACTOR_VARS = ("LIGHTHOUSE_AGENT", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")   # the asker's id: the platform's, else its harness's
PLATFORM_VAR = "LIGHTHOUSE_PLATFORM"
RUN_TOKEN_VAR = "LIGHTHOUSE_RUN_TOKEN"       # its run's token (lighthouse/utils/run_token.py's VAR): what shows who asks
NO_PLATFORM = "no platform serves this home ({home}: none named in its platform.json)"
TIMEOUT = 120               # a message may open the agent's terminal first
#: Every op, asked of the lighthouse app's tool actors_<op> (37.3c: none of the agent service itself)
PLATFORM_OPS = ("list", "coordinators", "show", "who", "send", "new", "apps", "when", "watches", "unwatch", "wait",
                "close", "save", "unsave", "folders", "folder", "move", "alone")
WAIT_SECONDS = 600          # how long `wait` waits at most, by default
WAIT_MORE = 60              # how much longer than that its call waits for the answer
NOTE = "said"               # what a tool's answer says after its JSON (a wait cut short as Lighthouse restarted), kept
#: A connection refused by the sandbox the command runs in, not by the platform -- macOS's seatbelt and Linux's seccomp,
#: as Codex runs its commands: no network, even to this machine.
SANDBOXED = (errno.EPERM, errno.EACCES)


class ActorsError(Exception):
    pass


def actor_id(env=None, given: Optional[str] = None) -> Optional[str]:
    env = os.environ if env is None else env
    return given or next((env[v] for v in ACTOR_VARS if env.get(v)), None)


def run_token(env=None) -> Optional[str]:
    """The run token of the agent run this command runs in (RUN_TOKEN_VAR), None where it has none."""
    env = os.environ if env is None else env
    return env.get(RUN_TOKEN_VAR) or None


def platform_url(env=None) -> Optional[str]:
    """LIGHTHOUSE_PLATFORM's address, else the one the platform serving the home names there (config.py's `platform_file`:
    ag_harness/platform.py's file, read here as the command imports nothing of the harness's side)."""
    env = os.environ if env is None else env
    if env.get(PLATFORM_VAR):
        return env[PLATFORM_VAR].rstrip("/")
    try:
        with open(config.platform_file(), encoding="utf-8") as fh:
            return str(json.load(fh)["url"]).rstrip("/")
    except (OSError, ValueError, KeyError, TypeError):
        return None


def ask(url: str, op: str, body: dict, api: str = "actors", timeout: float = TIMEOUT) -> dict:
    """The platform's answer to `op` (of /api/<api>/: `lighthouse agents`'s, or `lighthouse apps`'s), its run's token (`run_token`)
    carried as a bearer header, waited for `timeout` seconds at most; ActorsError with its error's text."""
    from lighthouse.utils import run_token as tokens
    token = run_token()
    req = urllib.request.Request(f"{url}/api/{api}/{op}", data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json",
                                          **({tokens.HEADER: tokens.bearer(token)} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            raise ActorsError(json.loads(exc.read()).get("error") or f"the platform answered {exc.code}") from None
        except ValueError:
            raise ActorsError(f"the platform answered {exc.code}") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if getattr(reason, "errno", None) in SANDBOXED:
            raise ActorsError(f"a sandbox keeps this command from reaching the platform at {url} ({reason}): run the "
                              "same command again outside the sandbox -- in Codex, with sandbox_permissions "
                              '"require_escalated" -- as it only talks to the platform on this machine') from None
        raise ActorsError(f"no platform answers at {url} ({reason}): agents reach one another "
                          f"through the platform that runs them") from None


def _body(op: str, me: str, opts: argparse.Namespace, flagged: Optional[str]) -> dict:
    """`op`'s arguments: {agent, ...} -- as the lighthouse app's tool actors_<op> takes them."""
    body: dict = {"actor": me}
    if op == "list" and opts.all:
        body["all"] = True
    if op in ("show", "close") and getattr(opts, "actor", None):
        body["ref"] = opts.actor
    if op == "who":
        body["path"] = os.path.abspath(os.path.expanduser(opts.file))
    if op == "send":
        body.update({"ref": opts.actor, "text": _words(opts.message), "with_actors": list(opts.with_)})
    if op == "new":
        if opts.app and flagged and opts.app != flagged:
            raise ActorsError(f"an agent is one app's at most: --{flagged} or --app {opts.app}, not both")
        given = {k: getattr(opts, k) for k in ("like", "cwd", "harness", "model", "name", "group") if getattr(opts, k)}
        if given.get("cwd"):
            given["cwd"] = os.path.abspath(os.path.expanduser(given["cwd"]))
        body.update({"text": _words(opts.message), **given, **({"place": opts.folder} if opts.folder else {}),
                     **({"app": opts.app or flagged} if (opts.app or flagged) else {}),
                     **({"subagent": True} if opts.subagent else {}),
                     **({"stay": True} if opts.subagent and opts.stay else {})})
    if op == "wait":
        body.update({"refs": list(opts.actors), "seconds": opts.timeout})
    if op in ("save", "unsave", "alone"):
        body["ref"] = opts.actor
    if op == "save":
        if opts.folder is not None:
            body["folder"] = opts.folder
        if opts.unfiled:
            body["unfiled"] = True
    if op == "folder":
        body.update({"do": opts.do, "name": opts.name, **({"to": opts.to} if opts.do in ("rename", "move") else {}),
                     **({"group": opts.group} if getattr(opts, "group", None) else {})})
    if op == "when":
        body.update({"ref": opts.actor, "note": opts.note or ""})
    if op == "unwatch":
        body["watch"] = opts.watch
    if op == "move":
        if len(opts.actors) < 2:
            raise ActorsError("move which agents where? `lighthouse agents move <agent>... <folder|top>`")
        body.update({"refs": opts.actors[:-1], "folder": opts.actors[-1], **({"group": opts.group} if opts.group else {})})
    return body


def _platform(op: str, me: str, opts: argparse.Namespace, flagged: Optional[str]) -> dict:
    """`op`'s answer: the lighthouse app's tool actors_<op> (DESIGN.md, step 37.2), called as the agent `me` through the
    platform (POST /api/apps/agent/call, as `lighthouse apps call` calls one), its JSON read back."""
    url = platform_url()
    if not url:
        raise ActorsError(NO_PLATFORM.format(home=config.home()) + ": agents reach one another through the "
                          "platform that runs them")
    body = _body(op, me, opts, flagged)
    body.pop("actor", None)
    waits = max(float(opts.timeout), 0) + WAIT_MORE if op == "wait" else TIMEOUT   # (its call: the wait, and more)
    got = ask(url, "agent/call", {"actor": me, "tool": f"actors_{op}", "args": body}, api="apps", timeout=waits)
    said = "".join(str(c.get("text") or "") for c in got.get("content") or [] if isinstance(c, dict))
    if got.get("isError"):
        raise ActorsError(said or f"actors_{op}: the platform answered nothing")
    try:
        answer, end = json.JSONDecoder().raw_decode(said.strip())
    except ValueError:
        raise ActorsError(f"actors_{op}: not the JSON it answers ({said[:200]!r})") from None
    if not isinstance(answer, dict):
        return {}
    after = said.strip()[end:].strip()             # (a wait's words after its answer: cut short, waited its most)
    return {**answer, NOTE: after} if after else answer


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="lighthouse agents", description="The other agents of this session's group, and the "
                                 "coordinator agent that coordinates them.")
    ap.add_argument("--as", dest="who", help="ask as this agent (its id), not the session the command runs in")
    ap.add_argument("--json", action="store_true", help="print the answer as JSON")
    ap.add_argument("--all", action="store_true", help="with no command (a list): closed agents too")
    sub = ap.add_subparsers(dest="op")
    ls = sub.add_parser("list", help="the agents of the group that are not closed")
    ls.add_argument("--all", action="store_true", help="closed ones too")
    sub.add_parser("show", help="one agent: what it was asked, said last, and changed").add_argument("actor", metavar="agent")
    sub.add_parser("who", help="which agents changed a file in the last day").add_argument("file")
    send = sub.add_parser("send", help="a message to an agent (`coordinator`: the coordinator agent over you, and the "
                                       "agents given --with)")
    send.add_argument("actor", metavar="agent")
    send.add_argument("--with", dest="with_", action="append", default=[], metavar="ACTOR",
                      help="with `coordinator`: another agent in the conflict (its id, of any group); the message goes "
                           "to the coordinator agent of the nearest folder that holds you all")
    send.add_argument("message", nargs="+", help="its words (- reads them from stdin)")
    sub.add_parser("coordinators", help="the coordinator agents over you, the nearest first")
    sub.add_parser("apps", help="the apps that start an agent of their own: `new --<app>` starts one")
    new = sub.add_parser("new", help="a new agent in the group, started with a message")
    new.add_argument("--like", help="in the directory, harness and model of this agent")
    new.add_argument("--cwd", help="the directory it works in")
    new.add_argument("--harness", choices=harnesses.runnable(), help="the harness it runs on (default: the --like agent's, else yours)")
    new.add_argument("--model")
    new.add_argument("--name", help="its name in the platform")
    new.add_argument("--folder", help="in this folder of the platform's list (a path, made if new)")
    new.add_argument("--group", help="a coordinator agent's over several groups: the group it starts in")
    new.add_argument("--app", metavar="APP",
                     help="the agent of a new instance of this app, which starts one of its own: it works with the "
                          "user in the app, in the platform, on the directory (`lighthouse agents apps` lists such apps; "
                          "--<app> is the same)")
    new.add_argument("--subagent", action="store_true",
                     help="a subagent of yours, for an independent part of your task (several at once: parallel "
                          "work); it is closed once it has answered, unless --stay")
    new.add_argument("--stay", action="store_true",
                     help="with --subagent: it stays open once it has answered, for your follow-ups, until you close "
                          "it (`lighthouse agents close <id>`) once done with it -- unless the user touched it "
                          "(`lighthouse agents show <id>` says so): then it is the user's to close")
    new.add_argument("message", nargs="+", help="its first message (- reads it from stdin)")
    when = sub.add_parser("when", help="an update in your conversation once an agent is done")
    when.add_argument("actor", metavar="agent")
    when.add_argument("--note", default="", help="what to do then: said back in the message")
    sub.add_parser("watches", help="what you asked to be told, and have not been yet")
    sub.add_parser("unwatch", help="drop one of them").add_argument("watch", type=int)
    wait = sub.add_parser("wait", help="until each agent is done: each one's status and whole final reply")
    wait.add_argument("actors", nargs="+", metavar="agent")
    wait.add_argument("--timeout", type=float, default=WAIT_SECONDS, metavar="N",
                      help=f"wait N seconds at most (default {WAIT_SECONDS}); those not done are said as they are")
    sub.add_parser("close", help="you closed once your turn is over; or an agent you started, now").add_argument(
        "actor", nargs="?", metavar="agent", help="an agent you started (or, a coordinator agent, one in your scope); none: you")
    save = sub.add_parser("save", help="an agent saved for later, put in a folder too if given")
    save.add_argument("actor", metavar="agent")
    where = save.add_mutually_exclusive_group()
    where.add_argument("--folder", help="put in this folder (a path, made if new)")
    where.add_argument("--no-folder", dest="unfiled", action="store_true",
                       help="put at the top (a coordinator agent's over a folder: its folder's), in no folder")
    sub.add_parser("unsave", help="an agent no longer saved for later").add_argument("actor", metavar="agent")
    sub.add_parser("folders", help="the list's folders holding agents you reach, and what is in each")
    move = sub.add_parser("move", help="agents, of any groups, put in a folder (made if new), or at the top")
    move.add_argument("actors", nargs="+", metavar="agent", help="the agents, then the folder's path (or `top`)")
    move.add_argument("--group", help="each then put in this group too, staying where it is filed: it shares with its "
                                      "agents then, with its task; only when the user asks")
    sub.add_parser("alone", help="an agent taken out of every group: it works on its own, sharing context with no one, "
                                 "staying where it is filed; only when the user asks").add_argument("actor", metavar="agent")
    folder = sub.add_parser("folder", help="a folder made, renamed, moved, given a group of its own, or deleted")
    do = folder.add_subparsers(dest="do", required=True)
    do.add_parser("new", help="a new folder, empty").add_argument("name")
    rename = do.add_parser("rename", help="a folder renamed, what is in it still in it")
    rename.add_argument("name", help="its path")
    rename.add_argument("to", help="its new name")
    moved = do.add_parser("move", help="a folder, and all in it, put in another folder (or at the top)")
    moved.add_argument("name", help="its path")
    moved.add_argument("to", help="the other folder's path, or `top`")
    moved.add_argument("--group", help="then everything in it put in this group (its group setting too), each staying "
                                       "where it is filed; only when the user asks")
    do.add_parser("split", help="a folder given a group of its own, named after it: everything in it put there, its "
                                "group setting; it stays a folder; only when the user asks").add_argument("name")
    do.add_parser("delete", help="a folder deleted: what was in it moves up into the folder it was in").add_argument("name")
    return ap


def _words(parts: List[str]) -> str:
    return sys.stdin.read() if parts == ["-"] else " ".join(parts)


def app_flag(argv: List[str]) -> tuple:
    """`lighthouse agents new`'s --<app> (an app that starts an agent of its own, by its name: which apps do, the platform
    knows, so any name is passed on and it says if none is one) taken out of `argv` -> (the rest, the app's name or
    None). An app's name: lower case letters, digits and _."""
    valued = {"--like", "--cwd", "--harness", "--model", "--name", "--folder", "--group", "--app", "--as"}
    known = valued | {"--json", "--all", "--help", "-h", "--subagent", "--stay"}
    at, i = None, 0
    while i < len(argv):                                   # the command: the first word not an option's
        if argv[i] in valued:
            i += 2
            continue
        if not argv[i].startswith("-"):
            at = i if argv[i] == "new" else None
            break
        i += 1
    if at is None:
        return argv, None
    rest, app, value = list(argv[:at + 1]), None, False
    for arg in argv[at + 1:]:
        if not value and app is None and arg.startswith("--") and arg not in known and \
                re.fullmatch(r"[a-z][a-z0-9_]*", arg[2:]):
            app = arg[2:]
            continue
        value = arg in valued and not value
        rest.append(arg)
    return rest, app


def main(argv: List[str]) -> int:
    argv, flagged = app_flag(list(argv))
    opts = parser().parse_args(argv)
    op = opts.op or "list"
    try:
        me = actor_id(given=opts.who)
        if not me:
            raise ActorsError("which agent asks? Run it in an agent's shell, where its harness says which session it is "
                              "(or give --as <id>)")
        got = _platform(op, me, opts, flagged)
    except ActorsError as exc:
        print(f"lighthouse agents: {exc}", file=sys.stderr)
        return 1
    note = got.pop(NOTE, None) if not opts.json else None
    print(json.dumps(got, indent=2) if opts.json else shown(op, got))
    if note:
        print(note)
    return 0


# ---- what each answer prints

def _short(path: str) -> str:
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def _place(cwd: Optional[str]) -> str:
    return " in " + _short(cwd) if cwd else ""


def _over(a: dict) -> str:
    """A coordinator agent as a line names it: "the coordinator agent over ..." its node."""
    over = a.get("over")
    return "the coordinator agent" + (f' over the folder "{over}"' if over else "")


def _who(a: dict) -> str:
    """An agent in a line: its id, its name, whether it is a coordinator agent or the asker, its status, harness, place."""
    app = a.get("app") if isinstance(a.get("app"), dict) else None
    marks = [m for m in (_over(a) if a.get("gatherer_agent") else None,
                         f"{app.get('label') or app.get('name')}'s agent" if app else None,
                         "saved" if a.get("saved") else None, 'in "%s"' % a["folder"] if a.get("folder") else None,
                         "touched by the user" if a.get("touched") else None,
                         "of the group %s" % a["group"] if a.get("group") and a.get("show_group") else None,
                         "you" if a.get("you") else None) if m]
    name = ' "%s"' % a["name"] if a.get("name") else ""
    what = ", ".join(x for x in (a.get("status"), a.get("harness")) if x)
    return str(a.get("id")) + name + (" (%s)" % ", ".join(marks) if marks else "") + (" -- " + what if what else "") \
        + ("," if what and a.get("cwd") else "") + _place(a.get("cwd"))


def _ago(at) -> str:
    if not at:
        return ""
    s = max(0, int(time.time() - at))
    return f"{s}s ago" if s < 90 else f"{s // 60} min ago" if s < 5400 else f"{s // 3600} h ago"


def _quoted(label: Optional[str]) -> str:
    return "everything" if label == "everything" else f'"{label}"'


def _over_line(over: List[dict], node: Optional[str]) -> str:
    """The coordinator agents over the asker, as a list's first line."""
    if not over:
        return ("No coordinator agent is over your folder." if node else
                "No coordinator agent is over you: the user can start one over any folder of the list.")
    return "Coordinator agents over " + ("your folder" if node else "you") + ", the nearest first: " + ", ".join(
        f"{_quoted(a.get('over'))} ({a['id']})" for a in over) + "."


#: What a list of agents ends with: how an agent links one in a reply (the agent layer's actor_guide.py's `actor_link`;
#: each agent's `link` in the answer, as the actors_* tools give it).
LINK_ONE = "To name one to the user, link it: [its name](ag://agents/<its id>)."


def _link(a: dict) -> str:
    """How an agent links agent `a` in a reply: `[its name](ag://agents/<id>)` -- its `link` as the answer gives it."""
    name = (a.get("name") or "").replace("[", "(").replace("]", ")") or str(a.get("id"))
    return f"[{name}]({a.get('link') or 'ag://actors/' + str(a.get('id'))})"


def shown(op: str, got: dict) -> str:
    if op == "list":
        node = got.get("node")
        several = len({a.get("group") for a in got["actors"] if a.get("group")}) > 1
        head = (f"Agents under your folder {_quoted(node)}" if node else f"Agents of the group {got['gatherer']}")
        lines = [_over_line(got.get("over") or [], node), f"{head} (you are {got['you']}):"]
        for a in got["actors"]:
            lines.append(f"- {_who({**a, 'show_group': several})}")
            if a.get("asked"):
                lines.append(f"    last asked: {a['asked']}")
            if a.get("recap"):
                lines.append(f"    recap: {a['recap']}")
        if got.get("closed"):
            lines.append(f"({got['closed']} closed, not listed: --all lists them.)")
        lines.append(LINK_ONE)
        return "\n".join(lines)
    if op == "coordinators":
        lines = [_over_line(got.get("over") or [], got.get("node"))]
        lines += [f"- {_who(a)}" for a in got.get("over") or []]
        if got.get("node"):
            lines.append(f"Coordinator agents over folders inside yours: " + ("none" if not got.get("under") else ""))
            lines += [f"- {_who(a)}" for a in got.get("under") or []]
        return "\n".join(lines)
    if op == "show":
        lines = [f"Agent {_who(got)}", f"It was asked: {got.get('asked') or '(nothing yet)'}"]
        if got.get("said"):
            lines.append(f"It said last: {got['said']}")
        now = got.get("now") or {}
        if now.get("kind") == "call":
            lines.append(f"Doing now: {now.get('text')}")
        elif now.get("kind") == "thinking":
            lines.append("Doing now: thinking")
        lines.append("Files its latest turn changed: " + (", ".join(got["changed"]) if got.get("changed") else "none"))
        lines.append(f"To name it to the user: {_link(got)}")
        return "\n".join(lines)
    if op == "who":
        if not got["actors"]:
            return f"No agent changed {got['path']} in the last day."
        return "\n".join([f"Agents that changed {got['path']} in the last day, the latest first:"]
                         + [f"- {a['id']} (in the group {a.get('group')}, which doesn't share with yours): {a['how']} it {_ago(a['at'])}"
                            if a.get("other") else f"- {_who(a)}: {a['how']} it {_ago(a['at'])}" for a in got["actors"]])
    if op == "send":
        to = got["to"]
        who = f"{_over(to)} ({to['id']})" if to.get("gatherer_agent") else \
            "agent %s" % to["id"] + (' ("%s")' % to["name"] if to.get("name") else "")
        return f"Sent to {who}: it gets your message now, as a new turn or during the one it is running."
    if op == "apps":
        apps = got.get("apps") or []
        if not apps:
            return "No app here starts an agent of its own."
        return "\n".join(["Apps that start an agent of their own (`lighthouse agents new --<app>`):"]
                         + [f"- --{x['name']}: {x.get('label') or x['name']}" + (f", {x['about']}" if x.get("about") else "")
                            for x in apps])
    if op == "new":
        a = got["actor"]
        app = got.get("app") if isinstance(got.get("app"), dict) else None
        if app:
            label = app.get("label") or app.get("name")
            return (f"Started agent {a['id']} ({a.get('harness')},{_place(a.get('cwd'))}), {label}'s agent, with your "
                    f"message. It works with the user in {label}, in the platform, whose panel shows beside its "
                    f"conversation.")
        started = f"Started agent {a['id']} ({a.get('harness')},{_place(a.get('cwd'))}) with your message" \
            + (f', in the folder "{a["folder"]}".' if a.get("folder") else ".") \
            + f" To name it to the user: {_link(a)}"
        return started + (f"\n\n{got['lead']}" if got.get("lead") else "")
    if op == "when":
        t = got["target"]
        return (f"Watch {got['watch']}: an update comes in your conversation once agent {t['id']} is done"
                + (f" (it is {t['status']} now)." if t.get("status") else "."))
    if op == "watches":
        if not got["watches"]:
            return "You are waiting to be told nothing."
        return "\n".join([f"- watch {w['watch']}: agent {w['target'].get('id')}'s turn over" + (f" -- {w['note']}" if w.get("note") else "")
                          for w in got["watches"]])
    if op == "unwatch":
        return f"Watch {got['dropped']} dropped."
    if op == "wait":
        said = []
        for a in got["actors"]:
            who = f"Agent {a['id']}" + (' ("%s")' % a["name"] if a.get("name") else "")
            if not a.get("done"):
                said.append(f"{who} is not done yet ({a.get('status')}): wait again, or be told with "
                            f"`lighthouse agents when {a['id']}`.")
            elif a.get("reply"):
                said.append(f"{who} is done ({a.get('status')}). Its final reply:\n{a['reply']}")
            else:
                said.append(f"{who} is done ({a.get('status')}), saying nothing.")
        return "\n\n".join(said)
    if op == "close":
        a = got["actor"]
        if got.get("pending"):
            return "You will be closed once your turn is over: end it with your answer."
        if a.get("you"):
            return "You are closed."
        return f"Closed agent {a['id']}" + (' ("%s")' % a["name"] if a.get("name") else "") + "."
    if op in ("save", "unsave"):
        a = got["actor"]
        who = "Agent %s" % a["id"] + (' ("%s")' % a["name"] if a.get("name") else "")
        where = 'in the folder "%s"' % a["folder"] if a.get("folder") else "at the top"
        if not a.get("saved"):
            return f"{who} is no longer saved ({where})."
        return f"{who} is saved for later, {where}."
    if op == "move":
        where = 'in the folder "%s"' % got["folder"] if got.get("folder") else "at the top"
        if got.get("group"):
            where += f", in the group {got['group']}"
        several = len({a.get("group") for a in got["actors"] if a.get("group")}) > 1
        return "\n".join([f"Now {where}:"] + [f"- {_who({**a, 'folder': None, 'show_group': several})}"
                                                for a in got["actors"]])
    if op == "alone":
        return (f"{_who({**got['actor'], 'folder': None})} works on its own now, where it is filed: it shares context "
                "with no other agent, and no other agent with it. Put it in a group (`lighthouse groups agent <id> "
                "<group>`) to bring it back.")
    if op in ("folders", "folder"):
        lines = []
        if op == "folder":
            moved = f", everything in it put in the group {got['group']}" if got.get("group") else ""
            lines.append({"new": 'Folder "{name}" made.', "rename": 'Folder "{name}" renamed "{to}".',
                          "move": ('Folder "{name}" put in "{to}"' if got.get("to") else 'Folder "{name}" put at the top')
                          + moved + ".",
                          "split": 'Folder "{name}" has a group of its own now, {group}: everything in it was put '
                                   'there, and what starts in it joins it. It stays a folder.',
                          "delete": 'Folder "{name}" deleted: what was in it moved up a level.'}[got["done"]].format(**got))
        where = f"your folder {_quoted(got['node'])}" if got.get("node") else "the list"
        every: List[dict] = []

        def gather(node: dict) -> None:
            every.extend(node["actors"])
            for f in node["folders"]:
                gather(f)
        gather(got)
        several = len({a.get("group") for a in every if a.get("group")}) > 1
        if not got["folders"] and not got["actors"] and not got["closed"]:
            lines.append(f"{where[0].upper() + where[1:]} has no folders, and no agents you reach at its top.")
            return "\n".join(lines)
        lines.append(f"Folders in {where}:" if got["folders"] else f"{where[0].upper() + where[1:]} has no folders.")

        def counts(node: dict) -> str:
            return f" ({node['closed']} closed)" if node.get("closed") else ""

        def tree(node: dict, depth: int) -> None:
            pad = "  " * depth
            for f in node["folders"]:
                lines.append(f'{pad}- folder "{f["path"]}"' + (" -- closed" if f.get("shut") else "")
                             + ("" if f["actors"] or f["folders"] or f["closed"] else " (empty)") + counts(f))
                lines.extend(f"{pad}    {_who({**a, 'folder': None, 'show_group': several})}" for a in f["actors"])
                tree(f, depth + 1)
        tree(got, 0)
        if got["actors"] or got["closed"]:
            lines.append(("- at your folder's top" if got.get("node") else "- at the top") + counts(got))
            lines.extend(f"    {_who({**a, 'folder': None, 'show_group': several})}" for a in got["actors"])
        return "\n".join(lines)
    return json.dumps(got, indent=2)
