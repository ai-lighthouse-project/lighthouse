"""An app checked against the protocol, whatever it is written in: its command started as the platform starts it,
served by the fake platform (testing.py's FakePlatform: every call answered in memory, checked against its manifest),
and put through each part of the protocol:

    python -m lighthouse_app.conformance [--app FOLDER] [--timeout S] -- <the app's command...>

    hello       its first message a hello of the same major, naming the app and its library
    open        an instance opened by its `open` handler: an instance back
    tool        each tool of its manifest's its backend answers, called with arguments made from its schema: a result
                ({content, isError}) or a refusal, never a broken answer
    request     its panel's request (GET of its /api/ root): {status, headers, body (bytes)}, or a stream headed by them
    panels      a panel opened and closed, its settings changed (1.2's handlers): each answered -- or, an app written for
                an older minor, refused as not_found
    commands    (1.4) each of its manifest's [[commands]] run, as the user picks it where the manifest offers it (the
                palette, else its first menu, else its status item), given a target of that point's shape made up: an
                answer, or a refusal of a kind -- never not_found (no handler for it), never the connection gone
    stream      the protocol's echo, both ways, bytes included: each item back in order; then cancelled, and the
                connection still answering
    refusal     a tool it doesn't have, and a handler that doesn't exist: each refused with an error of a kind, the
                connection still answering
    close       its stdin closed: it exits, with status 0

`--app` is its folder (its app.toml says its name and what it may call; default: the current folder), where the command
runs. Each check prints "ok" or what failed; the exit status is 0 when every one passed. `check(command, folder)` does
the same for a test, returning [(name, passed, what was seen)]."""

import argparse
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from typing import Any, List, Optional, Sequence, Tuple

from lighthouse_interface.contributions import POINTS
from lighthouse_interface.errors import LighthouseError
from lighthouse_interface.manifest import ManifestError, load
from lighthouse_interface.protocol import Stream

from .testing import FakePlatform

Result = Tuple[str, bool, str]


def _value(schema: Any) -> Any:
    """A value of a JSON Schema's type, made up: what a tool is called with to see that it answers."""
    kind = schema.get("type") if isinstance(schema, dict) else None
    if isinstance(kind, list):
        kind = kind[0] if kind else None
    if isinstance(schema, dict) and schema.get("enum"):
        return schema["enum"][0]
    return {"string": "conformance", "integer": 1, "number": 1, "boolean": False, "array": [],
            "object": {}}.get(kind, "conformance")


def _arguments(schema: dict) -> dict:
    props = schema.get("properties") or {}
    return {k: _value(props.get(k) or {}) for k in schema.get("required") or []}


def _made_up(kind: str) -> Any:
    return {"string": "conformance", "integer": 1, "number": 1, "boolean": False, "array": [], "object": {}}[kind]


def _picked_on(manifest: Any, name: str) -> dict:
    """Where the user may pick command `name` (the palette, its first menu, its status item), and a target there."""
    c = manifest.command(name)
    menu = next((m for m in manifest.menus if m.command == name), None)
    item = next((x for x in manifest.status if x.command == name), None)
    point = "palette" if c.palette or (menu is None and item is None) else menu.on if menu else "status"
    target = {"point": point, **{k: _made_up(t) for k, t in POINTS[point].target.items()}}
    if point == "status":
        target["item"] = item.name
    return target


