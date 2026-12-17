"""files/: what an app reads of a folder's files for its panel, what the actors changed of them, the edit guard's
answer (application_layer/server/livedocs.py's listing and files, app_docs.py's HostDocs, apps/calls.py's docs.*,
api/apps.py's /api/apps/guard; Shelf, the test app that asks `docs`).

Rules held: docs.listing and docs.about of a folder; what a file is (about), a new file and folder, Go to file's
list, a listing's writers and `since`, branches none and refused; the guard's answer for an agent attached to no app
that refuses (none); the guard of an attached app that asks `edit_guard` (Scribe), and the guard's and
/api/files/changes' refusals as FastAPI answered them. A file's live document is its editor app's own since
lighthouse-fileedit 0.2 (in the app's backend): its calls -- docs.open, edit, aware, hold, state, save, clear_zone,
settle, view, put -- refused, 410 gone, in protocol 1.x until 2.0."""

import os
import time


def _write(path, text):
    with open(path, "w") as fh:
        fh.write(text)


LIVE = {"docs.open": {"client": 1}, "docs.edit": {"update": b""}, "docs.aware": {"update": b""},
        "docs.hold": {"how": "zone"}, "docs.state": {}, "docs.save": {}, "docs.clear_zone": {},
        "docs.settle": {"conflict": "c", "take": "mine"}, "docs.view": {},
        "docs.put": {"seen": "", "wanted": "", "by": {"gatherer": "g", "channel": "c1"}, "how": "live"}}  # each with its own arguments


def scenario_a_file_s_live_document_is_its_app_s(s):
    """Shelf's panel: a folder listed; each of a file's live document's calls refused (the editor app's own); a folder
    outside the instance's refused."""
    path = os.path.join(s.work, "a.txt")
    _write(path, "hello\n")
    inst = s.d.open("shelf", "g", s.work)
    one = s.panel("shelf", inst)
    s.panel_call(one, "docs.listing", {"dir": s.work, "root": s.work})
    for name, args in LIVE.items():
        s.panel_call(one, name, {"path": path, "root": s.work, **args}, label=name)
    s.panel_call(one, "docs.listing", {"dir": "/etc", "root": s.work}, label="outside its folders")


def scenario_the_edit_guard(s):
    """/api/apps/guard: an agent attached to no app that refuses: nothing said."""
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c1", {"path": s.work + "/a.txt"})
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c1", {}, label="no path")


def scenario_the_folders(s):
    """What a file is; a new file and folder, and one where one is; Go to file's list; a listing with its writers and a
    window; branches none, approve refused; writers of the folders; what an actor changed of a file
    (Chat's backend's)."""
    root = s.work
    os.makedirs(os.path.join(root, "pics"), exist_ok=True)
    with open(os.path.join(root, "pics", "p.png"), "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + bytes(range(40)))
    _write(os.path.join(root, "e.md"), "# e\n")
    inst = s.d.open("shelf", "g", s.work)
    p = s.panel("shelf", inst)
    s.saw("about text", p.call("docs.about", {"path": os.path.join(root, "e.md"), "root": root}))
    s.saw("about a picture", p.call("docs.about", {"path": os.path.join(root, "pics", "p.png"), "root": root}))
    s.saw("about nothing", p.call("docs.about", {"path": os.path.join(root, "none.md"), "root": root}))
    s.saw("a new file", p.call("docs.create", {"path": os.path.join(root, "new", "n.txt"), "root": root}))
    s.saw("a new folder", p.call("docs.create", {"path": os.path.join(root, "made"), "root": root, "folder": True}))
    s.saw("where one is", p.call("docs.create", {"path": os.path.join(root, "e.md"), "root": root}))
    s.saw("no name", p.call("docs.create", {"path": root + "/..", "root": root}))
    s.saw("Go to file", p.call("docs.files", {"dir": root, "root": root}))
    s.saw("Go to file of a file", p.call("docs.files", {"dir": os.path.join(root, "e.md"), "root": root}))
    s.saw("a listing in a window", p.call("docs.listing", {"dir": root, "root": root, "since": time.time() - 60}))
    s.saw("a listing of a file", p.call("docs.listing", {"dir": os.path.join(root, "e.md"), "root": root}))
    s.saw("branches", p.call("docs.branches", {"root": root}))
    s.saw("approved", p.call("docs.approve", {"session": "x", "on": True}))
    s.saw("writers", p.call("docs.writers", {"dirs": [root], "since": 0}))
    s.saw("changes", p.call("docs.changes", {"channel": "c1", "path": os.path.join(root, "e.md"), "since": 0}))


def scenario_the_guard_of_an_attached_app(s):
    """Scribe (`edit_guard`) attached to c1: its .scribe files denied to c1's own edit tools, others let be; the
    guard's and /api/files/changes' refusals as FastAPI answered them."""
    s.d.open("scribe", "g", channel="c1")
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c1", {"path": s.work + "/desk.scribe"}, label="a .scribe")
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c1", {"path": s.work + "/a.txt"}, label="another")
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c2", {"path": s.work + "/desk.scribe"}, label="not attached")
    s.http("POST", "/api/apps/guard?gatherer=g", {"path": s.work + "/a.txt"}, label="no channel")
    s.http("POST", "/api/apps/guard?gatherer=g&channel=c1", b"[1]", label="not an object")
    s.http("GET", "/api/files/changes?gatherer=g&channel=c1", label="changes, no path")
    s.http("GET", "/api/files/changes?gatherer=g&channel=c1&path=/x&since=soon", label="changes, no number")
    s.http("GET", "/api/files/changes?gatherer=g&channel=c1&path=/x&since=0", label="changes")
