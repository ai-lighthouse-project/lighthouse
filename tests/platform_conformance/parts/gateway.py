"""gateway/: agents' way to the apps' tools -- /mcp/<actor> (the apps' tools and the platform's own, their
instructions, each call to the instance it may use), `lighthouse apps` and `lighthouse tasks` for an agent (/api/apps/agent,
/agent/call), agapps from its Python, what an agent is given at launch, and when its MCP server listed its tools
(application_layer/server/tool_gateway.py, mcp.py, api/apps.py's apps_mcp, apps_agent and apps_agent_call).

Rules held: MCP as real harnesses ask it -- Claude Code's and codex's requests as each sent them (mcp_requests.json,
captured by capture_mcp.py): a method no one answers (Claude Code's server/discover probe) -32601; initialize answered
with the protocol version asked, its server's name and instructions; a notification answered nothing (202); GET
refused (404); tools/list the actor's group's apps' tools and the platform's five; tools/call, its `_meta` let be. An
actor the platform does not run refused (-32001, 404); a tool of an instance the actor may not use refused as a
result, not a protocol error; a body not JSON, params not an object, a message not JSON-RPC 2.0, a batch. The tools for
the apps themselves -- apps_list, apps_help, apps_mine, apps_call, platform_ls -- and a group's app opened for the
agent's folder on first use, a task's app refused with where one is, several to choose from. `lighthouse apps`'s routes
and their refusals; the `galaxia` command and agapps run as an agent runs them. What each harness's agent is given at
launch (codex, Claude Code, Antigravity -- the stub's arguments): the apps' server, or how to reach the apps without
one; an app's own agent its app's instructions and the edit guard. The first message typed once its tools are listed
(the agent layer told each listing). A group's app with any number of instances (Shelf) is opened once for an agent's
folder, then that one used -- by it and by another agent there -- not opened anew at each call (a bug fixed in both
servers in step 15: `resolve` reused one only through a task)."""

import json
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..session import listed

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: What Claude Code and codex sent an actor's apps' server, each request as it came (capture_mcp.py).
with open(os.path.join(HERE, "mcp_requests.json"), encoding="utf-8") as _fh:
    REQUESTS = json.load(_fh)
PING = {"jsonrpc": "2.0", "id": 0, "method": "ping"}
KEEP = ("cache-control",)


def _actor(s, harness: str = "codex", **opts) -> str:
    """An actor the platform runs (MCP serves those alone): one made now, as an actor's `galaxia actors new` makes
    one."""
    return s.actor_new("hello", harness=harness, cwd=s.work, **opts)["actor"]["id"]


def _tools(got) -> list:
    return sorted(t.get("name") for t in (((got or {}).get("result") or {}).get("tools") or []))


def _text(got) -> str:
    """A tool's result's text, as the agent reads it (or the protocol's error)."""
    if isinstance(got, dict) and "error" in got:
        return f"error: {got['error']}"
    result = (got or {}).get("result", got) or {}
    said = "\n".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
    return ("(an error) " if result.get("isError") else "") + said


#: The query a run launched now gives its MCP server (the agent layer's launch.py NAMES_QUERY): its tools' names now;
#: and the one a run launched between "Agent, not actor" and the rename to Lighthouse gave it.
NOW = "?tool_names=lighthouse"
BEFORE_LIGHTHOUSE = "?tool_names=agents"

def _replay(s, actor: str, harness: str) -> None:
    """Each request `harness` sent an actor's server, sent again as it came, to `actor`'s: what each was answered."""
    for r in REQUESTS[harness]["requests"]:
        body = json.loads(r["body"]) if r["body"] else None
        what = body.get("method") if isinstance(body, dict) else r["method"]
        s.http(r["method"], f"/mcp/{actor}{NOW}", r["body"].encode("utf-8") if r["method"] != "GET" else None,
               r["headers"], label=f"{harness}: {what}", keep=KEEP)


