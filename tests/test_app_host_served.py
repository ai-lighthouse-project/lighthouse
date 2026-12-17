"""The edit guard as a harness's hook runs it (lighthouse/agents/execution/runtime/edit_guard.py): the path from the hook's
input asked of the platform's /api/apps/guard, and the refusal in the hook's own words. (The host's side of an app on
the Python server -- the gateway, its own agents, the desktop link, in-process -- went with that server, step 15.12a:
the platform's are its own tests' and the conformance suite's.)"""
import json
import os
import subprocess
import sys
import threading
import unittest
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

GUARD = os.path.join(ROOT, "lighthouse", "agents", "execution", "runtime", "edit_guard.py")      # the agent layer's, the app's url asked


class GuardScriptTest(unittest.TestCase):
    def test_the_guard_asks_the_platform_and_refuses_as_the_harness_has_it(self):
        """The guard as Claude Code's hook runs it: the path from the hook's input, asked of the platform, and the
        refusal in the hook's own words; a path not asked about, or a platform it cannot reach, lets the edit go."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        asked = []

        class Guard(BaseHTTPRequestHandler):
            def do_POST(self):
                path = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["path"]
                asked.append((self.path, path))
                body = json.dumps({"deny": "open in Scribe" if path.endswith("draft.scribe") else None}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        srv = HTTPServer(("127.0.0.1", 0), Guard)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}/api/apps/guard?gatherer=g&channel=c1"

        def run(given, where=url):
            return subprocess.run([sys.executable, GUARD, where, "claude"], input=json.dumps(given),
                                  capture_output=True, text=True, timeout=30)
        got = run({"tool_name": "Edit", "tool_input": {"file_path": "/w/draft.scribe"}})
        self.assertEqual(json.loads(got.stdout)["hookSpecificOutput"]["permissionDecisionReason"], "open in Scribe")
        self.assertEqual(run({"tool_name": "Write", "tool_input": {"file_path": "/w/notes.md"}}).stdout, "")
        self.assertEqual(asked[0], ("/api/apps/guard?gatherer=g&channel=c1", "/w/draft.scribe"))
        gone = run({"tool_input": {"file_path": "/w/draft.scribe"}}, "http://127.0.0.1:9/guard")
        self.assertEqual((gone.returncode, gone.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
