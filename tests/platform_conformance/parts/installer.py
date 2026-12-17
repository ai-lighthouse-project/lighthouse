"""installer/: which apps are installed -- found, staged, installed from a folder or a git repository, updated,
uninstalled; Lighthouse's index and an app of it installed in the background (the first run's retry); the catalog; the
agents' requests to install, answered by the user (application_layer/installer/ (finding.py, installing.py,
first_run.py), app_catalog.py, app_requests.py, api/app_catalog.py's routes, apps/manage_apps.py's calls; `lighthouse apps
install|update|uninstall`).

Rules held: the catalog -- every app installed, what it gives agents and costs them, what it may do, where it came
from, its windows open; the folders that could not load; those to install, Lighthouse's index's -- by the route and by
apps.catalog alike, the folders read again first (`found`: what was put there or taken away by hand); a folder staged
(what it is, its id), discarded; staged and installed, then in the catalog; uninstalled, gone from the catalog, its data
kept unless asked; a git repository staged at its newest commit with no history, an update staged saying what changes,
installed in its place (refused without `update`), apps.updates naming one with a newer commit; a URL git cannot clone
refused in git's words; the refusals -- no app, no source, no staging, one installed already, one not installed, one on
LIGHTHOUSE_APPS_PATH, one of Lighthouse's, a system capability asked, a newer protocol, a manifest that is wrong; Settings'
calls (manage_apps) answering as the routes do, their refusals `invalid`; an index's app retried in the background,
failing with git's words, then installed; one staged by its index name; an agent's install and uninstall asked of the
user, listed (with who asks), approved or declined once, its answer read by its id."""

import http.client
import json
import os
import shutil
import subprocess
import time

#: Lighthouse's index for this part's platform (session.py's `index`): one app whose repository is not there until a
#: scenario makes it, and one that is never cloned (no network).
INDEX = """[[apps]]
name = "inkwell"
label = "Inkwell"
description = "an inkwell for your notes"
source = "file://{tmp}/repos/lighthouse-inkwell"
default = true
needs = "a pen"

[[apps]]
name = "stamp"
label = "Stamp"
source = "https://example.invalid/lighthouse-stamp.git"
"""

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


def _copy(s, name: str, where: str = "") -> str:
    """The test app Notepad copied to a folder of the test's (`where`, else <tmp>/src/<name>), named `name`."""
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "apps", "notepad")
    dest = where or os.path.join(s.tmp, "src", name)
    shutil.copytree(src, dest)
    toml = os.path.join(dest, "app.toml")
    with open(toml) as fh:
        text = fh.read().replace('name = "notepad"', f'name = "{name}"', 1).replace('"notepad.', f'"{name}.')
    with open(toml, "w") as fh:
        fh.write(text)
    return dest


def _git(folder: str, *args: str) -> None:
    subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main", *args], cwd=folder,
                   env={**os.environ, **GIT_ENV}, check=True, capture_output=True)


def _repository(folder: str) -> str:
    """`folder` made a git repository of one commit -> its file:// URL, as Lighthouse's index names an app's."""
    _git(folder, "init", "-q")
    _git(folder, "add", ".")
    _git(folder, "commit", "-qm", "first")
    return "file://" + folder


def _get(s, path: str):
    """A read of the platform's own origin, not said (a scenario's wait)."""
    conn = http.client.HTTPConnection("127.0.0.1", s.d.port, timeout=60)
    conn.request("GET", path, headers={"Host": f"127.0.0.1:{s.d.port}"})
    r = conn.getresponse()
    got = json.loads(r.read() or b"null")
    conn.close()
    return got


def _call(s, call: str, args: dict) -> dict:
    """A call on a page's own connection, not said (what it answers at once is a race: the first run's own)."""
    with s._page() as page:
        return page.call(call, args)


def _settled(s, name: str, seconds: float = 60.0):
    """The catalog once app `name` of the index is no longer waiting or installing: ("installed", its entry) or
    ("available", its entry)."""
    end = time.time() + seconds
    while True:
        got = _get(s, "/api/apps/catalog")
        mine = next((a for a in got.get("installed") or [] if a["name"] == name), None)
        if mine is not None:
            return "installed", mine
        mine = next((a for a in got.get("available") or [] if a["name"] == name), None)
        if mine is None or mine.get("state") not in ("waiting", "installing") or time.time() > end:
            return "available", mine
        time.sleep(0.1)


def scenario_the_catalog(s):
    """GET /api/apps/catalog; apps.catalog the same."""
    s.http("GET", "/api/apps/catalog")
    s.page("apps.catalog", {})


