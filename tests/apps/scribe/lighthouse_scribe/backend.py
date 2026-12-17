"""The test app Scribe's backend (app.toml): a plain program, run as its manifest says (`python -m
lighthouse_scribe.backend`) -- `setup(lighthouse)` registers what it answers, `lighthouse.run()` serves it. An instance per
start, on a folder; `write` keeps a line as an event and tells its panels; an agent attached or detached, its panels
told who is attached now; a .scribe file guarded from its agents' own edit tools; a web page or a file handed to its
panel posted back here (`open`), what it was handed kept for a test to read (`opened`); the desktop app's link taken,
what came on it kept (`native`); an instance of an app gone taken over (`takes_over`) where its folder holds a .tex
at the top; the shared files asked for though it may not (`listing`: refused, as it asks no `docs`)."""
import json
import os
import threading

from lighthouse_app import NotFound, ToolResult, connect


def setup(lighthouse):
    """Scribe's handlers, registered on `lighthouse`."""
    lock = threading.Lock()
    opened = []                            # what its panels were handed, as they posted it here
    native = []                            # what came over the desktop app's link

    @lighthouse.instances.on_open
    def open_one(here, args):
        name = (here.instance.folder or "").rstrip("/").rsplit("/", 1)[-1]
        return {"title": name or "Scribe"}

    @lighthouse.takes_over
    def takes(instance):
        folder = instance.folder or ""
        return 2 if os.path.isdir(folder) and any(n.endswith(".tex") for n in os.listdir(folder)) else 0

    # -- its agents

    @lighthouse.tools.handle("write")
    def write(here, args, caller):
        text = str(args.get("text") or "").strip()
        if not text:
            return ToolResult.error("scribe_write takes the line's `text`")
        here.events.insert([{"type": "scribe.wrote", "payload": {"text": text},
                             "properties": {"by": caller.channel or "user"}}])
        here.panels.tell({"said": f"wrote: {text}"})
        return f"wrote: {text}"

    def agents(here, channel):
        here.panels.tell({"agents": here.agents.attached()})
    lighthouse.agents.on_attached(agents)
    lighthouse.agents.on_detached(agents)

    @lighthouse.edits.guard
    def guard(here, path, caller):
        if path.endswith(".scribe"):
            return f"{os.path.basename(path)} is the desk's: change it with scribe_write"
        return None

    # -- the desktop app's link: a target asked for at once, what comes back kept

    @lighthouse.native.on_link
    def link(link):
        link.send(json.dumps({"id": 1, "method": "Target.getTargets", "params": {}}))

        def take(text):
            with lock:
                native.append(json.loads(text) if text is not None else None)
        return take

    # -- its panel's requests

    @lighthouse.requests.post("open")
    def handed(here, body):
        with lock:
            opened.append(body)
        if here is not None:
            here.panels.tell({"said": f"opened {body.get('url') or body.get('path') or ''}"})
        return {"done": body.get("url") or body.get("path")}

    @lighthouse.requests.get("opened")
    def handed_so_far(here, query):
        with lock:
            return {"opened": list(opened)}

    @lighthouse.requests.get("native")
    def came(here, query):
        with lock:
            return {"got": list(native)}

    @lighthouse.requests.get("listing")
    def listing(here, query):                        # the shared files: not its to read (no `docs`)
        if here is None:
            raise NotFound("which Scribe?")
        return here.docs.listing(here.instance.folder or "/", here.instance.folder or "/")


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