def _call(s, actor: str, name: str, args: dict) -> str:
    """A tool called through the actor's MCP server: what it said, error or not (platform_ls's actors' statuses made
    one placeholder: session.py's `listed`)."""
    message = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": args}}
    if name == "platform_ls":
        status, got = _quietly(s, "POST", f"/mcp/{actor}{NOW}", json.dumps(message).encode())
        return listed(f"{status} " + _text(got))
    got = s.http("POST", f"/mcp/{actor}{NOW}", message, {"Accept": "application/json, text/event-stream"},
                 label=f"tools/call {name}")[1]
    return _text(got)


def _task_of(s, actor: str) -> int:
    """The id of the task `actor` is in (GET /api/apps's tasks). (platform_ls is asked of a task, not a folder: a
    folder lists its actors latest first, by when each last did something -- the stubs' timing, not the platform's.)"""
    return s.d.get("/api/apps?gatherer=g")["tasks"]["tasked"][actor]


def _made(path: str) -> str:
    os.makedirs(path, exist_ok=True)
    return path


def scenario_as_claude_code_asks_it(s):
    """Claude Code's requests, as it sent them (its server/discover probe, initialize, initialized, the GET of a
    stream, tools/list, tools/call)."""
    _replay(s, _actor(s, "claude"), "claude")


def scenario_as_codex_asks_it(s):
    """codex's requests, as it sent them (initialize, initialized, tools/list and tools/call with their `_meta`)."""
    _replay(s, _actor(s, "codex"), "codex")


def scenario_initialize_as_each_harness_asks(s):
    """An actor not run here; initialize with no version asked, and with one; ping."""
    c1 = _actor(s)
    s.mcp("c1", PING, label="an actor not run here")
    s.mcp("nobody", PING, label="no actor at all")
    s.mcp(c1, {"jsonrpc": "2.0", "id": "a", "method": "initialize", "params": {}}, label="initialize, no version")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
          label="initialize, an older version")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 1, "method": "ping"})


def scenario_tools_listed_and_called(s):
    """tools/list for an actor (before and after Notepad is in its task); tools/call of Notepad's `add` -- by it, by
    another -- and platform_ls."""
    c1, c2 = _actor(s), _actor(s)
    got = s.mcp(c1, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, label="tools/list, nothing open")
    s.saw("their names", _tools(got))
    inst = s.d.open("notepad", "g", s.work)
    s.d.in_task(inst, c1)
    got = s.mcp(c1, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, label="tools/list, Notepad in its task")
    names = _tools(got)
    s.saw("their names, now", names)
    add = next((n for n in names if n.endswith("add")), "notepad_add")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": add, "arguments": {"text": "x"}}},
          label="tools/call add")
    s.mcp(c2, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": add, "arguments": {"text": "x"}}},
          label="tools/call add, not its")
    # (S2 of step 35: "g" is the folder group g's box became; its actors listed the latest first, two started at once
    # in either order -- sorted here)
    import re
    listing = [re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "<an actor>", line)
               for line in _call(s, c1, "platform_ls", {"path": "g"}).split("\n")]
    s.saw("platform_ls g", listing[:1] + sorted(listing[1:]))


def scenario_what_it_refuses(s):
    """A method no one answers; a tool not there; a body not JSON; GET; a batch; params not an object; arguments not
    an object; a message not JSON-RPC 2.0; an empty body; notifications alone."""
    c1 = _actor(s)
    s.mcp(c1, {"jsonrpc": "2.0", "id": 1, "method": "resources/list"}, label="a method no one answers")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
          label="a tool not there")
    s.http("POST", f"/mcp/{c1}", b"{nope", label="not JSON")
    s.http("POST", f"/mcp/{c1}", [{"jsonrpc": "2.0", "id": 9, "method": "ping"}], label="a batch")
    s.http("GET", f"/mcp/{c1}", label="GET")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": [1]}, label="params a list")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 4, "method": "ping", "params": [1]}, label="params a list, a ping")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "apps_list", "arguments": [1]}},
          label="arguments a list")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "apps_list", "arguments": 0}},
          label="arguments none")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": 5}}, label="a name not a string")
    s.mcp(c1, {"jsonrpc": "1.0", "id": 7, "method": "ping"}, label="not JSON-RPC 2.0")
    s.mcp(c1, {"jsonrpc": "2.0", "id": None, "method": "ping"}, label="its id null")
    s.mcp(c1, {"jsonrpc": "2.0", "id": 8}, label="no method")
    s.http("POST", f"/mcp/{c1}", b"", {"Accept": "application/json"}, label="an empty body")
    s.http("POST", f"/mcp/{c1}", [{"jsonrpc": "2.0", "method": "notifications/initialized"},
                                  {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {}}],
           label="a batch of notifications")
    s.http("POST", f"/mcp/{c1}", [], label="an empty batch")
    s.http("POST", f"/mcp/{c1}", [1, {"jsonrpc": "2.0", "id": 9, "method": "ping"}], label="a batch, one not a message")