def scenario_staged_discarded_installed_uninstalled(s):
    """A folder staged and discarded; staged and installed; in the catalog; uninstalled."""
    folder = _copy(s, "jotter")
    _, staged = s.http("POST", "/api/apps/stage", {"source": folder})
    s.http("POST", "/api/apps/discard", {"id": (staged or {}).get("id")})
    _, staged = s.http("POST", "/api/apps/stage", {"source": folder}, label="staged again")
    s.http("POST", "/api/apps/install", {"id": (staged or {}).get("id")})
    _, got = s.http("GET", "/api/apps/catalog", label="the catalog after")
    s.saw("installed", sorted(a["name"] for a in (got or {}).get("installed") or []))
    s.http("POST", "/api/apps/uninstall", {"name": "jotter"})
    s.http("POST", "/api/apps/uninstall", {"name": "jotter"}, label="again")


def scenario_what_it_refuses(s):
    """A staging of a folder that is no app, of none; an install of no staging; then the rest of its refusals."""
    os.makedirs(os.path.join(s.tmp, "empty"), exist_ok=True)
    s.http("POST", "/api/apps/stage", {"source": os.path.join(s.tmp, "empty")}, label="no app.toml")
    s.http("POST", "/api/apps/stage", {"source": ""}, label="no source")
    s.http("POST", "/api/apps/install", {"id": "nope"}, label="no such staging")
    s.http("POST", "/api/apps/stage", {"source": os.path.join(s.tmp, "nowhere")}, label="no such folder")
    s.http("POST", "/api/apps/uninstall", {"name": "notepad"}, label="one on LIGHTHOUSE_APPS_PATH")
    s.http("POST", "/api/apps/uninstall", {"name": "settings"}, label="one of Lighthouse's")
    s.http("POST", "/api/apps/uninstall", {}, label="no name")
    _, staged = s.http("POST", "/api/apps/stage", {"source": _copy(s, "fresh")}, label="fresh staged")
    s.http("POST", "/api/apps/install", {"id": (staged or {}).get("id"), "update": True}, label="an update of none")
    s.http("POST", "/api/apps/discard", {"id": (staged or {}).get("id")}, label="fresh discarded")
    s.http("POST", "/api/apps/install", {"id": (staged or {}).get("id")}, label="a staging discarded")
    for label, name, old, new in (
            ("a system capability", "chatty", "[capabilities]\n", "[capabilities]\nchat = true\n"),
            ("a newer protocol", "later", 'lighthouse = "1.3"', 'lighthouse = "9.0"'),
            ("a manifest that is wrong", "wrong", 'instances = "per-folder"', 'instances = "lots"')):
        folder = _copy(s, name)
        toml = os.path.join(folder, "app.toml")
        with open(toml) as fh:
            text = fh.read()
        with open(toml, "w") as fh:
            fh.write(text.replace(old, new, 1))
        s.http("POST", "/api/apps/stage", {"source": folder}, label=label)
    s.saw("nothing left staged", sorted(os.listdir(os.path.join(s.home, "apps", ".incoming"))))


def scenario_from_a_git_repository(s):
    """A local git repository staged (at its newest commit, no history) and installed; a new commit: apps.updates
    names it, its update staged says what changes, refused as an install, installed as an update, its data kept;
    uninstalled with its data; a URL git cannot clone refused in git's words."""
    folder = _copy(s, "quill")
    url = _repository(folder)
    _, staged = s.http("POST", "/api/apps/stage", {"source": url})
    sid = (staged or {}).get("id") or "-"
    s.saw("no history", os.path.exists(os.path.join(s.home, "apps", ".incoming", sid, ".git")))
    s.http("POST", "/api/apps/install", {"id": sid})
    data = os.path.join(s.home, "apps", "quill", "data")
    os.makedirs(data, exist_ok=True)
    with open(os.path.join(data, "kept.txt"), "w") as fh:
        fh.write("kept")
    s.page("apps.updates", {}, label="no update yet")
    with open(os.path.join(folder, "app.toml"), "a") as fh:                   # its next version: a new tool
        fh.write('\n[[tools]]\nname = "ring"\ndescription = "Ring."\n')
    _git(folder, "commit", "-qam", "a tool")
    s.page("apps.updates", {}, label="an update")
    _, staged = s.http("POST", "/api/apps/stage", {"source": url}, label="the update staged")
    sid = (staged or {}).get("id") or "-"
    s.http("POST", "/api/apps/install", {"id": sid}, label="installed again")
    s.http("POST", "/api/apps/install", {"id": sid, "update": True}, label="updated")
    s.saw("its data kept", sorted(os.listdir(data)) if os.path.isdir(data) else None)
    s.http("GET", "/api/apps/catalog", label="the catalog after")
    s.http("POST", "/api/apps/uninstall", {"name": "quill", "data": True})
    s.saw("its folder", os.path.exists(os.path.join(s.home, "apps", "quill")))
    s.http("POST", "/api/apps/stage", {"source": "file://" + os.path.join(s.tmp, "no-repository")},
           label="no repository there")


