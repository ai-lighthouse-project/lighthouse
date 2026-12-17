"""front/: HTTP and WebSockets -- the page's files, the own-page rules every request is held to, an app's origin, the
sockets' handshakes, the desktop link (application_layer/server/app.py's OwnPage, `first_values`, `_no_route`,
`_not_valid`; api/page.py; api/common.py's `named_here`, `local_only`; api/apps.py's Origins and the desktop route;
api/page_socket.py's and panel_socket.py's acceptance; app_ports.py; server.py's MAX_BODY).

Rules held: a GET only to this host as named (403 "only the platform's own page may do that" otherwise); a write only
POST, JSON, from no other origin, to this host as named (403); PUT/PATCH/DELETE refused (403), any other method 501
"Unsupported method"; a body over MAX_BODY 400 from the page, its connection closed; no route, or a query not as the
route takes it: 404 {"error": "not found"}; the query's first value of a name kept; leading slashes made one; the page,
its manifest, icons, vendored scripts and avatars served with their types; each app's origin serving its panel, the
panel kit, its backend's routes, refusing a write from another origin; the page's socket accepted from its own origin
alone; a panel's only from its app's origin, naming an instance of its own; the desktop link only with the home's
token."""

import json
import socket

from lighthouse.testing import Panel


def _raw(s, head: bytes) -> dict:
    """A request written by hand (a body it claims and never sends): its answer's status line and headers."""
    conn = socket.create_connection(("127.0.0.1", s.d.port), timeout=30)
    try:
        conn.sendall(head)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    finally:
        conn.close()
    lines = data.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
    headers = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
    return {"status": int(lines[0].split()[1]), "connection": headers.get("connection")}


def scenario_the_page_and_its_files(s):
    """The page, its web app manifest and an icon it names, a vendored script, an actor's avatar."""
    s.http("GET", "/", label="GET / (its status and type)")
    status, manifest = s.http("GET", "/manifest.webmanifest")
    icons = [i.get("src") for i in (manifest or {}).get("icons") or []] if isinstance(manifest, dict) else []
    if icons:
        s.http("GET", icons[0], label="GET the manifest's first icon", keep=("cache-control",))
    s.http("GET", "/vendor/marked.min.js", label="GET a vendored script", keep=("content-type",))
    s.http("GET", "/vendor/nope.js")
    home = s.d.get("/api/home")
    avatars = sorted(str(a.get("avatar") or "") for g in home["gatherers"] for a in g["agents"])
    s.saw("the actors' avatars named", [bool(a) for a in avatars])
    for name in avatars[:1]:
        s.http("GET", f"/avatars/{name}.svg", label="GET an avatar", keep=("content-type",))
        s.http("GET", f"/avatars/{name}.svg?bare=1", label="GET an avatar bare", keep=("content-type",))
    s.http("GET", "/avatars/nope/nope.svg")


def scenario_reads_only_to_this_host_as_named(s):
    """A GET to a name rebound to this address: refused; to localhost, 127.0.0.1: answered."""
    for host in ("rebound.example:80", f"localhost:{s.d.port}", f"127.0.0.1:{s.d.port}"):
        s.http("GET", "/api/apps/catalog", headers={"Host": host}, label=f"GET as {host.split(':')[0]}")
    s.http("GET", "/", headers={"Host": "rebound.example:80"}, label="GET / rebound")


def scenario_writes_only_from_the_own_page(s):
    """A write: from another origin, not JSON, to a rebound name -- refused; from no origin or its own -- answered."""
    body = {"seen": [["g", "c1", 5]]}
    s.http("POST", "/api/seen", body, label="POST no origin")
    s.http("POST", "/api/seen", body, {"Origin": s.d.url}, label="POST own origin")
    s.http("POST", "/api/seen", body, {"Origin": "https://evil.example"}, label="POST another origin")
    s.http("POST", "/api/seen", json.dumps(body).encode(), {"Content-Type": "text/plain"}, label="POST not JSON")
    s.http("POST", "/api/seen", body, {"Host": "rebound.example:80"}, label="POST rebound")
    s.http("POST", "/api/seen", b"[1, 2]", label="POST not an object")
    status, _, _ = s.d.ask("POST", "/api/seen", b"{nope")              # (its message the JSON reader's own words)
    s.saw("POST not JSON at all", status)


def scenario_methods_and_paths_not_served(s):
    """Methods other than GET and POST; a path with no route; a query not as its route takes it; leading slashes; the
    query's first value."""
    for method in ("PUT", "PATCH", "DELETE"):
        s.http(method, "/api/home", {}, label=f"{method} /api/home")
    s.http("OPTIONS", "/api/home", label="OPTIONS /api/home")
    s.http("GET", "/api/nope")
    s.http("POST", "/api/nope", {})
    s.http("GET", "/api/apps/events?app=notepad&gatherer=g&instance=x&types=a&after=x", label="GET a number not one")
    s.http("GET", "//api/apps?gatherer=g", label="GET //api/apps")
    s.http("GET", "/api/apps?gatherer=nope&gatherer=g", label="GET its first value")
    s.http("GET", "/_test/flush", label="GET a control route")