def scenario_the_tools_for_the_apps_themselves(s):
    """apps_list, apps_help (by name, by label, none such), apps_mine (nothing open; Notepad in its task with another
    actor), apps_call (its arguments, beside them, an instance not there), platform_ls (its app, task:<n>, none such); a
    group's app opened for its folder on first use; a task's app with none of its; two in its task."""
    c1, c2 = _actor(s), _actor(s)
    here = _made(os.path.join(s.work, "tools"))
    s.saw("apps_list", _call(s, c1, "apps_list", {}))
    s.saw("apps_help notepad", _call(s, c1, "apps_help", {"app": "notepad"}))
    s.saw("apps_help Shelf", _call(s, c1, "apps_help", {"app": "SHELF"}))
    s.saw("apps_help nope", _call(s, c1, "apps_help", {"app": "nope"}))
    s.saw("apps_help none", _call(s, c1, "apps_help", {}))
    s.saw("apps_mine, nothing open", _call(s, c1, "apps_mine", {}))
    s.saw("scribe, none of its", _call(s, c1, "apps_call", {"app": "scribe", "tool": "write", "text": "x"}))
    note = s.d.open("notepad", "g", here)
    s.saw("notepad, none of its", _call(s, c1, "apps_call", {"app": "notepad", "tool": "add",
                                                               "arguments": {"text": "x"}}))
    s.d.in_task(note, c1)
    s.d.in_task(note, c2)
    s.saw("apps_mine, Notepad in its task", _call(s, c1, "apps_mine", {}))
    s.saw("apps_call, its arguments", _call(s, c1, "apps_call", {"app": "notepad", "tool": "add",
                                                                   "arguments": {"text": "a"}}))
    s.saw("apps_call, beside them", _call(s, c1, "apps_call", {"app": "notepad", "tool": "notepad_add", "text": "b"}))
    s.saw("apps_call, an instance not there", _call(s, c1, "apps_call", {"app": "notepad", "tool": "add",
                                                                           "arguments": {"text": "c"},
                                                                           "instance": "0123456789abcdef"}))
    s.saw("apps_call, no tool", _call(s, c1, "apps_call", {"app": "notepad"}))
    s.saw("apps_call, a tool not there", _call(s, c1, "apps_call", {"app": "notepad", "tool": "nope"}))
    s.saw("shelf, opened on first use", _call(s, c1, "shelf_show", {"path": os.path.join(s.work, "a.txt")}))
    s.saw("shelf, the same one", _call(s, c2, "apps_call", {"app": "shelf", "tool": "show",
                                                             "arguments": {"path": "b.txt"}}))
    s.saw("shelf, again", _call(s, c1, "shelf_show", {"path": "c.txt"}))
    s.saw("shelf instances", [i.folder for i in s.d.instances("g", "shelf")])
    other = s.d.open("notepad", "g", _made(os.path.join(here, "sub")))
    s.d.in_task(other, c1)
    s.saw("notepad, two of its", _call(s, c1, "notepad_add", {"text": "d"}))
    s.saw("notepad, the one named", _call(s, c1, "notepad_add", {"text": "e", "instance": other.id}))
    s.saw("notepad, one not its", _call(s, c2, "notepad_add", {"text": "f", "instance": other.id}))
    s.saw("platform_ls its app", _call(s, c1, "platform_ls", {"path": f"app:{other.id}"}))
    s.saw("platform_ls task:<n>, the older way", _call(s, c1, "platform_ls", {"path": f"task:{_task_of(s, c1)}"}))
    s.saw("platform_ls none such", _call(s, c1, "platform_ls", {"path": "nope/deeper"}))


