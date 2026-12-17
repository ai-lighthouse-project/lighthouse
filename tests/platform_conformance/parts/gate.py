"""gate/: every call of the apps' contract checked once and handed to the part that answers it, whatever the
transport (application_layer/server/apps/calls.py's `serve`, `kind_of`; apps/capabilities.py's `check`;
apps/compositor.py's principal; lighthouse_interface's capabilities.py and the definition's errors; api/panel_socket.py's
ProtocolSocket: hello, replies, streams, cancels).

Rules held: a hello says the protocol and the calls its caller may make -- the page's (the compositor's: the system
tier's and the public calls needing no instance), a panel's (its app's capabilities); a call its caller may not make
"refused"; one no one answers "not_found"; arguments not as the call takes them "invalid"; a stream's items come as
{stream, item} until it is cancelled; a call naming an instance of another app's refused."""


def _hello(p) -> dict:
    hello = dict(p.hello.get("hello") or {})
    hello["calls"] = sorted(hello.get("calls") or [])
    hello.pop("conn", None)
    return hello


def scenario_a_panel_s_hello_is_its_app_s(s):
    """Notepad's panel (no capability asked) and Shelf's (docs): each its hello's calls."""
    for app in ("notepad", "shelf"):
        inst = s.d.open(app, "g", s.work)
        s.saw(f"{app}'s hello", _hello(s.panel(app, inst)))


def scenario_what_a_caller_may_not_make(s):
    """A system call from a panel, a call no one answers, a public call needing an instance from the page."""
    inst = s.d.open("notepad", "g", s.work)
    p = s.panel("notepad", inst)
    s.panel_call(p, "home.read", {}, label="a system call from a panel")
    s.panel_call(p, "docs.listing", {"root": s.work}, label="docs from an app that did not ask for it")
    s.panel_call(p, "nope.nothing", {}, label="a call no one answers")
    s.page("events.read", {"types": ["notepad.added"]}, label="an instance's call from the page, naming none")
    s.page("agents.send", {"channel": 5}, label="arguments not as it takes them")
    s.page("agents.state", {}, label="an argument left out")


def scenario_a_stream_until_cancelled(s):
    """home.watch: its first item; ui.theme on a panel: its first; each cancelled."""
    got = s.system().panel.call("home.watch", {})
    s.saw("home.watch answered", sorted(got) if "stream" in got else got)     # (refused: why)
    s.stream("contributions.watch", {}, items=1)
    inst = s.d.open("notepad", "g", s.work)
    s.stream("ui.theme", {}, items=1, on=s.panel("notepad", inst), label="a panel's ui.theme")


def scenario_an_instance_of_another_app(s):
    """A panel's instances.close naming another app's instance: its own closed, the other's left open (a panel's call
    is bound to its own instance)."""
    mine, other = s.d.open("notepad", "g", s.work), s.d.open("scribe", "g", s.work)
    p = s.panel("notepad", mine)
    s.panel_call(p, "instances.close", {"instance": {"id": other.id, "gatherer": "g"}}, label="another app's instance")
    from lighthouse.testing import until
    until(lambda: "notepad" not in [i.app for i in s.d.instances("g")], 10)   # (closed as its backend is told)
    s.saw("open after", sorted(i.app for i in s.d.instances("g")))


def _each(conn, calls) -> dict:
    """Each call made with no arguments: its refusal (kind and message), or that it answered, or streamed (cancelled
    at once)."""
    out = {}
    for name in calls:
        got = conn.call(name, {})
        if "stream" in got:
            conn.say({"cancel": got["stream"]})
            out[name] = "streams"
        elif "error" in got:
            out[name] = [got["error"], got.get("message", "")]
        else:
            out[name] = "answers"
    return out


def scenario_every_call_s_arguments_checked(s):
    """Every call the page's connection may make, and every one a panel's (Notepad's) may, made with no arguments:
    each one's refusal of them, its words -- or that it needs none."""
    page = s.system().panel
    s.saw("the page's", _each(page, sorted(page.hello["hello"]["calls"])))
    inst = s.d.open("notepad", "g", s.work)
    p = s.panel("notepad", inst)
    s.saw("a panel's", _each(p, sorted(p.hello["hello"]["calls"])))
