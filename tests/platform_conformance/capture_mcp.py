"""MCP as real harnesses send it, captured (DESIGN.md, "Step 15", 6.1: the gateway's scenarios replay what Claude Code
and codex really ask, not requests built from their shapes): the installed `claude` and `codex` started against a
platform of a scratch test home -- a conformance Session's, never a home of anyone's -- each given an actor's apps'
MCP server through a proxy that keeps every request (its headers but Host, Authorization and the connection's own; its
body as sent), and its model at a fake on this machine that asks for one tool (apps_mine), then says "done". No
credentials: each harness runs with a configuration folder of its own and a made-up key; nothing leaves the machine.

    cd tests && PYTHONPATH=.. python -m platform_conformance.capture_mcp [--platform ts] [--out FILE]

writes mcp_requests.json beside this file (the gateway's scenarios read it): for each harness its version and its
requests in order. Run again when a harness's way of asking changes; then record the gateway's part again (on the
Python server) and read the recording's diff."""

import argparse
import http.client
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Any, Dict, List

from .session import Session

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "mcp_requests.json")
#: the headers kept of a request: what a server may read of it (not Host, Authorization or the connection's own)
KEPT = ("accept", "content-type", "user-agent", "mcp-protocol-version", "mcp-method", "mcp-session-id")
CODEX_MODEL = "gpt-5.1-codex"            # a model codex gives tools to (the fake answers whatever it is called)


def _sse(events: List[dict]) -> bytes:
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


