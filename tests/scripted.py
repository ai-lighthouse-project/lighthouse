"""What the tests that run ag under the platform share: conversations as codex sends them, a scripted Gatherer model
(ScriptedLLM: tasks of a few turns each, rankings reversed, every call recorded), and a home with ag's server asked
over stdio (ServerHome). Kept from ag's own tests (its test_core.py, test_server.py: tests/context/, ag's own suite, apart
from the platform's since step 14)."""

import io
import json
import os
import re
import tempfile
import unittest

from lighthouse.agents.context import building as ag_home
from context_lines import serve
from context_lines import server_for
from lighthouse.agents.context.store import paths
from lighthouse.agents.context.interface import LLM
from lighthouse.agents.execution.harnesses.codex import adaptor as codex

DEV = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "instructions"}]}


class ScriptedLLM(LLM):
    """Segments every window into tasks of `per_task` turns, splits oversized
    tasks in half, reverses rankings, and records every call."""

    def __init__(self, per_task=2, fail=False, retention=None, new_task=False):
        self.per_task, self.fail, self.retention = per_task, fail, retention or {}
        self.new_task, self.calls, self.prompts = new_task, [], []

    def complete(self, prompt, *, system=None, model, effort, timeout, purpose):
        self.calls.append(purpose)
        self.prompts.append(prompt)
        if self.fail:
            return ""
        if purpose == "boundary":
            return json.dumps({"new_task": self.new_task, "why": "scripted"})
        if purpose in ("segment", "subdivide"):
            first = int(re.search(r"(?:start at turn|starts at turn) (\d+)", prompt).group(1))
            last = int(re.search(r"(?:end at turn|ends at turn) (\d+)", prompt).group(1))
            size = self.per_task if purpose == "segment" else max(1, (last - first + 1) // 2)
            tasks, s = [], first
            while s <= last:
                e = min(last, s + size - 1)
                tasks.append({"name": f"task {s}-{e}", "description": f"turns {s} to {e}",
                              "start_turn": s, "end_turn": e})
                s = e + 1
            return json.dumps({"tasks": tasks})
        if purpose == "summarize":
            return json.dumps(self.retention)
        if purpose == "rank":
            ids = [int(n) for n in re.findall(r"^- id (\d+):", prompt, re.M)]
            return json.dumps({"ranking": list(reversed(ids))})
        return ""


def user(text, n):
    return {"type": "message", "role": "user", "id": f"u{n}",
            "content": [{"type": "input_text", "text": text}]}


def agent(text, n):
    return {"type": "message", "role": "assistant", "id": f"a{n}",
            "content": [{"type": "output_text", "text": text}]}


def call(n):
    return {"type": "function_call", "id": f"fc{n}", "call_id": f"c{n}",
            "name": "exec_command", "arguments": json.dumps({"cmd": f"step {n}"})}


def output(n):
    return {"type": "function_call_output", "id": f"fco{n}", "call_id": f"c{n}", "output": f"out {n}"}


PREAMBLE = [{"type": "message", "role": "developer", "id": "dev",
             "content": [{"type": "input_text", "text": "You are Codex."}]},
            {"type": "message", "role": "user", "id": "env",
             "content": [{"type": "input_text", "text": "<environment_context>cwd</environment_context>"}]}]


def conversation(turns, prefix="", start=1):
    items = []
    for n in range(start, start + turns):
        items += [user(f"{prefix}question {n}", f"{prefix}{n}"), call(f"{prefix}{n}"),
                  output(f"{prefix}{n}"), agent(f"{prefix}answer {n}", f"{prefix}{n}")]
    return items


def big_output(n, words=60):
    return {"type": "function_call_output", "id": f"fco{n}", "call_id": f"c{n}",
            "output": " ".join(f"line{n}-{i}" for i in range(words))}


def note(n, text="<environment_context>cwd</environment_context>"):
    """Context the harness adds mid-session (a pinned row once condensed past)."""
    return {"type": "message", "role": "user", "id": f"env{n}", "content": [{"type": "input_text", "text": text}]}


def long_turn(steps, start=1, words=60):
    """One user request and `steps` tool calls, each with a sizeable output."""
    items = [user("refactor the parser", f"L{start}")]
    for n in range(start, start + steps):
        items += [call(f"L{n}"), big_output(f"L{n}", words)]
    return items


def events(*items):
    return codex.to_events(list(items))


class ServerHome(unittest.TestCase):
    """A home of the test's own, ag's paths pointed at it, and ag's server asked over stdio (`ask`)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.saved = paths.TRACE_DIR, paths.HOME
        paths.HOME, paths.TRACE_DIR = self.root, os.path.join(self.root, "groups")
        ag_home._HOMES.clear()

    def tearDown(self):
        paths.TRACE_DIR, paths.HOME = self.saved
        ag_home._HOMES.clear()
        self.tmp.cleanup()

    def ask(self, *requests):
        out = io.StringIO()
        serve(server_for(), [json.dumps(dict(r, id=i)) for i, r in enumerate(requests, 1)], out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        return sorted(answers, key=lambda a: a["id"])        # as asked: each comes out as it is ready