def scenario_a_body_too_large(s):
    """A body over MAX_BODY: from the page, 400 and the connection closed; from elsewhere, 403."""
    head = (f"POST /api/seen HTTP/1.1\r\nHost: 127.0.0.1:{s.d.port}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {30_000_001}\r\n\r\n").encode()
    s.saw("too large, the page's", _raw(s, head))
    s.saw("too large, another origin's", _raw(s, head.replace(b"Content-Type", b"Origin: https://evil.example\r\nContent-Type")))


def scenario_the_page_s_socket(s):
    """/_lighthouse/ws on the platform's origin: from its own origin, accepted, its hello (the calls it answers); from
    another origin, none, or a rebound name: refused."""
    p = Panel(port=s.d.port, origin=s.d.url, timeout=30)
    try:
        hello = dict(p.hello.get("hello") or {})
        hello["calls"] = sorted(hello.get("calls") or [])
        s.saw("the page's hello", hello)
    finally:
        p.close()
    for origin in ("https://evil.example", "http://127.0.0.1:1"):
        try:
            Panel(port=s.d.port, origin=origin, timeout=10).close()
            s.saw(f"from {origin}", "accepted")
        except ConnectionError:
            s.saw(f"from {origin}", "refused")


def scenario_an_app_s_origin(s):
    """An app's own origin (Notepad's): its panel's entry and files, the panel kit, its backend's route, a write from
    another origin refused, the platform's routes not there, its socket from its origin alone."""
    inst = s.d.open("notepad", "g", s.work)
    origin = s.d.origin("notepad")
    port = int(origin.rsplit(":", 1)[1])
    s.http("GET", "/", port=port, label="GET its panel", keep=("content-security-policy", "x-content-type-options"))
    s.http("GET", "/_lighthouse/lighthouse.js", port=port, label="GET the panel kit", keep=("content-type",))
    s.http("GET", "/api/home", port=port, label="GET the platform's route there")
    s.http("GET", f"/api/w/g/{inst.id}/count", port=port, headers={"Origin": origin}, label="GET its backend's route")
    s.http("GET", f"/api/count?gatherer=g&instance={inst.id}", port=port, headers={"Origin": origin},
           label="GET its backend's route, in the query")
    s.http("POST", f"/api/w/g/{inst.id}/count", {}, port=port, headers={"Origin": "https://evil.example"},
           label="POST from another origin")
    for kw, label in (({"origin": s.d.url}, "the platform's origin"), ({"origin": origin}, "its own origin")):
        try:
            p = Panel(port=port, origin=kw["origin"], instance=inst, timeout=10)
            s.saw(f"its socket from {label}", "accepted" if p.accepted else "refused")
            p.close()
        except ConnectionError:
            s.saw(f"its socket from {label}", "refused")


def scenario_the_desktop_link(s):
    """/api/desktop: refused from a page (an Origin said); taken, then its first message the home's token -- another
    token closes it (1008), the home's keeps it open."""
    from wsproto import ConnectionType, WSConnection
    from wsproto.events import AcceptConnection, CloseConnection, RejectConnection, Request, TextMessage
    token = s.d.desktop_token()
    for origin, given, label in (("http://127.0.0.1:1", token, "from a page"), (None, "nope", "another token"),
                                 (None, token, "the home's token")):
        sock = socket.create_connection(("127.0.0.1", s.d.port), timeout=3)
        ws = WSConnection(ConnectionType.CLIENT)
        extra = [(b"origin", origin.encode())] if origin else []
        sock.sendall(ws.send(Request(host=f"127.0.0.1:{s.d.port}", target="/api/desktop", extra_headers=extra)))
        got = None
        try:
            while got in (None, "accepted"):
                try:
                    data = sock.recv(65536)
                except socket.timeout:
                    break                                      # (kept open: nothing more said)
                if not data:
                    got = got or "closed"
                    break
                ws.receive_data(data)
                for ev in ws.events():
                    if isinstance(ev, AcceptConnection):
                        got = "accepted"
                        sock.sendall(ws.send(TextMessage(data=given)))
                    elif isinstance(ev, RejectConnection):
                        got = f"refused {ev.status_code}"
                    elif isinstance(ev, CloseConnection):
                        got = f"closed {ev.code}"
        finally:
            sock.close()
        s.saw(f"the desktop link, {label}", got)