class _Model(http.server.BaseHTTPRequestHandler):
    """The harness's model: Anthropic's Messages (Claude Code) or OpenAI's Responses (codex), streamed -- the apps'
    apps_mine called once, then "done". Nothing of a request kept."""
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802 - http.server's name
        n = int(self.headers.get("content-length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = {}
        tools = [t for t in body.get("tools") or [] if isinstance(t, dict)]
        if self.path.startswith("/v1/messages"):
            out, kind = self._messages(body, tools)
        elif self.path.startswith("/v1/responses"):
            out, kind = self._responses(body, tools), "text/event-stream"
        else:
            out, kind = b'{"error": {"type": "not_found", "message": "no such model route"}}', "application/json"
            self.send_response(404)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def _messages(self, body: dict, tools: List[dict]):
        mine = next((t["name"] for t in tools if str(t.get("name", "")).endswith("apps_mine")), None)
        answered = any(isinstance(c, dict) and c.get("type") == "tool_result" for m in body.get("messages") or []
                       for c in (m.get("content") if isinstance(m.get("content"), list) else []))
        message = {"id": "msg_capture", "type": "message", "role": "assistant", "model": body.get("model", "m"),
                   "content": [], "stop_reason": None, "stop_sequence": None,
                   "usage": {"input_tokens": 1, "output_tokens": 1}}
        call = bool(mine) and not answered
        block = ({"type": "tool_use", "id": "toolu_capture", "name": mine, "input": {}} if call
                 else {"type": "text", "text": "done"})
        stop = "tool_use" if call else "end_turn"
        if not body.get("stream"):
            return json.dumps({**message, "content": [block], "stop_reason": stop}).encode(), "application/json"
        delta = ({"type": "input_json_delta", "partial_json": "{}"} if call else {"type": "text_delta", "text": "done"})
        start = {**block, "input": {}} if call else {"type": "text", "text": ""}
        return _sse([{"type": "message_start", "message": message},
                     {"type": "content_block_start", "index": 0, "content_block": start},
                     {"type": "content_block_delta", "index": 0, "delta": delta},
                     {"type": "content_block_stop", "index": 0},
                     {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
                      "usage": {"output_tokens": 1}},
                     {"type": "message_stop"}]), "text/event-stream"

    def _responses(self, body: dict, tools: List[dict]) -> bytes:
        mine, space = None, None
        for t in tools:                         # codex puts an MCP server's tools in a namespace of their own
            for sub in t.get("tools") or [] if t.get("type") == "namespace" else [t]:
                if isinstance(sub, dict) and str(sub.get("name", "")).endswith("apps_mine"):
                    mine, space = sub["name"], (t.get("name") if t.get("type") == "namespace" else None)
        answered = any(isinstance(i, dict) and i.get("type") == "function_call_output" for i in body.get("input") or [])
        if mine and not answered:
            item = {"type": "function_call", "id": "fc_capture", "name": mine, "arguments": "{}",
                    "call_id": "call_capture", "status": "completed", **({"namespace": space} if space else {})}
        else:
            item = {"type": "message", "id": "msg_capture", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": "done", "annotations": []}]}
        usage = {"input_tokens": 1, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 1,
                 "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 2}
        return _sse([{"type": "response.created", "response": {"id": "resp_capture"}},
                     {"type": "response.output_item.done", "output_index": 0, "item": item},
                     {"type": "response.completed", "response": {"id": "resp_capture", "output": [item],
                                                                 "usage": usage}}])

    def log_message(self, *args: Any) -> None:
        pass


def _proxy(port: int, seen: List[dict], who: List[str]):
    """A server passing each request on to the platform's port, kept as it came (KEPT), with what it was answered."""
    class Proxy(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _pass(self) -> None:
            n = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(n) if n else b""
            sent = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "connection")}
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
            conn.request(self.command, self.path, body if self.command != "GET" else None,
                         {**sent, "Host": f"127.0.0.1:{port}"})
            r = conn.getresponse()
            data = r.read()
            got = r.getheaders()
            conn.close()
            kept = {k.lower(): v for k, v in self.headers.items() if k.lower() in KEPT}
            seen.append({"harness": who[0], "method": self.command, "headers": kept,
                         "body": body.decode("utf-8"), "status": r.status})
            self.send_response(r.status)
            for k, v in got:
                if k.lower() not in ("transfer-encoding", "connection", "date", "server", "content-length"):
                    self.send_header(k, v)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_GET = do_DELETE = _pass

        def log_message(self, *args: Any) -> None:
            pass
    return Proxy


def _served(handler) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def capture(platform: str = "ts") -> Dict[str, Any]:
    """Each harness's requests, as it sent them to a scratch platform's apps' MCP server (module doc)."""
    for exe in ("claude", "codex"):
        if not shutil.which(exe):
            raise SystemExit(f"capture_mcp: no `{exe}` on PATH")
    seen: List[dict] = []
    who = [""]
    scratch = tempfile.mkdtemp(prefix="gx-capture-")
    with Session(platform) as s:
        actors = {h: s.actor_new("hello", harness=h, cwd=s.work)["actor"]["id"] for h in ("claude", "codex")}
        proxy, model = _served(_proxy(s.d.port, seen, who)), _served(_Model)
        mcp = f"http://127.0.0.1:{proxy.server_address[1]}/mcp/"
        at = f"http://127.0.0.1:{model.server_address[1]}"
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("LIGHTHOUSE_", "CLAUDE", "CODEX", "ANTHROPIC", "OPENAI"))}
        versions = {}
        try:
            who[0] = "claude"
            home = os.path.join(scratch, "claude")
            os.makedirs(home)
            config = json.dumps({"mcpServers": {"ag-apps": {"type": "http", "url": mcp + actors["claude"],
                                                            "alwaysLoad": True}}})
            subprocess.run(["claude", "-p", "say hi", "--mcp-config", config, "--strict-mcp-config", "--max-turns", "3",
                            "--allowedTools", "mcp__ag-apps"], cwd=s.work, capture_output=True, timeout=180,
                           stdin=subprocess.DEVNULL,
                           env=dict(clean, CLAUDE_CONFIG_DIR=home, ANTHROPIC_API_KEY="sk-ant-capture-made-up",
                                    ANTHROPIC_BASE_URL=at, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
                                    DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1"))
            versions["claude"] = subprocess.run(["claude", "--version"], capture_output=True, text=True,
                                                env=dict(clean, CLAUDE_CONFIG_DIR=home)).stdout.split()[0]
            who[0] = "codex"
            home = os.path.join(scratch, "codex")
            os.makedirs(home)
            provider = (f'{{name="capture", base_url="{at}/v1", env_key="CAPTURE_KEY", wire_api="responses", '
                        "request_max_retries=0, stream_max_retries=0}")
            subprocess.run(["codex", "exec", "--skip-git-repo-check", "-m", CODEX_MODEL,
                            "-c", 'model_provider="capture"', "-c", f"model_providers.capture={provider}",
                            "-c", 'approval_policy="never"',
                            "-c", 'mcp_servers.ag-apps.default_tools_approval_mode="approve"',
                            "-c", f'mcp_servers.ag-apps.url="{mcp + actors["codex"]}"', "say hi"],
                           cwd=s.work, capture_output=True, timeout=180, stdin=subprocess.DEVNULL,
                           env=dict(clean, CODEX_HOME=home, CAPTURE_KEY="made-up"))
            versions["codex"] = subprocess.run(["codex", "--version"], capture_output=True, text=True,
                                               env=dict(clean, CODEX_HOME=home)).stdout.split()[-1]
        finally:
            proxy.shutdown()
            model.shutdown()
            shutil.rmtree(scratch, ignore_errors=True)
    return {h: {"version": versions.get(h, "?"),
                "requests": [{k: x[k] for k in ("method", "headers", "body")} for x in seen if x["harness"] == h]}
            for h in ("claude", "codex")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m platform_conformance.capture_mcp",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("--platform", default="ts")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    got = capture(a.platform)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(got, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    for h, v in got.items():
        asked = [json.loads(r["body"]).get("method", "?") if r["body"] else r["method"] for r in v["requests"]]
        print(f"{h} {v['version']}: {', '.join(asked)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
