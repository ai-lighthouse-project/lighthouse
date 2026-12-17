"""The stub's stand-in for a harness (stub/__init__.py): what runs where LIGHTHOUSE_STUB_HARNESS=1, given

    stand_in.py --group <group> [--channel <channel>] <harness> <its arguments>

It starts nothing: it says what it was given -- a JSON line {argv, cwd, harness, at} on
$LIGHTHOUSE_STUB_LOG, if set, then each message or what is typed -- and behaves as its harness enough for the platform:

    in a terminal   it says it stands in, then draws its harness's message box, empty, the cursor in it (Claude Code's
                    rules above and below, codex's and agy's prompt), so a message is typed into it as into the
                    harness's; what is typed is echoed under it ("[got ...]"), the box drawn again; resized, it clears
                    its screen and says its size. Ctrl-D, or its terminal closed, ends it. As it starts it asks the
                    MCP servers it was given for their tools (`list_tools`: the one thing it reaches, and only what
                    its arguments name), as its harness does
    headless        Claude Code's stream-json control protocol, as its driver speaks it (`claude_driven`); codex's app
                    server's JSON-RPC (`codex_app_server`); codex exec's text, a turn: its thread.started, its answer,
                    turn.completed. A message is answered after $LIGHTHOUSE_STUB_DELAY seconds (none by default). It ends
                    with its input

Standard library only, on any Python: it is run as a script."""

import json
import os
import queue
import sys
import threading
import time
import uuid


def main(argv):
    args, group, channel = list(argv), None, None
    while args and args[0] in ("--group", "--channel", "--quiet"):
        flag = args.pop(0)
        if flag == "--quiet":
            continue
        value = args.pop(0) if args else None
        group, channel = (value, channel) if flag == "--group" else (group, value)
    harness = args.pop(0) if args else "claude"
    log_path = os.environ.get("LIGHTHOUSE_STUB_LOG")
    log = open(log_path, "a", encoding="utf-8") if log_path else None

    def say(**what):
        if log is not None:
            log.write(json.dumps(what) + "\n")
            log.flush()

    say(argv=list(argv), harness=harness, group=group, channel=channel, cwd=os.getcwd(), at=time.time())
    delay = float(os.environ.get("LIGHTHOUSE_STUB_DELAY") or 0)
    headless = "-p" in args or (harness == "codex" and ("exec" in args or "app-server" in args))
    if not headless and os.isatty(0):
        threading.Thread(target=list_tools, args=(args, say), daemon=True).start()
        return terminal(harness, say)
    if harness == "codex" and "app-server" in args:
        codex_app_server(sys.stdin, sys.stdout, say, delay)
        return 0
    if harness == "codex":
        thread = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "resume"), None) or str(uuid.uuid4())
        text = sys.stdin.read()
        say(message=text)
        time.sleep(delay)
        for event in ({"type": "thread.started", "thread_id": thread},
                      {"type": "item.completed", "item": {"type": "agent_message", "text": "ok"}},
                      {"type": "turn.completed", "usage": {}}):
            print(json.dumps(event), flush=True)
        return 0
    claude_driven(sys.stdin, sys.stdout, say, delay, "--replay-user-messages" in args)
    return 0


