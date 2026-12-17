"""The guard an agent's harness runs before each of its own file edits, when the application gives the agent one: an
EDIT hook with a `url` (lighthouse/agents/model/ports.py; the platform's, for an agent attached to an app that asks
`edit_guard`). What the harness gives it -- the file the edit would change -- and how it refuses are the harness's
(harness_kit's `guard_path`, `guard_refusal`; its hook is `edit_guard_args`: Claude Code's PreToolUse). It POSTs
{"path"} to the url, with the agent's run token (step 32.2b: RUN_TOKEN_VAR, in the environment the harness runs its
hooks in, which its launch gave it) as a bearer header -- never on its command line -- and refuses the edit with the
answer's `deny` (why, and what to use instead: DocWriter's edit_doc, say, which proposes the change for the author to
accept); none, a url it cannot reach, or any trouble lets the edit go. Run as a script, by the command
`command(url, harness)` makes (launch.py's `contributed_args`):

    python edit_guard.py "http://127.0.0.1:4200/api/apps/guard?gatherer=<g>&channel=<c>" <harness>
                                                                                (the hook's input on stdin)
"""
import json
import os
import shlex
import sys
import urllib.request

HERE = os.path.abspath(__file__)


def command(url: str, harness: str) -> str:
    """The command line that runs this guard for an agent of `harness`, asking `url`: with this Python, so it runs
    wherever the agent's shell does."""
    return f"{shlex.quote(sys.executable)} {shlex.quote(HERE)} {shlex.quote(url)} {shlex.quote(harness)}"


def main() -> int:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))))   # lighthouse's, at the top
    from lighthouse.agents.execution import harnesses
    from lighthouse.agents.model.agent import HarnessName, RUN_TOKEN_VAR
    from lighthouse.utils import run_token
    try:
        rules = harnesses.get(HarnessName(sys.argv[2]) if len(sys.argv) > 2 else harnesses.DEFAULT)
        path = rules.guard_path(json.load(sys.stdin)) if rules is not None else None
        if not path:
            return 0
        token = os.environ.get(RUN_TOKEN_VAR)
        headers = {"Content-Type": "application/json", **({run_token.HEADER: run_token.bearer(token)} if token else {})}
        req = urllib.request.Request(sys.argv[1], data=json.dumps({"path": path}).encode(), headers=headers,
                                     method="POST")
        with urllib.request.urlopen(req, timeout=5) as res:
            why = json.load(res).get("deny")
    except Exception:  # noqa: BLE001 - the edit is not held up by the hook's own trouble
        return 0
    if why and rules is not None:
        print(rules.guard_refusal(why))
    return 0


if __name__ == "__main__":
    sys.exit(main())
