"""The loader (DESIGN.md, "Step 23", 5): what the machines service sends a machine first, as one line a Python 3 there
runs -- the reach's Python is started `-I -S -q -i`, which runs each line of its standard input as it comes, so the
pipe stays the link's after it (`python3 -` would read its program to the pipe's end first). Never imported: bundle.py
reads it as text and sends it compressed in that line. It writes each answer to its standard output as a line of JSON,
reads from its standard input, writes the bundle into the machine's home where it has not that version, and runs the
link's far end from it (attach.py's `serve`). Standard library alone; Python 3.9 or newer.

    it ->  {"loader": 1, "python": [3, 11, 2]}      (or {"error": ...}: a Python too old)
       <-  {"home": "~/.lighthouse-node", "version": V, "token": T, "instance"?: true}
                                                    (`instance`, step 45: the home a Lighthouse instance of the server's,
                                                    attach.py's `serve` told so -- passed on only where true, so every
                                                    other link starts the far end as before)
    it ->  {"have": true | false, "home": <the home's real path>}
       <-  where it had not: {"files": [[path, size], ...]} and each file's bytes, in that order
    it ->  attach.py's hello, then the link's frames (lighthouse/core/link/channels.py)

The bundle is kept in <home>/bundle/<version>/ (a tree of Lighthouse's own paths); another version there is removed, but
the one the running supervisor was started from (its pid file's "script"). Anything wrong is said as {"error": ...},
and it ends.
"""


def _lighthouse_loader():
    import json
    import os
    import shutil
    import sys

    buf = bytearray()

    def say(obj):
        data = (json.dumps(obj) + "\n").encode()
        while data:
            data = data[os.write(1, data):]

    def more():
        chunk = os.read(0, 65536)
        if not chunk:
            os._exit(0)
        buf.extend(chunk)

    def line():
        while b"\n" not in buf:
            more()
        at = buf.index(b"\n")
        out = bytes(buf[:at])
        del buf[:at + 1]
        return json.loads(out)

    def exactly(n):
        while len(buf) < n:
            more()
        out = bytes(buf[:n])
        del buf[:n]
        return out

    try:
        if sys.version_info < (3, 9):
            say({"error": "Lighthouse's supervisor runs on Python 3.9 or newer, not %d.%d" % sys.version_info[:2]})
            os._exit(1)
        say({"loader": 1, "python": list(sys.version_info[:3])})
        asked = line()
        home = os.path.abspath(os.path.expanduser(asked["home"]))
        version = str(asked["version"])
        if not version or "/" in version or version.startswith("."):
            raise ValueError("not a bundle's version: %r" % version)
        os.makedirs(home, mode=0o700, exist_ok=True)
        bundles = os.path.join(home, "bundle")
        mine = os.path.join(bundles, version)
        have = os.path.isfile(os.path.join(mine, "complete"))
        say({"have": have, "home": home})
        if not have:
            files = line()["files"]
            part = "%s.part-%d" % (mine, os.getpid())
            for path, size in files:
                if path.startswith("/") or ".." in path.split("/"):
                    raise ValueError("not a bundle's path: %r" % path)
                data = exactly(int(size))
                full = os.path.join(part, *path.split("/"))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as fh:
                    fh.write(data)
            with open(os.path.join(part, "complete"), "w") as fh:
                fh.write(version)
            try:
                os.rename(part, mine)
            except OSError:                              # (another link wrote it meanwhile)
                shutil.rmtree(part, ignore_errors=True)
            try:
                with open(os.path.join(home, "run", "supervisor.pid")) as fh:
                    used = str(json.load(fh).get("script") or "")
            except (OSError, ValueError, AttributeError):
                used = ""
            for name in os.listdir(bundles):
                there = os.path.join(bundles, name)
                if name != version and not used.startswith(there + os.sep):
                    shutil.rmtree(there, ignore_errors=True)
        sys.path.insert(0, mine)
        from lighthouse.core.link import attach
    except Exception as exc:  # noqa: BLE001 - said, and it ends
        say({"error": "%s: %s" % (type(exc).__name__, exc)})
        os._exit(1)
    try:
        attach.serve(home, token=asked.get("token"), leftover=bytes(buf), version=version,
                     **({"instance": True, "server": asked.get("server"), "route": asked.get("route"),
                         "stage": asked.get("stage") is True} if asked.get("instance") is True
                        else {"connect_only": True, "return_link": asked.get("return_link") is True}
                        if asked.get("connect_only") is True else {}))
    except Exception as exc:  # noqa: BLE001
        say({"error": "%s: %s" % (type(exc).__name__, exc)})
    os._exit(0)


_lighthouse_loader()