def claude_driven(stdin, stdout, say, delay=0.0, replay=True):
    """Claude Code's stream-json control protocol, as its headless runs speak it driven (harnesses/claude/driver.py),
    enough for the platform: `initialize` answered; each `user` line a message -- said (`say(message=...)`), echoed
    (`replay`: --replay-user-messages), and run as a turn of its own in the order given: `system` `init`, then `delay`
    seconds later its answer (`assistant`) and its `result`. An `interrupt` ends the turn under way at once (its
    `result` an error_during_execution) -- one given before its turn began, too. A message with "[ask]" in it asks first, as its terminal would, to run a
    command (`can_use_tool`, Bash), and goes on once answered. Its input closed, the turns given finish, then it ends."""
    lock = threading.Lock()
    work = queue.Queue()
    stop = threading.Event()
    pending = [0]                          # the messages given whose turns have not ended
    answered = {}                          # its can_use_tool requests' ids -> an Event set once answered

    def out(obj):
        with lock:
            stdout.write(json.dumps(obj) + "\n")
            stdout.flush()

    def turns():
        while True:
            message = work.get()
            if message is None:
                return
            out({"type": "system", "subtype": "init", "session_id": "stub"})
            if "[ask]" in message:
                rid = str(uuid.uuid4())
                answered[rid] = threading.Event()
                out({"type": "control_request", "request_id": rid, "request": {
                    "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "echo asked"},
                    "tool_use_id": "toolu_" + rid[:8], "description": "Run echo asked"}})
                while not (answered[rid].wait(0.05) or stop.is_set()):
                    pass
            if stop.wait(delay):
                out({"type": "result", "subtype": "error_during_execution", "is_error": True})
            else:
                out({"type": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}})
                out({"type": "result", "subtype": "success", "is_error": False, "result": "ok"})
            with lock:                     # an interrupt stops one turn: the one under way, or the next to begin
                pending[0] -= 1
                stop.clear()

    worker = threading.Thread(target=turns, daemon=True)
    worker.start()
    for line in stdin:
        try:
            got = json.loads(line)
        except ValueError:
            got = {"type": "user", "message": {"content": line.rstrip("\n")}}
        kind = got.get("type") if isinstance(got, dict) else None
        if kind == "control_request":
            r = got.get("request") or {}
            response = {"still_queued": []} if r.get("subtype") == "interrupt" else {}
            with lock:
                if r.get("subtype") == "interrupt" and pending[0]:
                    stop.set()
            out({"type": "control_response", "response": {"subtype": "success", "request_id": got.get("request_id"),
                                                          "response": response}})
        elif kind == "control_response":
            rid = (got.get("response") or {}).get("request_id")
            if rid in answered:
                answered[rid].set()
        elif kind == "user":
            content = (got.get("message") or {}).get("content")
            message = content if isinstance(content, str) else "".join(
                b.get("text") or "" for b in content or [] if isinstance(b, dict))
            say(message=message)
            with lock:
                pending[0] += 1
            if replay:
                out({**got, "isReplay": True})
            work.put(message)
    work.put(None)
    worker.join()


def codex_app_server(stdin, stdout, say, delay=0.0, thread=None, fail=None):
    """codex's app server, as its driver drives it (harnesses/codex/driver.py), enough for the platform: JSON-RPC a line.
    `initialize` answered; `thread/start` a thread (`thread`, else a new id), `thread/resume` the one named -- each said
    (`say(thread=..., params=...)`); `turn/start` a message (said) as a turn: its answer `delay` seconds later and
    `turn/completed` (failed, `fail` its error, where given); `turn/steer` a message taken into the turn under way;
    `turn/interrupt` the turn ended at once (interrupted). A message with "[ask]" in it asks first to run a command
    (item/commandExecution/requestApproval), and goes on once answered. Its input closed, the turns given finish."""
    lock = threading.Lock()
    work = queue.Queue()
    stop = threading.Event()
    answered = {}                          # its requests' ids -> an Event set once answered
    state = {"thread": None, "turn": None, "turns": 0, "asks": 0}

    def out(obj):
        with lock:
            stdout.write(json.dumps(obj) + "\n")
            stdout.flush()

    def turns():
        while True:
            got = work.get()
            if got is None:
                return
            turn, message = got
            out({"method": "turn/started", "params": {"threadId": state["thread"], "turn": {"id": turn}}})
            if "[ask]" in message:
                with lock:
                    state["asks"] += 1
                    rid = 1000 + state["asks"]
                answered[rid] = threading.Event()
                out({"id": rid, "method": "item/commandExecution/requestApproval", "params": {
                    "threadId": state["thread"], "turnId": turn, "itemId": "call_%d" % rid, "command": "echo asked"}})
                while not (answered[rid].wait(0.05) or stop.is_set()):
                    pass
            if stop.wait(delay):
                done = {"id": turn, "status": "interrupted"}
            elif fail:
                done = {"id": turn, "status": "failed", "error": {"message": fail}}
            else:
                out({"method": "item/completed", "params": {"threadId": state["thread"], "turnId": turn,
                                                            "item": {"type": "agentMessage", "text": "pong"}}})
                done = {"id": turn, "status": "completed"}
            with lock:
                state["turn"] = None
                stop.clear()
            out({"method": "turn/completed", "params": {"threadId": state["thread"], "turn": done}})

    worker = threading.Thread(target=turns, daemon=True)
    worker.start()

    def text_of(params):
        return "".join(i.get("text") or "" for i in params.get("input") or [] if isinstance(i, dict))

    for line in stdin:
        try:
            got = json.loads(line)
        except ValueError:
            continue
        if not isinstance(got, dict):
            continue
        method, rid, params = got.get("method"), got.get("id"), got.get("params") or {}
        if method is None:                  # its client's answer to a request of its own
            if rid in answered:
                answered[rid].set()
            continue
        if rid is None:                     # a notification (`initialized`)
            continue
        if method == "initialize":
            out({"id": rid, "result": {"userAgent": "stub"}})
        elif method in ("thread/start", "thread/resume"):
            state["thread"] = params.get("threadId") if method == "thread/resume" else thread or str(uuid.uuid4())
            say(thread=method, params=params)
            out({"id": rid, "result": {"thread": {"id": state["thread"]}}})
        elif method == "turn/start":
            say(message=text_of(params))
            with lock:
                state["turns"] += 1
                state["turn"] = turn = "turn-%d" % state["turns"]
            out({"id": rid, "result": {"turn": {"id": turn}}})
            work.put((turn, text_of(params)))
        elif method == "turn/steer":
            say(message=text_of(params))
            if state["turn"] is None:
                out({"id": rid, "error": {"code": -32600, "message": "no active turn"}})
            else:
                out({"id": rid, "result": {"turnId": state["turn"]}})
        elif method == "turn/interrupt":
            with lock:
                if state["turn"] is not None:
                    stop.set()
            out({"id": rid, "result": {}})
        else:
            out({"id": rid, "error": {"code": -32601, "message": "%s is not answered here" % method}})
    work.put(None)
    worker.join()