def scenario_an_agent_opens_an_app_instance(s):
    """An agent opens a fresh instance of an app that supports many, uses it by ID, and gets its pane link."""
    actor = _actor(s)
    before = {i.id for i in s.d.instances("g", "scribe")}
    first = json.loads(_call(s, actor, "apps_open", {"app": "scribe"}))
    second = json.loads(_call(s, actor, "apps_open", {"app": "scribe"}))
    assert first["id"] != second["id"]
    assert {i.id for i in s.d.instances("g", "scribe")} - before == {first["id"], second["id"]}
    assert second["link"] == f"ag://scribe?instance={second['id']}"
    said = _call(s, actor, "scribe_write", {"instance": second["id"], "text": "the second instance"})
    assert not said.startswith("(an error)"), said
    for instance in (first["id"], second["id"]):
        s.d.post("/api/apps/close", {"gatherer": "g", "instance": instance})

    before = {i.id for i in s.d.instances("g", "notepad")}
    first = json.loads(_call(s, actor, "apps_open", {"app": "notepad"}))
    second = json.loads(_call(s, actor, "apps_open", {"app": "notepad"}))
    assert first == second
    if first["id"] not in before:
        s.d.post("/api/apps/close", {"gatherer": "g", "instance": first["id"]})
    assert _call(s, actor, "apps_open", {"app": "settings"}).startswith("(an error)")


def scenario_galaxia_apps_for_an_agent(s):
    """/api/apps/agent (`lighthouse apps` of an actor), /api/apps/agent/call (a tool), their refusals;
    /api/apps/requests."""
    c1 = _actor(s)
    inst = s.d.open("notepad", "g", _made(os.path.join(s.work, "routes")))
    s.d.in_task(inst, c1)
    s.http("POST", "/api/apps/agent", {"actor": c1})
    s.http("POST", "/api/apps/agent/call", {"actor": c1, "tool": "notepad_add", "args": {"text": "y"}})
    s.http("POST", "/api/apps/agent/call", {"actor": c1, "tool": "apps_mine", "args": [1]}, label="args a list")
    s.http("POST", "/api/apps/agent/call", {"actor": c1, "tool": "nope"}, label="a tool not there")
    s.http("POST", "/api/apps/agent/call", {"actor": "nobody", "tool": "apps_list"}, label="call, no such actor")
    s.http("POST", "/api/apps/agent/call", {"actor": c1}, label="call, no tool")
    s.http("POST", "/api/apps/agent", {"actor": "nobody"}, label="no such actor")
    s.http("POST", "/api/apps/agent", {"actor": ""}, label="no actor")
    s.http("POST", "/api/apps/agent", {}, label="nothing")
    s.http("POST", "/api/apps/agent", b"[1]", label="not an object")
    status, said = _quietly(s, "POST", "/api/apps/agent", b"{nope")
    s.saw("not JSON", {"status": status, "error": bool(said.get("error"))})   # (its words the JSON reader's own)
    s.http("GET", "/api/apps/requests")
    s.http("GET", "/api/apps/requests/nope", label="no such request")