def check(command: Sequence[str], folder: Optional[str] = None, timeout: float = 20.0,
          env: Optional[dict] = None) -> List[Result]:
    """The checks (module doc), run against `command` started in `folder` -> each (name, passed, what was seen)."""
    folder = os.path.abspath(folder or os.getcwd())
    try:
        manifest = load(folder)
    except ManifestError:
        manifest = None
    name = manifest.name if manifest is not None else os.path.basename(folder)
    results: List[Result] = []

    def ok(what: str, passed: bool, said: str = "") -> bool:
        results.append((what, bool(passed), said))
        return bool(passed)

    data = tempfile.mkdtemp(prefix="lighthouse-conformance-")
    proc = subprocess.Popen(list(command), cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env={**(os.environ if env is None else env), "LIGHTHOUSE_APP": name})
    log: List[bytes] = []
    threading.Thread(target=lambda: log.extend(proc.stderr), daemon=True).start()
    dash = FakePlatform(name, manifest, data)
    try:
        box: dict = {}

        def connecting() -> None:
            try:
                box["conn"] = dash.connect(proc.stdout, proc.stdin)
            except BaseException as exc:  # noqa: BLE001 - said as the check's failure
                box["error"] = exc
        t = threading.Thread(target=connecting, daemon=True)
        t.start()
        t.join(timeout)
        if "conn" not in box:
            said = str(box.get("error") or f"no hello within {timeout:g} s")
            ok("hello", False, said + _tail(log))
            return results
        peer = dash.conn.peer
        if not ok("hello", isinstance(peer.get("app"), str) and isinstance(peer.get("library"), str),
                  f"protocol {peer.get('protocol')}, app {peer.get('app')!r}, library {peer.get('library')!r}"):
            return results

        try:
            inst = dash.open(folder=data, instance_id=secrets.token_hex(8))
            ok("open", inst.id is not None, f"title {inst.title!r}")
        except LighthouseError as exc:
            ok("open", False, f"{exc.kind}: {exc}")
            return results

        tools = [t for t in (manifest.tools if manifest else ()) if t.handled_by == "backend" and t.respond]   # (1.13)
        if not tools:
            ok("tool", True, "no tool its backend answers")
        for tool in tools:
            args = _arguments(tool.input_schema)
            try:
                got = dash.ask("tool", {"instance": inst.to_dict(), "tool": tool.name, "args": args,
                                        "caller": {"gatherer": inst.gatherer, "folder": data}}, timeout)
                ok(f"tool {tool.name}", isinstance(got, dict) and isinstance(got.get("content"), list)
                   and isinstance(got.get("isError"), bool), str(got)[:200])
            except LighthouseError as exc:
                ok(f"tool {tool.name}", exc.kind != "gone", f"refused, {exc.kind}: {exc}")

        try:
            got = dash.ask("request", {"instance": inst.to_dict(), "method": "GET", "path": "",
                                       "query": {"_here": "1"}, "body": b""}, timeout)
            if isinstance(got, Stream):
                head = got.get(timeout)
                got.close()
                ok("request", isinstance(head, dict) and isinstance(head.get("status"), int), f"a stream: {head}")
            else:
                ok("request", isinstance(got, dict) and isinstance(got.get("status"), int)
                   and isinstance(got.get("headers"), dict) and isinstance(got.get("body"), bytes),
                   f"status {got.get('status') if isinstance(got, dict) else got!r}")
        except LighthouseError as exc:
            ok("request", exc.kind != "gone", f"refused, {exc.kind}: {exc}")

        try:
            sent = [{"n": 1}, b"\x00\xff raw", {"x": [b"ab", "c"]}]
            echo = dash.conn.request("protocol.echo", {}, timeout)
            back = []
            for item in sent:
                echo.send(item)
                back.append(echo.get(timeout))
            echo.close()
            again = dash.ask("takes_over", {"instance": inst.to_dict()}, timeout)
            ok("stream", back == sent and isinstance(again, int), f"{len(back)} items back; then answered {again!r}")
        except LighthouseError as exc:
            ok("stream", False, f"{exc.kind}: {exc}")

        told = []                                       # 1.2's handlers: answered (an older app's, refused not_found)
        for handler, args in (("panel_opened", {"instance": inst.to_dict(), "panel": "conformance"}),
                              ("settings_changed", {"settings": dict(dash._settings_get(None, {}, None))}),
                              ("panel_closed", {"instance": inst.to_dict(), "panel": "conformance"})):
            try:
                dash.ask(handler, args, timeout)
                told.append(True)
            except LighthouseError as exc:
                told.append(exc.kind == "not_found")
        ok("panels", all(told), f"panel_opened, settings_changed, panel_closed answered: {told}")

        commands = list(manifest.commands if manifest else ())   # 1.4's: each answered, or refused by a kind
        if not commands:
            ok("commands", True, "no command")
        for c in commands:
            target = _picked_on(manifest, c.name)
            try:
                got = dash.ask("command", {"name": c.name, "target": target}, timeout)
                ok(f"command {c.name}", True, f"on {target['point']}: {str(got)[:120]}")
            except LighthouseError as exc:
                ok(f"command {c.name}", exc.kind not in ("gone", "timeout", "not_found"),
                   f"on {target['point']}: refused, {exc.kind}: {exc}")

        refused = []
        for handler, args in (("tool", {"instance": inst.to_dict(), "tool": "no_such_tool_" + secrets.token_hex(3),
                                        "args": {}, "caller": {}}),
                              ("no_such_handler", {})):
            try:
                got = dash.ask(handler, args, timeout)
                refused.append(isinstance(got, dict) and got.get("isError") is True)
            except LighthouseError as exc:
                refused.append(exc.kind not in ("gone", "timeout"))
        try:
            dash.ask("guard", {"instance": inst.to_dict(), "path": "/", "caller": {}}, timeout)
            alive = True
        except LighthouseError as exc:
            alive = exc.kind not in ("gone", "timeout")
        ok("refusal", all(refused) and alive, f"refused: {refused}, still answering: {alive}")

        proc.stdin.close()
        try:
            code = proc.wait(timeout)
            ok("close", code == 0, f"exit status {code}" + ("" if code == 0 else _tail(log)))
        except subprocess.TimeoutExpired:
            ok("close", False, f"still running {timeout:g} s after its stdin closed")
        return results
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        dash.close()
        for f in (proc.stdout, proc.stderr):
            try:
                f.close()
            except OSError:
                pass


def _tail(log: List[bytes]) -> str:
    text = b"".join(log[-20:]).decode("utf-8", "replace").strip()
    return f"\n  its log:\n    " + text.replace("\n", "\n    ") if text else ""


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--" not in argv:
        print("usage: python -m lighthouse_app.conformance [--app FOLDER] [--timeout S] -- <the app's command...>",
              file=sys.stderr)
        return 2
    at = argv.index("--")
    p = argparse.ArgumentParser(prog="python -m lighthouse_app.conformance")
    p.add_argument("--app", default=None, help="the app's folder (its app.toml); default: here")
    p.add_argument("--timeout", type=float, default=20.0)
    opts = p.parse_args(argv[:at])
    command = argv[at + 1:]
    if not command:
        print("the app's command, after --", file=sys.stderr)
        return 2
    results = check(command, opts.app, opts.timeout)
    for what, passed, said in results:
        print(f"{'ok  ' if passed else 'FAIL'}  {what}" + (f": {said}" if said else ""))
    passed = bool(results) and all(r[1] for r in results)
    print("conforms" if passed else "does not conform")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