def scenario_by_the_system_tier(s):
    """Settings' calls (manage_apps), as the routes answer: a folder staged, discarded; staged, installed,
    uninstalled; their refusals `invalid`; a retry of no app of the index's; an answer to no request."""
    folder = _copy(s, "ledger")
    got = s.page("apps.stage", {"source": folder})
    s.page("apps.discard", {"id": (got.get("value") or {}).get("id") or "-"})
    got = s.page("apps.stage", {"source": folder}, label="staged again")
    s.page("apps.install", {"id": (got.get("value") or {}).get("id") or "-"})
    s.page("apps.install", {"id": "nope"}, label="no such staging")
    s.page("apps.uninstall", {"name": "ledger"})
    s.page("apps.uninstall", {"name": "ledger"}, label="not installed")
    s.page("apps.stage", {"source": ""}, label="no source")
    s.page("apps.retry", {"name": "nope"}, label="a retry of none of the index's")
    s.page("apps.decide", {"id": "nope", "approve": True}, label="an answer to no request")


def scenario_found_by_hand(s):
    """The catalog finds what is in the folders now: an app put in the home's apps/ by hand (`found`'s added), one
    there that can't load (broken, its origin), one taken away (gone); the broken one uninstalled by its folder's
    name."""
    s.http("GET", "/api/apps/catalog", label="before")
    _copy(s, "tablet", os.path.join(s.home, "apps", "tablet"))
    s.http("GET", "/api/apps/catalog", label="put there by hand")
    smudge = _copy(s, "smudge", os.path.join(s.home, "apps", "smudge"))
    with open(os.path.join(smudge, "app.toml"), "a") as fh:
        fh.write('\n[[tools]]\nname = "x"\n')                                  # no description: it can't load
    s.http("GET", "/api/apps/catalog", label="one that can't load")
    os.remove(os.path.join(s.home, "apps", "tablet", "app.toml"))
    s.http("GET", "/api/apps/catalog", label="taken away by hand")
    s.http("POST", "/api/apps/uninstall", {"name": "smudge"}, label="the broken one uninstalled")
    s.saw("its folder", os.path.exists(os.path.join(smudge, "app.toml")))
    s.http("GET", "/api/apps/catalog", label="after")


def scenario_the_index(s):
    """Lighthouse's index (INDEX): an app of it retried (as the first run installs it) whose repository is not there:
    failed, in git's words; there now, retried: installed from git in the background; uninstalled, listed to install
    again; staged by its name."""
    got = _call(s, "apps.retry", {"name": "inkwell"})
    s.saw("retried", (got.get("value") or {}).get("name"))
    s.saw("failed", _settled(s, "inkwell"))
    _copy(s, "inkwell", os.path.join(s.tmp, "repos", "lighthouse-inkwell"))
    _repository(os.path.join(s.tmp, "repos", "lighthouse-inkwell"))
    got = _call(s, "apps.retry", {"name": "inkwell"})
    s.saw("retried again", (got.get("value") or {}).get("name"))
    s.saw("installed", _settled(s, "inkwell"))
    s.http("POST", "/api/apps/uninstall", {"name": "inkwell"})
    s.http("GET", "/api/apps/catalog", label="to install again")
    _, staged = s.http("POST", "/api/apps/stage", {"source": "inkwell"}, label="staged by its name")
    s.http("POST", "/api/apps/discard", {"id": (staged or {}).get("id")})


def scenario_an_agent_asks(s):
    """An agent's install asked of the user (`lighthouse apps install` from an agent): a request waiting, listed, approved
    once, its answer read by its id; an uninstall asked, declined; asking with nothing to install or uninstall."""
    folder = _copy(s, "scrawl")
    _, staged = s.http("POST", "/api/apps/stage", {"source": folder})
    _, asked = s.http("POST", "/api/apps/install", {"id": (staged or {}).get("id"), "actor": "c1"})
    s.http("GET", "/api/apps/requests")
    rid = ((asked or {}).get("waiting") or {}).get("id") or "-"
    s.page("apps.catalog", {}, label="as Settings lists it")
    s.page("apps.decide", {"id": rid, "approve": True})
    s.http("GET", f"/api/apps/requests/{rid}", label="its answer")
    s.page("apps.decide", {"id": rid, "approve": True}, label="answered once")
    _, asked = s.http("POST", "/api/apps/uninstall", {"name": "scrawl", "actor": "c1"}, label="an uninstall asked")
    rid = ((asked or {}).get("waiting") or {}).get("id") or "-"
    s.page("apps.decide", {"id": rid, "approve": False}, label="declined")
    s.http("GET", "/api/apps/requests", label="none waiting")
    s.http("GET", "/api/apps/requests/nope", label="no such request")
    s.http("POST", "/api/apps/install", {"id": "nope", "actor": "c1"}, label="no staging to ask for")
    s.http("POST", "/api/apps/uninstall", {"name": "nope", "actor": "c1"}, label="none installed to ask for")
    s.http("POST", "/api/apps/install", {"id": "nope", "actor": "c1", "update": True}, label="an update asked")
