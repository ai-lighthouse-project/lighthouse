"""Policies stay pluggable without a change to Lighthouse's code (DESIGN.md, "Step 21: ag's code into the agent layer, the
plan": "Proved by a test"): a policy that is not in the `lighthouse` package -- once a file in the home's plugins/, once a
package installed apart (pip, into a folder of its own) -- chosen only through the settings (config.toml's
[context.policies.<name>], a group's `policy`), builds a model call's context end to end: the home's log service and
context service running (a worker of it, lighthouse/agents/context/service.py), a model call's request sent over
run/context.sock as a hook sends it (its interface's generated client), its context the policy's (newest first: no
built-in policy reads so).

And it loses nothing of what agents are told (DESIGN.md, "As built (22.6, the guide for every policy)"): what every
agent is told of the others is the interface's (actor_guide.py), which such a policy puts in its contexts as the
built-in one does -- the interface's own sketch of a policy too, run here as a plugin -- and a coordinator agent in its
group is told its own text by its harness, as in any group."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context import service as context_service  # noqa: E402
from lighthouse.agents.context.interface import Policy  # noqa: E402
from lighthouse.agents.context.interface.actor_guide import ACTOR_GUIDE, GUIDE  # noqa: E402
from lighthouse.agents.protocols import context_client  # noqa: E402
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

PY = sys.executable

#: A policy of the user's own: the interface alone, nothing else of Lighthouse's (the standard event types and what every
#: agent is told of the others, the interface's).
POLICY = textwrap.dedent('''
    from lighthouse.agents.context.interface import Context, Policy, Ref
    from lighthouse.agents.context.interface.actor_guide import ACTOR_GUIDE, GUIDE
    from lighthouse.agents.context.interface.event_types import EVENT_TYPES


    class NewestFirst(Policy):
        """What every agent is told of the others, then the conversation newest first: an order no built-in policy
        reads it in."""
        name = "newest_first"
        event_types = EVENT_TYPES               # what the adaptors and context sources emit

        def __init__(self, format=None, options=None):
            self.format, self.options = format, dict(options or {})

        def read(self, store, read):
            rows = [r for r in store.rows(match=read.properties) if r.row_id <= read.row_id]
            guide = self.format.make_section(ACTOR_GUIDE, GUIDE)
            made = store.make_item(guide, self.tokenizer, properties={"channel": read.properties.get("channel")},
                                   name=GUIDE)
            return Context([guide] + [r.payload for r in reversed(rows)],
                           [Ref(made_id=made)] + [Ref(row_id=r.row_id) for r in reversed(rows)], basis="newest-first")
''')

#: The interface's own sketch of a policy (Policy's doc: other_requests.py), as a reader would copy it into plugins/.
SKETCH = textwrap.dedent(re.findall(r"```python\n(.*?)```", Policy.__doc__ or "", re.S)[0])


def make_wheel(path: str, files: dict) -> None:
    """A wheel of `files` ({name: text}), as a build backend makes one: what pip installs with no index."""
    import base64
    import hashlib
    import zipfile
    info = "newest_policy-0.1.dist-info"
    files = dict(files, **{f"{info}/METADATA": "Metadata-Version: 2.1\nName: newest-policy\nVersion: 0.1\n",
                           f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\n"
                                            "Tag: py3-none-any\n"})
    record = []
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            data = text.encode()
            z.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            record.append(f"{name},sha256={digest},{len(data)}")
        z.writestr(f"{info}/RECORD", "\n".join(record + [f"{info}/RECORD,,"]) + "\n")


def guide_of(item: dict) -> dict:
    """An `ag` message of the context as the policy made it: its made item's id, which the context service adds,
    aside."""
    return {k: v for k, v in item.items() if k != "made_id"}


def asked(n: int) -> list:
    return [{"type": "user_message", "id": f"u{k}", "payload": {"role": "user", "content": f"question {k}"}}
            for k in range(1, n + 1)]


class PluggedPolicyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-plug-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "h")
        os.makedirs(os.path.join(self.home, "plugins"))
        os.makedirs(os.path.join(self.home, "groups"))
        with open(os.path.join(self.home, "plugins", "newest.py"), "w") as fh:
            fh.write(POLICY)
        with open(os.path.join(self.home, "plugins", "other_requests.py"), "w") as fh:
            fh.write(SKETCH)
        self.site = os.path.join(self.tmp, "site")                  # a package installed apart: pip, into its own
        wheel = os.path.join(self.tmp, "newest_policy-0.1-py3-none-any.whl")     # folder (no index: a wheel made here)
        make_wheel(wheel, {"newest_policy/__init__.py": POLICY})
        got = subprocess.run([PY, "-m", "pip", "install", "-q", "--no-deps", "--no-index", "--target", self.site,
                              wheel], capture_output=True, text=True, timeout=300)
        self.assertEqual(got.returncode, 0, got.stderr[-2000:])
        with open(os.path.join(self.home, "config.toml"), "w") as fh:
            fh.write('[context]\npolicy = "proactive_context_manager"\n\n[context.model]\nmodel = "claude-code/sonnet"\n\n'
                     '[context.policies.from_plugins]\nfile = "newest.py"\nclass = "NewestFirst"\n\n'
                     '[context.policies.from_a_package]\nclass = "newest_policy:NewestFirst"\n\n'
                     '[context.policies.other_requests]\nfile = "other_requests.py"\nclass = "OtherRequests"\n'
                     'options = { show = 3 }\n')
        for group, policy in (("p", "from_plugins"), ("q", "from_a_package"), ("r", "other_requests")):
            with open(os.path.join(self.home, "groups", f"{group}.toml"), "w") as fh:
                fh.write(f'policy = "{policy}"\ncontext_sources = []\n')
        self.saved = {k: os.environ.get(k) for k in ("LIGHTHOUSE_HOME", context_service.ENV)}
        self.addCleanup(self.restore)
        env = dict(os.environ, LIGHTHOUSE_HOME=self.home, PYTHONPATH=os.pathsep.join([ROOT, self.site]))
        env.pop(context_service.ENV, None)
        self.procs = []
        from lighthouse.core.clients import log as log_client
        self.spawn([PY, "-P", "-m", "lighthouse.core.log.service", "--home", self.home], env, "log")
        self.assertTrue(log_client.wait_for(homes.log_socket(self.home), 20), "the log service did not answer")
        self.path = homes.context_socket(self.home)
        self.spawn([PY, "-P", "-m", context_service.RUN, "--home", self.home, "--socket", self.path], env, "context")
        end = time.time() + 20
        while rpc.ping(self.path, 0.5) is None:
            self.assertLess(time.time(), end, "the context service did not answer")
            time.sleep(0.05)
        os.environ[context_service.ENV] = self.path

    def spawn(self, argv, env, name):
        out = open(os.path.join(self.tmp, f"{name}.log"), "ab")
        proc = subprocess.Popen(argv, env=env, stdout=out, stderr=out, start_new_session=True)
        out.close()
        self.procs.append(proc)
        self.addCleanup(self.end, proc)

    @staticmethod
    def end(proc):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()

    def restore(self):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def rewrite(self, group: str, channel: str) -> list:
        """The context a model call of `channel` in `group` gets, asked as a hook asks it."""
        client = context_client.connect(self.path)
        try:
            got = client.rewrite(group=group, events=asked(3), properties={"channel": channel})
        finally:
            client.rpc.close()
        self.assertNotIn("error", got, got)
        self.assertIsNotNone(got["context"], got.get("note"))      # (refused: the call's own messages, unmanaged)
        return got["context"]

    def test_a_policy_of_the_user_s_own_builds_the_context_from_plugins_or_a_package(self):
        for group in ("p", "q"):
            with self.subTest(group=group):
                context = self.rewrite(group, f"c-{group}")
                said = [e.get("payload", {}).get("content") for e in context if e.get("type") == "user_message"]
                self.assertEqual(said, ["question 3", "question 2", "question 1"])     # the plugged policy's order

    def test_it_gives_what_every_agent_is_told_of_the_others(self):
        """The interface's guide, from settings alone: the policy's first item, an `ag` message under the guide's
        made-item name (kept as a made item: the context service gives its id)."""
        for group in ("p", "q"):
            with self.subTest(group=group):
                context = self.rewrite(group, f"c-{group}")
                self.assertEqual(guide_of(context[0]), {"type": "ag", "name": GUIDE, "text": ACTOR_GUIDE})
                self.assertEqual(sum(1 for e in context if e.get("text") == ACTOR_GUIDE), 1)

    def test_the_interface_s_own_sketch_gives_it_too(self):
        """Policy's sketch, copied into plugins/ as a reader would: the guide first, then the conversation in order --
        its group read in turn with another group's under a policy of another name, in the one home: each group keeps
        its own policy (building.py's `locked_policy`), whatever the other's reads."""
        for _ in range(2):
            context = self.rewrite("r", "c-r")
            self.assertEqual(guide_of(context[0]), {"type": "ag", "name": GUIDE, "text": ACTOR_GUIDE})
            said = [e.get("payload", {}).get("content") for e in context if e.get("type") == "user_message"]
            self.assertEqual(said, ["question 1", "question 2", "question 3"])
            said = [e.get("payload", {}).get("content") for e in self.rewrite("p", "c-p")
                    if e.get("type") == "user_message"]
            self.assertEqual(said, ["question 3", "question 2", "question 1"])          # newest_first's

    def test_a_coordinator_agent_is_told_its_own_text_whatever_the_policy(self):
        """A coordinator agent in a group under a policy of one's own: what it is told as a coordinator agent
        (coordinator.md, its scope's words filled in) comes with its harness's own instructions on every run, as the
        agent layer launches it (the runtime handed service/guide.py's `instructions`), none of it the policy's; and its
        context, the policy's, opens with what every agent is told of the others, as any agent's does."""
        from lighthouse.agents.execution import harnesses
        from lighthouse.agents.model.agent import COORDINATOR, Agent
        from lighthouse.agents.execution.runtime import launch
        from lighthouse.agents.service import guide
        coordinator = Agent(id="c0ffee00-1", group="p", harness="claude", cwd=self.tmp, permission_mode="default",
                            created_at="2026-12-02T00:00:00Z", role=COORDINATOR)
        with unittest.mock.patch.multiple(homes, HOME=self.home, LIGHTHOUSE=self.home):
            told = launch.instructions(coordinator, guide.instructions)
        assert told is not None
        self.assertIn('# You are a coordinator agent, over the folder "p"', told)
        self.assertIn("Your id is c0ffee00-1.", told)
        self.assertNotIn(ACTOR_GUIDE, told)
        claude = harnesses.get("claude")
        assert claude is not None
        self.assertEqual(claude.command(coordinator.id, instructions=told)[:2], ["--append-system-prompt", told])
        self.assertEqual(guide_of(self.rewrite("p", coordinator.id)[0]),
                         {"type": "ag", "name": GUIDE, "text": ACTOR_GUIDE})

    def test_lighthouse_s_context_code_names_no_policy(self):
        """Nothing in the context side (the manager, the service and its ops) imports a policy by name: it loads the one
        the settings name (tests/test_layers.py holds the built-in policy to the interface)."""
        import ast
        top = os.path.join(ROOT, "lighthouse", "agents", "context")
        found = []
        for folder, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "policies")]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    tree = ast.parse(open(path, encoding="utf-8").read(), path)
                    for node in ast.walk(tree):
                        mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                            [node.module or ""] if isinstance(node, ast.ImportFrom) else []
                        found += [(os.path.relpath(path, ROOT), m) for m in mods
                                  if m.startswith("lighthouse.agents.context.policies")]
        self.assertEqual(found, [])


class BuiltInGuideTest(unittest.TestCase):
    def test_the_built_in_policy_gives_it_at_the_end_of_its_own_guide(self):
        """The built-in's guide, the first item of its every context: its own words on what it adds, then the
        interface's text as it is -- then, given the database, where the full history is."""
        from lighthouse.agents.context.policies.proactive_context_manager.config import ProactiveContextManagerConfig
        from lighthouse.agents.context.policies.proactive_context_manager.prompts import CONTEXT_GUIDE, DB_HINT
        from lighthouse.agents.context.policies.proactive_context_manager.read.sections import guide
        config = ProactiveContextManagerConfig()
        self.assertEqual(guide(config, None), CONTEXT_GUIDE + "\n\n" + ACTOR_GUIDE)
        self.assertEqual(guide(config, "/h/log.db"), CONTEXT_GUIDE + "\n\n" + ACTOR_GUIDE
                         + DB_HINT.format(db_path="/h/log.db", channel_column="p_channel"))


if __name__ == "__main__":
    unittest.main()
