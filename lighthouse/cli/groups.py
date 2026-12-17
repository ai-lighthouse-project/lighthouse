"""`lighthouse groups`: the home's groups, and who shares context with whom -- read, and changed by name as the platform's
Manage groups and an agent's Group row (its Chat's Details) change them -- asked of the platform (LIGHTHOUSE_PLATFORM's, as for `lighthouse agents`) over its
local API (POST /api/groups/manage), as `lighthouse agents` asks it. For the user, from any shell; a coordinator agent uses
it only when the user asks it to.

    lighthouse groups [list]                            every group, with how many agents (and app windows) it has; and the
                                                agents on their own
    lighthouse groups show <group>                      one group: its agents and app windows, and the folder each is filed
                                                in; the folders whose group setting names it
    lighthouse groups set <path> <group>|alone|unset [--move]
                                                the folder's group setting: the group what starts in it gets (unset:
                                                what the folder it is in gives); --move: everything in it now put in
                                                that group too, each staying where it is filed -- the way to put a
                                                whole folder in one group
    lighthouse groups folder <path> own                 the folder given a group of its own: a new group named after it,
                                                its group setting, everything in it put there ("parent" is refused: a
                                                folder is part of no group)
    lighthouse groups agent <agent> alone|folder|<group>
                                                the agent on its own (alone), in the group the folder it is filed in
                                                gives (folder), or in that group -- staying where it is filed
    lighthouse groups app <id> <group>                  an app window (its instance's id, four characters at least) in that
                                                group, staying where it is filed
    lighthouse groups merge <group> <into>              every agent and app window of the group put in <into>, the group
                                                gone; nothing moves in the list (--folder and --keep are refused)
    lighthouse groups rename <group> <title>            its title: no one's context changes

A group is no place in the platform's list: it is who shares context with whom. An agent or an app window is in its own
group wherever it is filed, and moves to another only when asked (`actor`, `app`, `set --move`, `folder own`, `merge`);
a folder's group setting only says what starts in it gets. Each change says first who starts and stops sharing context
with whom, then is made; `--dry-run` only says it. A path is a folder's names from the list's top, joined by "/"
(`making_ag/Work/Figures`: a group's box of before is a folder named after the group). An agent is named by its id
(four characters at least) or its name. `--json` prints the answer as JSON. Standard library only."""

import argparse
import json
import sys
from typing import List

from . import actors, config


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="lighthouse groups", description="The home's groups: who shares context with whom.")
    ap.add_argument("--json", action="store_true", help="print the answer as JSON")
    ap.add_argument("--dry-run", action="store_true", help="say what a change would do, and change nothing")
    sub = ap.add_subparsers(dest="op")
    sub.add_parser("list", help="every group, and how many agents it has")
    sub.add_parser("show", help="one group: its agents and where each is filed").add_argument("group")
    folder = sub.add_parser("folder", help="a folder given a group of its own (own), everything in it put there "
                                           "(parent: refused, a folder is part of no group)")
    folder.add_argument("path", help="the folder's path, from the list's top (`making_ag/Work/Figures`)")
    folder.add_argument("to", choices=("own", "parent"))
    actor = sub.add_parser("agent", aliases=["actor"], help="an agent on its own (alone), in the group its folder gives (folder), or in a "
                                          "group, staying where it is filed")
    actor.add_argument("actor", metavar="agent", help="its id (or its first characters) or its name")
    actor.add_argument("to", help="alone, folder (the group the folder it is filed in gives), or a group's name or "
                                  "title")
    app = sub.add_parser("app", help="an app window in a group, staying where it is filed")
    app.add_argument("app", help="its instance's id (four characters at least)")
    app.add_argument("to", help="a group's name or title")
    setting = sub.add_parser("set", help="a folder's group setting: the group what starts in it gets")
    setting.add_argument("path", help="the folder's path, from the list's top (`making_ag/Work/Figures`)")
    setting.add_argument("group", help="a group's name or title, alone (on its own), or unset (what the folder it is "
                                       "in gives)")
    setting.add_argument("--move", action="store_true",
                         help="also put everything in it now in that group, each staying where it is filed")
    merge = sub.add_parser("merge", help="every agent of a group put in another, the group gone; nothing moves in the "
                                         "list")
    merge.add_argument("group")
    merge.add_argument("into", help="the group its agents join")
    merge.add_argument("--folder", help=argparse.SUPPRESS)               # (before the untie: refused now, saying why)
    merge.add_argument("--keep", action="store_true", help=argparse.SUPPRESS)
    rename = sub.add_parser("rename", help="a group's title")
    rename.add_argument("group")
    rename.add_argument("title")
    for change in (folder, actor, app, setting, merge, rename):          # after the command too: `lighthouse groups folder P own --dry-run`
        change.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS,
                            help="say what it would do, and change nothing")
    return ap


def main(argv: List[str]) -> int:
    opts = parser().parse_args(argv)
    op = opts.op or "list"
    op = "actor" if op == "agent" else op          # (`agent`, `actor` before the rename: the platform's op `actor`)
    body = {"op": "group" if op == "set" else op, "dry_run": bool(opts.dry_run)}
    for k in ("group", "path", "to", "actor", "app", "into", "folder", "keep", "title", "move"):
        v = getattr(opts, k, None)
        if v not in (None, False):
            body[k] = v
    if op == "set" and body.get("group") == "unset":
        body["group"] = ""
    try:
        url = actors.platform_url()
        if not url:
            raise actors.ActorsError(actors.NO_PLATFORM.format(home=config.home()) + ": the groups are changed by the "
                                     "platform")
        got = actors.ask(url, "manage", body, api="groups")
    except actors.ActorsError as exc:
        print(f"lighthouse groups: {exc}", file=sys.stderr)
        return 1
    if opts.json:
        print(json.dumps(got, indent=2))
    else:
        print("\n".join(got.get("said") or []))
        if opts.dry_run and op not in ("list", "show"):
            print("Nothing changed (--dry-run).")
    return 0
