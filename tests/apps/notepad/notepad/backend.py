"""Notepad's backend: a plain program, run as its manifest says (`python -m notepad.backend`) -- `setup(lighthouse)`
registers what it answers on the `lighthouse` object (connect()'s, or a test's FakeLighthouse's), then `lighthouse.run()`
serves it until the platform closes the connection.

- its tool `add` keeps a note as an event, and tells the open panels;
- an agent attached is told what the notepad holds, and the panels who is attached now (`{"agents": [...]}`);
- its panel's requests, each a route: `count` (how many notes, how many panels open), `remind` (a notification a few
  seconds later -- the panel closed meanwhile, or the page left: what a notification is for -- after the user's
  setting), `ticks` (a few server-sent events), `frames` (a stream of frames, each a head and bytes), `export` (the
  notes written to a file in its data folder, which the platform serves: ranges and all), `peek?path=` (whatever file
  it is asked for, which the platform serves only from the folders the app may serve), `told` (what the platform
  tells it: the panel a request comes from, who made the instance's last `add`, its home -- what Lighthouse's tests check);
- its settings ([[settings]]: how long a reminder waits, whether the panel tells its agents what the user adds), read
  once and kept as the user changes them (settings.on_change);
- the panels open, kept as each opens and closes (panels.on_open / on_close)."""
import os
import threading
import time

from lighthouse_app import LighthouseError, Invalid, Response, ToolResult, connect


def setup(lighthouse):
    """Notepad's handlers, registered on `lighthouse`."""
    panels = {}                                       # an instance's id -> its panels open
    last_add = {}                                     # an instance's id -> who made its last `add` (`told`)
    settings = {}                                     # its settings, read once, then as the user changes them

    def notes(here):
        return [e["payload"]["text"] for e in here.events.read(["notepad.added"])]

    def setting(name):
        if not settings:
            settings.update(lighthouse.settings.get())
        return settings.get(name)

    @lighthouse.instances.on_open
    def opened(here, args):
        name = (here.instance.folder or "").rstrip("/").rsplit("/", 1)[-1]
        return {"title": name or "Notepad"}

    # -- its agents

    @lighthouse.tools.handle("add")
    def add(here, args, caller):
        text = str(args.get("text") or "").strip()
        if not text:
            return ToolResult.error("notepad_add takes the note's `text`")
        here.events.insert([{"type": "notepad.added", "payload": {"text": text},
                             "properties": {"by": caller.channel or "user"}}])
        last_add[here.instance.id] = {"channel": caller.channel, "panel": caller.panel}
        here.panels.tell({"said": f"kept: {text}"})
        return f"kept: {text}"

    @lighthouse.agents.on_attached
    def attached(here, channel):
        held = notes(here)
        here.agents.tell("The notepad is empty." if not held else "The notepad holds: " + "; ".join(held),
                         channel=channel, author="the notepad")
        here.panels.tell({"agents": here.agents.attached()})

    @lighthouse.agents.on_detached
    def detached(here, channel):
        here.panels.tell({"agents": here.agents.attached()})

    # -- its panels, and its settings

    @lighthouse.panels.on_open
    def panel_opened(here, panel):
        panels.setdefault(here.instance.id, set()).add(panel)

    @lighthouse.panels.on_close
    def panel_closed(here, panel):
        panels.get(here.instance.id, set()).discard(panel)

    @lighthouse.settings.on_change
    def settings_changed(now):
        settings.clear()
        settings.update(now)

    # -- its panel's requests

    @lighthouse.requests.get("count")
    def count(here, query):
        return {"notes": len(notes(here)), "panels": len(panels.get(here.instance.id, ()))}

    @lighthouse.requests.post("remind")
    def remind(here, body, request):
        """{after?, text?} in its body -- or its query, as a link asks -- a notification after `after` seconds (the
        user's setting, by default)."""
        asked = {**request.query, **body}
        after = _number(asked, "after", float(setting("remind_after") or 5), 0.0, 60.0)
        text = str(asked.get("text") or "").strip()

        def ring():
            try:
                here.notices.send("A reminder from your notepad", text or "You asked to be reminded.",
                                  show=["ag", "system"], where={"note": text})
            except LighthouseError:                          # its instance closed meanwhile
                pass
        timer = threading.Timer(after, ring)
        timer.daemon = True                               # (none keeps its process from ending)
        timer.start()
        return {"in": after}

    @lighthouse.requests.get("ticks")
    def tick(here, query):
        return Response.events(ticks(_number(query, "n", 3, 0, 50)))

    @lighthouse.requests.get("frames")
    def framed(here, query):
        return Response.stream(frames(_number(query, "n", 3, 0, 50)))

    @lighthouse.requests.get("export")
    def export(here, query):
        path = os.path.join(lighthouse.data.folder(), f"{here.instance.id}.md")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("".join(f"- {n}\n" for n in notes(here)))
        return Response.file_at(path, "text/markdown; charset=utf-8", "notes.md", download=bool(query.get("dl")))

    @lighthouse.requests.get("peek")
    def peek(here, query):
        return Response.file_at(str(query.get("path") or ""))

    @lighthouse.requests.get("told")
    def told(here, query, request):
        """What the platform tells it: the panel this request comes from (None: none of the instance's open panels),
        the caller of the instance's last `add` ({channel, panel}), and the home it runs on (data.home)."""
        return {"panel": request.panel, "last_add": last_add.get(here.instance.id), "home": lighthouse.data.home()}


def _number(given, key, default, least, most):
    """`given[key]` as a number between `least` and `most`; `default` where it says none. Invalid: not a number."""
    try:
        got = type(default)(given.get(key) if given.get(key) not in (None, "") else default)
    except (TypeError, ValueError):
        raise Invalid(f"{key}: a number, please") from None
    return min(max(got, least), most)


def ticks(n):
    """n server-sent events, `tick` {n}, a hundredth of a second apart."""
    for i in range(n):
        time.sleep(0.01)
        yield "tick", {"n": i}


def frames(n):
    """n frames, each its number and that many bytes, then one with no data: the end."""
    for i in range(n):
        yield {"n": i}, bytes(range(i + 1))
    yield {"done": True}


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