def _quietly(s, method: str, path: str, body: bytes):
    """A request whose answer is not said as it is: (its status, its JSON)."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", s.d.port, timeout=60)
    conn.request(method, path, body, {"Host": f"127.0.0.1:{s.d.port}", "Content-Type": "application/json",
                                      **s.carried(path, None)})
    r = conn.getresponse()
    data = r.read()
    conn.close()
    try:
        return r.status, json.loads(data or b"{}")
    except ValueError:
        return r.status, {}


def scenario_the_galaxia_command_and_agapps(s):
    """`lighthouse apps list|help|mine|call` and `lighthouse ls` (`lighthouse tasks`, its older name) in an actor's shell;
    agapps from its Python."""
    c1 = _actor(s)
    inst = s.d.open("notepad", "g", _made(os.path.join(s.work, "shell")))
    s.d.in_task(inst, c1)
    s.shell(["apps", "list"], c1, "lighthouse apps list")
    s.shell(["apps", "--json", "list"], c1, "lighthouse apps --json list")
    s.shell(["apps", "help", "notepad"], c1, "lighthouse apps help notepad")
    s.shell(["apps", "mine"], c1, "lighthouse apps mine")
    s.shell(["apps", "call", "notepad_add", '{"text": "from the shell"}'], c1, "lighthouse apps call")
    s.shell(["apps", "call", "notepad_add", '{"text": "x"}', "--instance", "0123456789abcdef"], c1,
            "lighthouse apps call --instance, not its")
    s.shell(["apps", "call", "scribe_write", "{}"], c1, "lighthouse apps call, none of its")
    s.shell(["apps", "mine"], "nobody", "lighthouse apps mine, no such actor")
    task = f"app:{inst.id}"
    s.shell(["ls", task], c1, "lighthouse ls <its app>")
    s.shell(["ls", "nope"], c1, "lighthouse ls nope")
    s.shell(["tasks", f"task:{_task_of(s, c1)}"], c1, "lighthouse tasks task:<n>, the older names")
    s.shell("import agapps, sys\n"
            "print(agapps.app('notepad').add(text='from python'))\n"
            "print(agapps.call('notepad_add', {'text': 'raw'}, raw=True))\n"
            "print(agapps.mine())\nprint(agapps.installed())\nprint(agapps.about('notepad'))\n"
            "print(agapps.ls(sys.argv[1]))\n"
            "for f in (lambda: agapps.app('scribe').write(text='x'), lambda: agapps.app('notepad').nope()):\n"
            "    try:\n        f()\n    except agapps.AppError as e:\n        print('refused:', e)\n",
            c1, "agapps", script=True, args=[task])


_GUARD = re.compile(r"\S+ \S*/edit_guard\.py")


def _given(launch) -> list:
    """The harness arguments, with only machine-specific paths made into placeholders."""
    if launch is None:
        return ["not launched"]
    argv = launch["argv"]
    at = next((i for i, a in enumerate(argv) if a == launch.get("harness")), -1)
    args = [_GUARD.sub("<python> <edit_guard.py>", a) for a in argv[at + 1:]]
    if launch.get("harness") == "claude" and "--plugin-dir" in args:
        root_at = args.index("--plugin-dir") + 1
        root = Path(args[root_at])
        cache = root.parent.parent
        assert cache.name == "app-skills" and re.fullmatch(r"[0-9a-f]{64}", root.parent.name), root
        assert root.name == "claude", root
        args[root_at] = str(cache / "<skill digest>" / root.name)
    return args


def _claude_launch(s, launch) -> list:
    """Check the actual prompt, declared skill files, and tool list for the mode this launch uses."""
    args = _given(launch)
    config = json.loads(args[args.index("--mcp-config") + 1])
    url = urlsplit(config["mcpServers"]["ag-apps"]["url"])
    path = url.path + ("?" + url.query if url.query else "")
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    status, listing = _quietly(s, "POST", path, json.dumps(request).encode())
    assert status == 200, listing
    tools = _tools(listing)
    with s._page() as page:
        installed = page.value("apps.list", {})["apps"]
    has_chat = any(app["name"] == "chat" for app in installed)
    prompt = args[args.index("--append-system-prompt") + 1]
    assert "--add-dir" not in args, args
    if "--plugin-dir" not in args:
        assert "app_skills" not in parse_qs(url.query) and "lighthouse.say(text, type)" not in prompt
        assert {"notepad_add", "agents_send", "lighthouse_exec"} <= set(tools), tools
        assert ("chat_say" in tools) == has_chat, tools
        return args

    raw = launch["argv"]
    plugin = Path(raw[raw.index("--plugin-dir") + 1])
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest == {"name": "lighthouse"}, manifest
    directory = plugin / "skills"
    names = parse_qs(url.query)["app_skills"][0].split(",")
    expected = {"cli", "coordination", "app-galaxia", "app-notepad", "app-scribe", "app-shelf"}
    if has_chat:
        expected.add("app-chat")
    assert set(names) == expected, names
    assert sorted(item.name for item in directory.iterdir()) == sorted(f"lighthouse-{key}" for key in names)
    for key in names:
        body = (directory / f"lighthouse-{key}" / "SKILL.md").read_text(encoding="utf-8")
        assert body.startswith(f"---\nname: lighthouse-{key}\ndescription: ")
        if key.startswith("app-"):
            assert 'lighthouse.call("apps_help"' in body
    assert "lighthouse.say(text, type)" in prompt and "chat_say" not in prompt, prompt
    assert tools == ["lighthouse_exec", "lighthouse_kill", "lighthouse_output", "lighthouse_running"], tools
    return args


def scenario_what_an_agent_is_given_at_launch(s):
    """The stub's arguments for a codex, a Claude Code and an Antigravity actor (no MCP server: how to reach the apps
    from its shell instead); Scribe's own agent (`galaxia actors new --scribe`: the agent service asks the platform
    back to start it, `application.start_app_agent`) on Claude Code and on codex: its app's instructions, the edit
    guard on its own edits; what `lighthouse apps` lists for it."""
    for harness in ("codex", "claude", "antigravity"):
        actor = _actor(s, harness)
        launch = s.launched(actor)
        s.saw(f"{harness}: given", _claude_launch(s, launch) if harness == "claude" else _given(launch))
    for harness in ("claude", "codex"):
        actor = s.actor_new("hello", harness=harness, cwd=_made(os.path.join(s.work, harness)),
                            app="scribe")["actor"]["id"]
        launch = s.launched(actor)
        if harness == "claude":
            # One recording, of the setup the suite runs on: the platform built with its shipped apps (Chat among
            # them), the agent on this machine, its app skills written under the home's run folder and given as a
            # session plugin. (Where a launch gets its apps' tools with no plugin -- direct tools, a remote machine,
            # skills that cannot be written -- is test_machine_translations' and test_contributions' to check.)
            given = _given(launch)
            assert "--plugin-dir" in given, f"Scribe's agent was launched with no app skills plugin: {given[:4]}"
            with s._page() as page:
                apps = [app["name"] for app in page.value("apps.list", {})["apps"]]
            assert "chat" in apps, f"the platform under test has no Chat app (not built?): {apps}"
        s.saw(f"Scribe's own agent, {harness}: given",
              _claude_launch(s, launch) if harness == "claude" else _given(launch))
        s.http("POST", "/api/apps/agent", {"actor": actor}, label=f"Scribe's own agent, {harness}: lighthouse apps")


def scenario_its_first_message_waits_for_its_tools(s):
    """A Claude Code actor's first message typed once its MCP server has listed its tools: the agent layer told of
    the listing (its `listed`), not waiting out its TOOLS_WAIT."""
    from galaxia.core import home as homes
    actor = _actor(s, "claude")
    s.saw("launched", s.launched(actor) is not None)
    listing = next(r for r in REQUESTS["claude"]["requests"] if '"tools/list"' in r["body"])
    s.http("POST", f"/mcp/{actor}{NOW}", listing["body"].encode("utf-8"), listing["headers"], label="tools/list")
    log = os.path.join(homes.agent_folder(s.home), homes.AGENT_LOGS, f"{actor}.log")
    end = time.time() + 30
    said = ""
    while time.time() < end and not said:
        try:
            with open(log, encoding="utf-8", errors="replace") as fh:
                said = next((line for line in fh if "its tools listed" in line or "its tools not listed" in line), "")
        except OSError:
            said = ""
        if not said:
            time.sleep(0.1)
    s.saw("its first message", "sent once its tools were listed" if "its tools listed" in said else
          "sent without them" if said else "not sent")


def scenario_a_group_s_app_with_any_number(s):
    """A group's app with any number of instances (Shelf), called by agents in no task with one: the one open at the
    agent's folder and in no task, else the group's one if exactly one is open, else one opened at its folder -- then
    that one, for it and another agent there (tool_gateway.py's `resolve`; access.py's `reusable`, the page's
    `reuse`)."""
    away = _made(os.path.join(s.work, "away"))
    c3, c4 = (s.actor_new("hello", harness="codex", cwd=away)["actor"]["id"] for _ in range(2))
    shelves = lambda: [i.folder for i in s.d.instances("g", "shelf")]  # noqa: E731
    s.saw("shelves open", shelves())
    s.saw("another folder, the group's one", _call(s, c3, "shelf_show", {"path": "a.txt"}))
    s.saw("shelves, still", shelves())
    s.d.open("shelf", "g", _made(os.path.join(s.work, "opened")))
    s.saw("two open, neither its folder's", _call(s, c3, "shelf_show", {"path": "b.txt"}))
    s.saw("shelves, one for its folder", shelves())
    s.saw("its folder's", _call(s, c3, "shelf_show", {"path": "c.txt"}))
    s.saw("another agent there", _call(s, c4, "apps_call", {"app": "shelf", "tool": "show",
                                                             "arguments": {"path": "d.txt"}}))
    s.saw("shelves, at the end", shelves())


def scenario_a_run_launched_before_the_rename(s):
    """(DESIGN.md, "Agent, not actor") A run launched before -- its server's URL with no `tool_names=agents` -- is
    listed the agents' tools by their names then, actors_*, as its harness was let call them unasked; one launched now,
    agents_*. Either name, from either, the same call made as the same actor: the same answer."""
    c1 = _actor(s)
    listing = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    s.saw("launched before: their names", _tools(s.mcp(c1, listing, label="tools/list, launched before", query="")))
    s.saw("launched now: their names", _tools(s.mcp(c1, listing, label="tools/list, launched now")))
    said = []
    for query in ("", NOW):
        for name in ("actors_show", "agents_show"):
            message = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": name, "arguments": {"ref": c1}}}
            said.append(json.dumps(_quietly(s, "POST", f"/mcp/{c1}{query}", json.dumps(message).encode())[1],
                                   sort_keys=True))
    s.saw("by either name, launched before or now: one answer", len(set(said)) == 1 and '"isError": false' in said[0])


def scenario_a_run_launched_before_lighthouse(s):
    """(RENAME.md, stage C1) A run launched before the rename to Lighthouse -- its server's URL with `tool_names=agents`
    -- is listed the program tools by their names then, galaxia_exec ..., and told `galaxia`; one launched now
    (`tool_names=lighthouse`), lighthouse_exec ..., told `lighthouse`. Either name, from either, the same call made as
    the same actor: the same answer."""
    c1 = _actor(s)
    listing = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    hello = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    before = s.mcp(c1, listing, label="tools/list, launched before Lighthouse", query=BEFORE_LIGHTHOUSE)
    now = s.mcp(c1, listing, label="tools/list, launched now")
    s.saw("launched before Lighthouse: the program tools' names",
          [n for n in _tools(before) if n.endswith(("_exec", "_running", "_kill", "_output"))])
    s.saw("launched now: the program tools' names",
          [n for n in _tools(now) if n.endswith(("_exec", "_running", "_kill", "_output"))])
    words = {}
    for label, query in (("before", BEFORE_LIGHTHOUSE), ("now", NOW)):
        said = json.dumps(s.mcp(c1, hello, label=f"initialize, launched {label}", query=query))
        words[label] = ("galaxia_exec" in said, "lighthouse_exec" in said)
    s.saw("told: (galaxia_exec, lighthouse_exec) named, before and now", words)
    said = []
    for query in (BEFORE_LIGHTHOUSE, NOW):
        for name in ("galaxia_running", "lighthouse_running"):
            message = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": {}}}
            said.append(json.dumps(_quietly(s, "POST", f"/mcp/{c1}{query}", json.dumps(message).encode())[1],
                                   sort_keys=True))
    s.saw("by either name, launched before or now: one answer", len(set(said)) == 1 and '"isError": false' in said[0])