def tool_servers(args):
    """The MCP servers its arguments give it, as its harness is given them: Claude Code's `--mcp-config` (a JSON of
    `mcpServers`, a header's `${VAR}` read from its environment, as Claude Code reads it) and codex's
    `-c mcp_servers.<name>.url="..."` (its token's variable in `bearer_token_env_var`) -> {name: (url, headers)}."""
    import re
    found = {}
    for i, a in enumerate(args):
        if a == "--mcp-config" and i + 1 < len(args):
            try:
                servers = json.loads(args[i + 1]).get("mcpServers") or {}
            except ValueError:
                continue
            for name, server in servers.items():
                headers = {k: re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), str(v))
                           for k, v in (server.get("headers") or {}).items()}
                if server.get("url"):
                    found[name] = (server["url"], headers)
        m = re.match(r'mcp_servers\.([^.=]+)\.(url|bearer_token_env_var)="?(.*?)"?$', a)
        if m:
            url, headers = found.get(m.group(1), ("", {}))
            if m.group(2) == "url":
                url = m.group(3)
            else:
                headers = dict(headers, Authorization="Bearer " + os.environ.get(m.group(3), ""))
            found[m.group(1)] = (url, headers)
    return {name: got for name, got in found.items() if got[0]}


def list_tools(args, say):
    """Its tool servers asked for their tools (MCP's `tools/list`), as a harness asks once it starts -- so the
    platform knows this run has them, and types its first message. $LIGHTHOUSE_STUB_TOOLS, for a test of a run whose
    tools are late or missing: "none" (asks none), "delay:<seconds>" (asks after that long), "only:<name>,..."
    (asks those alone). What it asked, and what came of it, said on its log."""
    import urllib.request
    how = os.environ.get("LIGHTHOUSE_STUB_TOOLS") or ""
    if how == "none":
        return
    if how.startswith("delay:"):
        time.sleep(float(how[6:] or 0))
    only = set(how[5:].split(",")) if how.startswith("only:") else None
    for name, (url, headers) in sorted(tool_servers(args).items()):
        if only is not None and name not in only:
            continue
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
        request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                                 "Accept": "application/json, text/event-stream",
                                                                 **headers})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                say(tools_listed=name, status=answer.status)
        except Exception as exc:  # noqa: BLE001 - said, never raised: it stands in for a harness
            say(tools_listed=name, error=str(exc)[:200])


def terminal(harness, say):
    import signal
    import termios
    import tty
    tty.setraw(0, termios.TCSANOW)           # what was typed before it ran kept, not flushed
    if harness == "claude":
        box = ("\x1b[2K" + "─" * 30 + "\r\n\x1b[2K❯ \r\n\x1b[2K" + "─" * 30 + "\x1b[1A\x1b[3G").encode()
    else:
        box = "\x1b[2K› \r\n\x1b[2K\r\n\x1b[2K  status\x1b[2A\x1b[3G".encode()

    def size():
        return "%dx%d" % tuple(os.get_terminal_size(0))

    signal.signal(signal.SIGWINCH, lambda *_: os.write(1, ("\x1b[2J[resized %s]\r\n" % size()).encode() + box))
    os.write(1, ("the stub, standing in for %s (%s)\r\n" % (harness, size())).encode() + box)
    while True:
        try:
            got = os.read(0, 1024)
        except InterruptedError:
            continue
        if not got or got == b"\x04":
            return 0
        say(typed=got.decode("utf-8", "replace"))
        os.write(1, b"[got " + got.replace(b"\x1b", b"ESC") + b"]\r\n" + box)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
