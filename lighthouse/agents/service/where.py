"""Lighthouse's home, which the agent layer keeps to in this process -- LIGHTHOUSE_HOME's, else ~/.lighthouse, or the one it was
pointed at (`lighthouse --home`, a test's home) -- with ag's home in it, and how ag names what is in it: shared code,
which the application runs in its own process (DESIGN.md, "The boundary"). The application keeps its own data at the
top of Lighthouse's home (lighthouse/platform/src/shared/home_folder.ts: the layout), and starts the home's daemon on it
(client.py's `chosen`). LIGHTHOUSE_HOME and ~/.lighthouse are never read: they are the user's own ag's.

    home()           Lighthouse's home: its folder
    ag_home()        ag's home in it, <home>/ag: LIGHTHOUSE_HOME of every agent Lighthouse starts, and what the agent layer reads
                     of ag's files
    point_at(home)   the agent layer of this process kept to Lighthouse's home `home` from now on (what it kept open to
                     the one before closed); the home before
    close_kept()     what the agent layer of this process keeps open to the home it keeps to, closed (point_at's
                     first step: a test's harness that puts the home before back itself, lighthouse/testing's HomeBase)
    group_key(name)  a group's name as ag keys it -- its folder's, its unsafe characters `_` -- which a change the agent
                     layer rings (a Ring) names it by
    serving(url)     this process named the platform serving ag's home, at `url`, where ag finds it (ag's platform.py:
                     <ag home>/platform.json -- `lighthouse actors`, agapps outside an agent, `ag home merge`'s check)
    stopped(url)     that taken back, as the platform stops
"""

import os

from lighthouse.core import home as _home


def home() -> str:
    return _home.LIGHTHOUSE


def ag_home() -> str:
    return _home.HOME


def close_kept() -> None:
    from lighthouse.agents import db as store
    store.close_kept()                       # the connections kept to the home (db.py's `kept_group_db`)


def point_at(home: str) -> str:
    close_kept()                             # what it kept open to the home before
    return _home.point_at(home)


def group_key(name: str) -> str:
    return os.path.basename(_home.group_dir(name or ""))
