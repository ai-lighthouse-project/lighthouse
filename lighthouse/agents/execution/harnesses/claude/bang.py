"""A command typed with ! in Claude Code, sent to the agent's executor (DESIGN.md, step 23; machine.py's module doc, "A
command typed with !"): bang_prefix.sh runs this with Claude Code's script around the command, its one argument.

    python bang.py SCRIPT       LIGHTHOUSE_BANG_URL: the relay's /x/<agent>/shell

It POSTs {command, cwd} there and writes what comes back as it comes: the command's output to stdout, then exits with
its code, the folder it ended in written where Claude Code reads it (the script's own `pwd -P >| FILE`). Its signals
(Esc in Claude Code) hang up, which stops the command there. The executor not reached, the command does not run here
either: it says so and exits 1.

The standard library alone, and Python 3.9's: it runs on whatever Python the agent's harness was given (LIGHTHOUSE_BANG_PYTHON)
before anything of Lighthouse's is imported, once a command."""

import http.client
import json
import os
import re
import signal
import sys
import urllib.parse

#: The file Claude Code reads the folder its command ended in from: its script's end (machine.py's CWD_FILE).
CWD_FILE = re.compile(r" && pwd -P >\| (\S+)\s*$")


def say(words: str) -> None:
    sys.stderr.write(f"lighthouse: {words}\n")
    sys.stderr.flush()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    script = argv[0] if argv else ""
    url = urllib.parse.urlsplit(os.environ.get("LIGHTHOUSE_BANG_URL", ""))
    if url.scheme != "http" or not url.hostname:
        say("no executor's address for this agent (LIGHTHOUSE_BANG_URL): the command did not run")
        return 1
    conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=None)

    def hang_up(signum, _frame):
        try:
            conn.close()                            # (the relay sees it gone: the command stopped there)
        finally:
            os._exit(128 + signum)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, hang_up)
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = None
    try:
        token = os.environ.get("LIGHTHOUSE_RUN_TOKEN")     # (its run's, step 32.3b1: the relay keeps none)
        conn.request("POST", url.path, json.dumps({"command": script, "cwd": cwd}),
                     {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        answer = conn.getresponse()
    except OSError as exc:
        say(f"this agent's executor could not be reached ({exc}): the command did not run")
        return 1
    if answer.status != 200:
        say(f"this agent's executor did not take the command ({answer.status}: "
            f"{answer.read().decode('utf-8', 'replace').strip()})")
        return 1
    code, ended = 1, None
    out = sys.stdout.buffer
    for line in answer:
        try:
            said = json.loads(line)
        except ValueError:
            continue
        if "out" in said:
            out.write(str(said["out"]).encode("utf-8", "replace"))
            out.flush()
        if "error" in said:
            say(str(said["error"]))
        if "code" in said:
            code, ended = int(said["code"]), said.get("cwd")
    found = CWD_FILE.search(script)
    if found and isinstance(ended, str) and os.path.isdir(ended):
        try:
            with open(found.group(1), "w") as fh:
                fh.write(ended + "\n")
        except OSError:
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
