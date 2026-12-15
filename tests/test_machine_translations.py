"""The harnesses' machine tools translated into an executor's (DESIGN.md, "Step 23": agents' tools run by apps; phase
23.3): Claude Code's stand-ins (harnesses/claude/machine.py) and Codex's exec-server (harnesses/codex/machine.py), each
against the real executor app (apps/executor) on the fake Lighthouse, its commands a real supervisor's on a scratch home;
the relay's /x/<agent>/ routes (model_calls/machines.py) reaching it through an MCP endpoint as the platform's gateway
would; and what a launch is given: the runtime's `machine_of`, the registration the relay reads, Claude Code's
`--tools` and stand-ins' server, Codex's CODEX_EXEC_SERVER_URL; a harness without the part runs its own tools."""

import asyncio
import base64
import dataclasses
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "apps", "executor"))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import galaxia  # noqa: E402,F401 - this checkout's galaxia_app first (galaxia/sdk)
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402
from galaxia_app import GalaxiaError  # noqa: E402
from galaxia_app.testing import FakeGalaxia  # noqa: E402

from executor import backend, records  # noqa: E402
from galaxia.agents.execution.harnesses import executor as executors, launching, registry  # noqa: E402
from galaxia.agents.execution.harnesses.claude import files as claude_files, machine as claude_machine  # noqa: E402
from galaxia.agents.execution.harnesses.claude.transcript import tool_call  # noqa: E402
from galaxia.agents.execution.harnesses.codex import machine as codex_machine  # noqa: E402
from galaxia.agents.execution.harnesses.executor import ExecutorError, Machine, result_of  # noqa: E402
from galaxia.agents.execution.model_calls import machines, relays  # noqa: E402
from galaxia.agents.execution.model_calls.machines import Executor  # noqa: E402
from galaxia.agents.execution.runtime import launch  # noqa: E402
from galaxia.agents.model.agent import Agent  # noqa: E402
from galaxia.agents.model.ports import Contributions, Executor as Given, ToolServer  # noqa: E402
from galaxia.core.clients import supervisor as sv  # noqa: E402
from tests.test_executor import manifest  # noqa: E402

WAIT = 20.0
AGENT = "a1b2c3"


def content(path, binary=False):
    with open(path, "rb" if binary else "r") as fh:
        return fh.read()


def served(fake, inst, tool, args):
    """The executor's tool called as the platform's gateway calls it: its answer MCP's result, a refusal an error
    result in its words (apps/tools.ts's `toolError`)."""
    try:
        return fake.tool(inst, tool, args, "c1")
    except GalaxiaError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}


class Supervised(unittest.IsolatedAsyncioTestCase):
    """A real supervisor on a scratch home, a client of it for the executor's backend (as test_executor's)."""

    @classmethod
    def setUpClass(cls):
        cls.home_tmp = tempfile.mkdtemp(prefix="gx-mt-")
        cls.home = os.path.join(cls.home_tmp, "h")
        os.makedirs(cls.home)
        cls.proc = sv.start(cls.home, watch_stdin=True, env=dict(os.environ))
        cls.owner = sv.connect(cls.home)
        said = ("import os, time\nprint(os.environ['GALAXIA_SUPERVISOR'], os.environ['GALAXIA_SUPERVISOR_TOKEN'], "
                "flush=True)\ntime.sleep(3600)")
        cls.owner.start({"name": "executor-backend", "argv": [sys.executable, "-c", said], "env": {},
                         "cwd": cls.home, "client": True, "output": "ring"})
        data, end = b"", 0
        deadline = time.time() + WAIT
        while b"\n" not in data and time.time() < deadline:
            got, _, end, _, _ = cls.owner.output("executor-backend", end, wait=1.0)
            data += got
        sock, token = data.decode().split()
        cls.supervisor = staticmethod(lambda: sv.Client(sock, token))

    @classmethod
    def tearDownClass(cls):
        try:
            cls.owner.shutdown()
        except sv.Refused:
            pass
        cls.owner.close()
        cls.proc.stdin.close()
        cls.proc.wait(10)
        shutil.rmtree(cls.home_tmp, ignore_errors=True)

    def setUp(self):
        self.folder = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-folder-"))
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-tmp-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Claude Code's own folder: outside the executor's folders, as ~/.claude is (its memory's, OwnFiles)
        self.config = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-config-"))
        self.addCleanup(shutil.rmtree, self.config, True)
        from executor import places
        for patch in (mock.patch.object(places, "TEMPORARY", (self.tmp,)),  # (file_touched: the executor's, 1.6)
                      mock.patch.object(claude_machine, "TASKS", os.path.join(self.tmp, "tasks")),
                      mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.config})):
            patch.start()
            self.addCleanup(patch.stop)
        environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.home, "LANG": "C"}

        def setup(g):
            self.addCleanup(backend.setup(g, supervisor=self.supervisor, environment=environment).close)
        self.fake = FakeGalaxia(setup, manifest=manifest())
        self.addCleanup(self.fake.close)
        self.inst = self.fake.open(folder=self.folder)
        self.fake.attach(self.inst, "c1")
        self.machine = Machine(agent=AGENT, url="", prefix="executor_", cwd=self.folder, harness="claude")

    def local(self):
        """The executor's tools called in this process, as the gateway would call them (its MCP result read), on the
        window serving the agent (`serving`: another put in its place, as the platform routes the calls of an agent
        whose task was sent to another machine); each tool asked kept (`asked`)."""
        test = self
        test.serving, test.asked = self.inst, []

        class Local:
            async def call(self, tool, args):
                test.asked.append(tool)
                args = {k: v for k, v in args.items() if v is not None}
                return result_of(await asyncio.to_thread(served, test.fake, test.serving, tool, args))
        return Local()

    def another_window(self):
        """An executor window at another folder, the agent attached -> (it, its folder)."""
        folder = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-other-"))
        self.addCleanup(shutil.rmtree, folder, True)
        inst = self.fake.open(folder=folder)
        self.fake.attach(inst, "c1")
        return inst, folder

    def path(self, *parts):
        return os.path.join(self.folder, *parts)


class StandInsTest(Supervised):
    """Claude Code's machine tools as stand-ins: its own names and schemas, its semantics."""

    def setUp(self):
        super().setUp()
        _, data, _ = claude_machine.tools_for("2.1.336")
        self.s = claude_machine.StandIns(self.local(), self.machine, data["tools"])

    async def tool(self, name, **args):
        got = await self.s.call(name, args, "toolu_1")
        text = "\n".join(c.get("text", "") for c in got["content"] if c.get("type") == "text")
        return text, got["isError"]

    async def test_its_own_names_schemas_and_descriptions(self):
        listed = (await self.s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}))["result"]["tools"]
        self.assertEqual([t["name"] for t in listed], ["Bash", "Read", "Edit", "Write", "NotebookEdit", "TaskStop"])
        bash = next(t for t in listed if t["name"] == "Bash")
        self.assertIn("run_in_background", bash["inputSchema"]["properties"])
        self.assertEqual(bash["inputSchema"]["properties"]["waited_on"]["type"], "boolean")   # Lighthouse's own field
        self.assertNotIn("waited_on", claude_machine.tools_for("2.1.336")[1]["tools"]["Bash"]["input_schema"]["properties"])   # (the captured schema kept)
        self.assertNotIn("waited_on", json.dumps([t for t in listed if t["name"] != "Bash"]))
        self.assertTrue(bash["description"].startswith("Executes a bash command"))
        init = await self.s.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                    "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertIsNone(await self.s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    async def test_bash_its_folder_carried_its_failures_and_its_output_cut(self):
        os.makedirs(self.path("sub"))
        self.assertEqual(await self.tool("Bash", command="echo hi"), ("hi", False))
        self.assertEqual(await self.tool("Bash", command="cd sub && pwd"), (self.path("sub"), False))
        self.assertEqual(await self.tool("Bash", command="pwd"), (self.path("sub"), False))      # carried
        text, err = await self.tool("Bash", command="cd / && pwd")                               # outside: put back
        self.assertEqual((text, err), (f"/\nShell cwd was reset to {self.folder}", False))
        self.assertEqual(await self.tool("Bash", command="pwd"), (self.folder, False))
        self.assertEqual(await self.tool("Bash", command="cd sub; echo no >&2; exit 3"), ("Exit code 3\nno", True))
        self.assertEqual(await self.tool("Bash", command="pwd"), (self.folder, False))          # failed: stays
        self.assertEqual(await self.tool("Bash", command="true"), ("(Bash completed with no output)", False))
        text, _ = await self.tool("Bash", command="for i in $(seq 1 9000); do echo line$i; done")
        self.assertIn("lines truncated] ...", text)
        self.assertLessEqual(len(text), claude_machine.MAX_OUTPUT + 60)

    async def test_where_its_executor_s_folder_is_not_claude_code_s_own(self):
        # (an executor on another machine: Claude Code started in a folder of the home that is not there)
        mine = os.path.join(self.tmp, "on-the-home", "w")
        _, data, _ = claude_machine.tools_for("2.1.336")
        s = claude_machine.StandIns(self.local(), Machine(agent=AGENT, url="", prefix="executor_", cwd=mine,
                                                          harness="claude"), data["tools"])

        async def tool(name, **args):
            got = await s.call(name, args, "toolu_1")
            return "\n".join(c.get("text", "") for c in got["content"] if c.get("type") == "text"), got["isError"]
        self.assertEqual(await tool("Bash", command="pwd"), (self.folder, False))      # its commands start there
        self.assertEqual(await tool("Write", file_path=os.path.join(mine, "a.py"), content="print(1)\n"),
                         (f"File created successfully at: {self.path('a.py')}", False))
        self.assertEqual(content(self.path("a.py")), "print(1)\n")                     # in the executor's folder
        self.assertFalse(os.path.exists(mine))
        self.assertFalse((await tool("Edit", file_path="a.py", old_string="1", new_string="2"))[1])
        self.assertEqual(await tool("Bash", command="python3 a.py"), ("2", False))
        text, _ = await tool("Bash", command="cd / && pwd")
        self.assertEqual(text, f"/\nShell cwd was reset to {self.folder}")

    async def test_a_command_cut_off_with_its_machine_s_link_is_asked_again(self):
        local, cut, going = self.local(), [], []

        class Cut:                                     # its first `run` cut off: the command runs on there
            async def call(self, tool, args):
                if tool == "run" and not cut:
                    cut.append(args)
                    going.append(asyncio.ensure_future(local.call(tool, args)))
                    await asyncio.sleep(0.3)
                    raise ExecutorError("executor: the other side ended")
                return await local.call(tool, args)
        _, data, _ = claude_machine.tools_for("2.1.336")
        s = claude_machine.StandIns(Cut(), self.machine, data["tools"])
        with mock.patch.object(executors, "LOST_PAUSE", 0.05):
            got = await s.call("Bash", {"command": "echo once >> n.txt; sleep 1; echo done"}, "toolu_cut")
        await asyncio.gather(*going)
        self.assertEqual((got["content"][0]["text"], got["isError"]), ("done", False))
        self.assertEqual(content(self.path("n.txt")), "once\n")                     # run once
        with mock.patch.object(executors, "LOST_WAIT", 0.2), mock.patch.object(executors, "LOST_PAUSE", 0.05):
            class Gone:
                async def call(self, tool, args):
                    raise ExecutorError("Executor: machine vm is unreachable since then: its link ended")
            s2 = claude_machine.StandIns(Gone(), self.machine, data["tools"])
            s2.where = executors.Where(self.folder, None)
            got = await s2.call("Bash", {"command": "true"}, "toolu_gone")         # not back in time: said so
        self.assertTrue(got["isError"])
        self.assertIn("is unreachable since", got["content"][0]["text"])

    async def test_bash_in_the_background_read_and_stopped(self):
        text, err = await self.tool("Bash", command="echo started; sleep 30", run_in_background=True)
        self.assertFalse(err)
        tid = text.split("ID: ", 1)[1].split(".", 1)[0]
        output = text.split("written to: ", 1)[1].split(". ", 1)[0]
        self.assertRegex(tid, r"^b[a-z0-9]{8}$")
        self.assertTrue(output.endswith(f"/{AGENT}/{tid}.output"))
        deadline = time.time() + WAIT
        while time.time() < deadline:
            text, err = await self.tool("Read", file_path=output)
            if "started" in text:
                break
            await asyncio.sleep(0.2)
        self.assertEqual((text, err), ("1\tstarted\n2\t", False))
        text, err = await self.tool("TaskStop", task_id=tid)
        self.assertFalse(err)
        self.assertTrue(json.loads(text)["message"].startswith(f"Successfully stopped task: {tid} ("))
        self.assertEqual(await self.tool("TaskStop", task_id="bnothere1"),
                         ("<tool_use_error>No task found with ID: bnothere1</tool_use_error>", True))

    async def test_a_background_command_not_saying_waited_on_is_refused_once_its_tools_were_listed(self):
        """An agent told of `waited_on` (its tools listed) that leaves it out of a background command: refused, nothing
        run, the refusal saying what to give; given (true or false), run. Never listed (a Claude Code started before
        the field, its tool list kept across an update): run as before. A foreground command: never asked for it."""
        text, err = await self.tool("Bash", command="sleep 0.2", run_in_background=True)
        self.assertFalse(err)                                    # (not listed: run, as before the field)
        await self.s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        before = set(self.s.tasks)
        for said in ({}, {"waited_on": "yes"}, {"waited_on": None}):
            self.assertEqual(await self.tool("Bash", command="sleep 0.2", run_in_background=True, **said),
                             (claude_machine.MISSING_WAITED_ON, True))
        self.assertEqual(set(self.s.tasks), before)              # nothing started
        self.assertIn("waited_on is required with run_in_background", claude_machine.MISSING_WAITED_ON)
        for waited in (True, False):
            text, err = await self.tool("Bash", command="sleep 0.2", run_in_background=True, waited_on=waited)
            self.assertFalse(err)
            self.assertTrue(text.startswith("Command running in background with ID: "))
        self.assertEqual(len(self.s.tasks), len(before) + 2)
        self.assertEqual(await self.tool("Bash", command="echo here"), ("here", False))

    async def test_a_command_past_its_timeout_is_moved_to_the_background(self):
        text, err = await self.tool("Bash", command="echo early; sleep 20", timeout=1500)
        self.assertFalse(err)
        self.assertIn("did not complete within its 2s timeout and was moved to the background (ID: ", text)
        tid = text.split("(ID: ", 1)[1].split(")", 1)[0]
        output = text.split("written to: ", 1)[1].split(". ", 1)[0]
        got, _ = await self.tool("Read", file_path=output)              # what the executor keeps, read through
        self.assertIn("1\tearly", got)
        self.assertFalse((await self.tool("TaskStop", task_id=tid))[1])

    async def test_its_records_and_the_note_of_its_end_say_the_agent_s_command(self):
        # (not the stand-in's own lines around it: its folder carried, its output to a file)
        await self.tool("Bash", command="echo hi")
        text, _ = await self.tool("Bash", command="sleep 0.6; echo late", timeout=200)     # moved to the background
        self.assertIn("moved to the background", text)
        await self.tool("Bash", command="sleep 0.2", run_in_background=True)
        deadline = time.time() + WAIT
        while time.time() < deadline and len([r for r in self.fake.rows if r["type"] == "context_stream"]) < 2:
            await asyncio.sleep(0.05)
        notes = sorted(r["payload"]["text"] for r in self.fake.rows if r["type"] == "context_stream")
        self.assertEqual(len(notes), 2)
        self.assertTrue(notes[0].startswith(records.FROM + 'Background command "sleep 0.2" completed'), notes[0])
        self.assertTrue(notes[1].startswith(records.FROM + 'Background command "sleep 0.6; echo late" completed'),
                        notes[1])
        ran = [r["payload"]["command"] for r in self.fake.rows if r["type"] == "executor.ran"]
        self.assertEqual(sorted(ran), ["echo hi", "sleep 0.2", "sleep 0.6; echo late"])

    async def test_its_executor_replaced_mid_session_by_one_at_another_folder(self):
        # (its task sent to another machine: the platform routes its next call to the new executor window)
        os.makedirs(self.path("sub"))
        self.assertEqual(await self.tool("Bash", command="cd sub && pwd"), (self.path("sub"), False))
        text, err = await self.tool("Read", file_path="/no-such-root/x.txt")
        self.assertTrue(err)
        self.assertEqual(self.asked.count("stat"), 1, "a refusal of its own: its folder not learned again")
        inst, other = self.another_window()
        self.serving = inst
        self.assertEqual(await self.tool("Bash", command="pwd"), (f"{other}\nShell cwd was reset to {other}", False))
        self.assertEqual(self.asked.count("stat"), 2)                # learned again, once
        self.assertEqual(await self.tool("Bash", command="pwd"), (other, False))
        text, err = await self.tool("Write", file_path=self.path("new.txt"), content="there\n")   # in its own folder
        self.assertFalse(err, text)
        self.assertEqual(content(os.path.join(other, "new.txt")), "there\n")
        self.assertFalse(os.path.exists(self.path("new.txt")))
        self.serving = self.inst                                     # and back: its own folder again
        self.assertEqual(await self.tool("Bash", command="pwd"), (self.folder, False))
        self.assertEqual(await self.tool("Read", file_path=os.path.join(other, "hello.txt")),
                         (f"File does not exist. Note: your current working directory is {self.folder}.", True))

    async def test_its_executor_replaced_by_one_that_may_use_the_old_folder_too(self):
        # (the old folder in the temporary folder, which every executor may use: none of its paths refused as outside)
        old = os.path.join(self.tmp, "w")
        os.makedirs(old)
        first = self.fake.open(folder=old)
        self.fake.attach(first, "c1")
        self.serving = first
        self.machine.cwd = old
        _, data, _ = claude_machine.tools_for("2.1.336")
        self.s = claude_machine.StandIns(self.s.executor, self.machine, data["tools"])
        self.assertEqual(await self.tool("Bash", command="pwd"), (old, False))
        inst, other = self.another_window()
        self.serving = inst
        self.assertEqual(await self.tool("Bash", command="pwd && touch here.txt"), (other, False))
        self.assertTrue(os.path.exists(os.path.join(other, "here.txt")))
        self.assertFalse(os.path.exists(os.path.join(old, "here.txt")))       # never run in the old one's folder

    async def test_read_numbered_its_slices_and_what_it_says_of_no_file(self):
        with open(self.path("a.txt"), "w") as fh:
            fh.write("one\ntwo\nthree\n")
        self.assertEqual(await self.tool("Read", file_path=self.path("a.txt")), ("1\tone\n2\ttwo\n3\tthree\n4\t", False))
        self.assertEqual(await self.tool("Read", file_path=self.path("a.txt"), offset=2, limit=1), ("2\ttwo", False))
        self.assertEqual(await self.tool("Read", file_path=self.path("nope")),
                         (f"File does not exist. Note: your current working directory is {self.folder}.", True))
        open(self.path("empty"), "w").close()
        self.assertEqual(await self.tool("Read", file_path=self.path("empty")), (claude_machine.EMPTY, False))
        self.assertIn("shorter than the provided offset (9)", (await self.tool("Read", file_path=self.path("a.txt"),
                                                                                 offset=9))[0])
        self.assertTrue((await self.tool("Read", file_path=self.folder))[0].startswith("EISDIR"))
        with open(self.path("long.txt"), "w") as fh:
            fh.write("x" * 3000)
        self.assertTrue((await self.tool("Read", file_path=self.path("long.txt")))[0].endswith("... [truncated]"))

    async def test_edit_and_write_on_what_was_read(self):
        p = self.path("f.py")
        with open(p, "w") as fh:
            fh.write("a = 1\nb = 1\n")
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="a = 1", new_string="a = 2"),
                         (claude_machine.NOT_READ, True))
        self.assertEqual(await self.tool("Write", file_path=p, content="x"), (claude_machine.NOT_READ, True))
        await self.tool("Read", file_path=p)
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="a = 1", new_string="a = 2"),
                         (f"The file {p} has been updated successfully.", False))
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="= 2\nb = 1", new_string="= 3\nb = 3"),
                         (f"The file {p} has been updated successfully.", False))     # its own edit: seen as it left it
        self.assertEqual(content(p), "a = 3\nb = 3\n")
        text, err = await self.tool("Edit", file_path=p, old_string="= 3", new_string="= 4")
        self.assertTrue(err)
        self.assertTrue(text.startswith("Found 2 matches of the string to replace, but replace_all is false."))
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="zzz", new_string="y"),
                         ("String to replace not found in file.\nString: zzz", True))
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="= 3", new_string="= 4", replace_all=True),
                         (f"The file {p} has been updated successfully.", False))
        with open(p, "a") as fh:                                       # changed by someone else since
            fh.write("c = 1\n")
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="a = 4", new_string="a = 5"),
                         (claude_machine.MODIFIED, True))
        self.assertEqual(await self.tool("Write", file_path=p, content="new\n"), (claude_machine.MODIFIED, True))
        await self.tool("Read", file_path=p)
        self.assertEqual(await self.tool("Write", file_path=p, content="new\n"),
                         (f"The file {p} has been updated successfully.", False))
        q = self.path("made", "g.txt")
        self.assertEqual(await self.tool("Write", file_path=q, content="hello\n"),
                         (f"File created successfully at: {q}", False))
        self.assertEqual(await self.tool("Edit", file_path=self.path("h.txt"), old_string="", new_string="h\n"),
                         (f"File created successfully at: {self.path('h.txt')}", False))
        self.assertEqual(await self.tool("Edit", file_path=p, old_string="x", new_string="x"),
                         (claude_machine.NO_CHANGE, True))
        away = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-away-"))     # outside its folders: its harness's to check
        self.addCleanup(shutil.rmtree, away, True)
        self.assertEqual(await self.tool("Write", file_path=os.path.join(away, "o.txt"), content="o\n"),
                         (f"File created successfully at: {os.path.join(away, 'o.txt')}", False))

    async def test_a_notebook_read_as_cells_and_a_cell_replaced(self):
        nb = {"cells": [{"cell_type": "code", "id": "c1", "metadata": {}, "source": ["print(1)"], "outputs": [],
                         "execution_count": None}], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
        p = self.path("n.ipynb")
        with open(p, "w") as fh:
            json.dump(nb, fh)
        text, _ = await self.tool("Read", file_path=p)
        self.assertIn('<cell id="c1">', text)
        self.assertEqual(await self.tool("NotebookEdit", notebook_path=p, cell_id="c1", new_source="print(2)"),
                         ("Updated cell c1 with print(2)", False))
        self.assertEqual(json.loads(content(p))["cells"][0]["source"], ["print(2)"])

    def test_chat_reads_a_stand_in_as_its_own_tool(self):
        c = tool_call({"id": "t", "name": "mcp__machine__Bash", "input": {"command": "ls", "description": "list"}})
        self.assertEqual((c.name, c.action, c.view["shape"], c.view["command"]), ("mcp__machine__Bash", "shell", "shell",
                                                                                  "ls"))
        e = tool_call({"id": "t", "name": "mcp__machine__Edit", "input": {"file_path": "/a", "old_string": "x",
                                                                          "new_string": "y"}})
        self.assertEqual((e.action, e.paths, e.view["title"]), ("edit", ["/a"], "Update"))
        self.assertEqual(tool_call({"id": "t", "name": "mcp__other__Bash", "input": {}}).action, "other")

    async def test_its_own_memory_is_read_and_written_on_the_home_not_by_the_executor(self):
        memory = os.path.join(self.config, "projects", claude_files._key(self.folder), "memory")
        note = os.path.join(memory, "a-note.md")
        self.assertEqual(await self.tool("Write", file_path=note, content="---\nname: a-note\n---\n\nfirst\n"),
                         (f"File created successfully at: {note}", False))
        self.assertEqual(content(note), "---\nname: a-note\n---\n\nfirst\n")
        index = os.path.join(memory, "MEMORY.md")
        self.assertFalse((await self.tool("Write", file_path=index, content="- [A note](a-note.md) — first\n"))[1])
        self.assertEqual(await self.tool("Read", file_path=index), ("1\t- [A note](a-note.md) — first\n2\t", False))
        self.assertEqual(await self.tool("Edit", file_path=note, old_string="first", new_string="second"),
                         (f"The file {note} has been updated successfully.", False))
        self.assertEqual(content(note), "---\nname: a-note\n---\n\nsecond\n")
        with open(note, "a") as fh:                                   # changed since it was read: refused as ever
            fh.write("more\n")
        self.assertEqual(await self.tool("Edit", file_path=note, old_string="second", new_string="third"),
                         (claude_machine.MODIFIED, True))
        self.assertEqual(await self.tool("Edit", file_path=os.path.join(memory, "unread.md"), old_string="a",
                                         new_string="b"), (claude_machine.missing(self.folder), True))
        text, err = await self.tool("Read", file_path=memory)
        self.assertEqual((text, err), (f"EISDIR: illegal operation on a directory, read '{memory}'", True))
        self.assertFalse({"read", "write", "replace"} & set(self.asked))  # none of it the executor's
        # another project's memory is not its own: the executor's, wherever its machine is
        other = os.path.join(self.config, "projects", "-somewhere-else", "memory", "x.md")
        self.assertFalse((await self.tool("Write", file_path=other, content="other\n"))[1])
        self.assertEqual(self.asked[-1], "write")
        self.assertEqual(content(other), "other\n")
        # a link out of its memory folder leads outside it: the executor's too
        away = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-away-"))
        self.addCleanup(shutil.rmtree, away, True)
        os.symlink(away, os.path.join(memory, "away"))
        self.asked.clear()
        self.assertFalse((await self.tool("Write", file_path=os.path.join(memory, "away", "x.md"), content="x\n"))[1])
        self.assertIn("write", self.asked)
        self.assertEqual(content(os.path.join(away, "x.md")), "x\n")

    async def test_its_own_memory_stays_on_the_home_where_its_executor_s_folder_is_another(self):
        # (Claude Code started in a folder of the home -- its own folder inside it, as ~/.claude is in ~ -- and its
        # executor elsewhere: a path of its memory is not the executor's, though it is in Claude Code's folder)
        mine = os.path.join(self.tmp, "on-the-home")
        config = os.path.join(mine, ".claude")
        os.makedirs(config)
        _, data, _ = claude_machine.tools_for("2.1.336")
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": config}):
            s = claude_machine.StandIns(self.local(), Machine(agent=AGENT, url="", prefix="executor_", cwd=mine,
                                                              harness="claude"), data["tools"])
            note = os.path.join(config, "projects", claude_files._key(mine), "memory", "n.md")
            got = await s.call("Write", {"file_path": note, "content": "kept\n"}, "toolu_1")
            self.assertEqual(got["content"][0]["text"], f"File created successfully at: {note}")
            got = await s.call("Write", {"file_path": os.path.join(mine, "a.py"), "content": "x\n"}, "toolu_2")
        self.assertEqual(content(note), "kept\n")
        self.assertFalse(os.path.exists(os.path.join(self.folder, ".claude")))
        self.assertEqual(content(self.path("a.py")), "x\n")         # (its other files: the executor's, as ever)


class ExecServerTest(Supervised):
    """Codex's exec-server protocol over the relay's /x/<agent>/exec, each call the executor's."""

    async def asyncSetUp(self):
        self.machine.harness = "codex"
        self.machine.version = "0.169.1"
        server = self.server = codex_machine.ExecServer(self.local(), self.machine)

        async def ws(request):
            sock = web.WebSocketResponse()
            await sock.prepare(request)
            await server.serve(sock)
            return sock
        app = web.Application()
        app.router.add_get("/x/{agent}/exec", ws)
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.ws = await self.client.ws_connect(f"/x/{AGENT}/exec")
        self.ids = iter(range(1, 10_000))
        self.notes = []

    async def asyncTearDown(self):
        await self.ws.close()
        await self.client.close()

    async def ask(self, method, **params):
        mid = next(self.ids)
        await self.ws.send_str(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            got = json.loads((await asyncio.wait_for(self.ws.receive(), WAIT)).data)
            if got.get("id") == mid:
                return got
            self.notes.append(got)

    async def until(self, method, pid):
        deadline = time.time() + WAIT
        while time.time() < deadline:
            found = [n for n in self.notes if n.get("method") == method and n["params"].get("processId") == pid]
            if found:
                return found[0]
            try:
                self.notes.append(json.loads((await asyncio.wait_for(self.ws.receive(), 2)).data))
            except asyncio.TimeoutError:
                pass
        self.fail(f"no {method} for {pid}")

    def uri(self, *parts):
        return "file://" + self.path(*parts)

    async def test_initialize_and_a_command_streamed_and_read(self):
        init = (await self.ask("initialize", clientName="codex-environment", resumeSessionId=None))["result"]
        self.assertEqual(init["environmentInfo"]["cwd"], "file://" + self.folder)
        self.assertEqual(init["environmentInfo"]["executorVersion"], "0.169.1")
        await self.ws.send_str(json.dumps({"method": "initialized", "params": {}}))
        started = await self.ask("process/start", processId="p1", argv=["/bin/bash", "-lc", "echo hello; exit 4"],
                                 cwd="file://" + self.folder, env={"X": "1"}, tty=False, pipeStdin=False, arg0=None)
        self.assertEqual(started["result"]["processId"], "p1")
        exited = await self.until("process/exited", "p1")
        self.assertEqual(exited["params"]["exitCode"], 4)
        out = b"".join(base64.b64decode(n["params"]["chunk"]) for n in self.notes
                       if n.get("method") == "process/output")
        self.assertEqual(out, b"hello\n")
        await self.until("process/closed", "p1")
        read = (await self.ask("process/read", processId="p1", afterSeq=None, maxBytes=None, waitMs=0))["result"]
        self.assertEqual((read["exited"], read["exitCode"], read["closed"]), (True, 4, True))
        self.assertEqual(base64.b64decode(read["chunks"][0]["chunk"]), b"hello\n")
        self.assertIn("error", await self.ask("process/start", processId="p1", argv=["true"], cwd=self.uri(), env={},
                                              tty=False, pipeStdin=False, arg0=None))
        await asyncio.sleep(0.3)                    # (the executor's watch has seen it end too)
        self.assertEqual([r["payload"]["code"] for r in self.fake.rows if r["type"] == "executor.ran"], [4])
        self.assertEqual([r for r in self.fake.rows if r["type"] == "context_stream"], [],
                         "Codex follows its processes to their end: its agent told nothing of one's end")

    async def test_its_executor_replaced_by_one_at_another_folder(self):
        # (its task sent to another machine: the platform routes its next request to the new executor window)
        await self.ask("initialize", clientName="codex-environment", resumeSessionId=None)
        await self.ask("process/start", processId="p1", argv=["/bin/bash", "-lc", "pwd"], cwd=self.uri(), env={},
                       tty=False, pipeStdin=False, arg0=None)
        await self.until("process/closed", "p1")
        inst, other = self.another_window()
        self.serving = inst
        started = await self.ask("process/start", processId="p2", argv=["/bin/bash", "-lc", "pwd"], cwd=self.uri(),
                                 env={}, tty=False, pipeStdin=False, arg0=None)
        self.assertIn("result", started, started)
        await self.until("process/closed", "p2")
        out = {n["params"]["processId"]: base64.b64decode(n["params"]["chunk"]) for n in self.notes
               if n.get("method") == "process/output"}
        self.assertEqual(out, {"p1": (self.folder + "\n").encode(), "p2": (other + "\n").encode()})
        data = base64.b64encode(b"there\n").decode()
        await self.ask("fs/writeFile", path=self.uri("w.txt"), dataBase64=data, sandbox=None)
        self.assertEqual(content(os.path.join(other, "w.txt"), True), b"there\n")
        self.assertFalse(os.path.exists(self.path("w.txt")))
        self.assertEqual(self.asked.count("stat"), 2)                # learned at its first request, and again once

    async def test_where_its_executor_s_folder_is_not_codex_s_own(self):
        # (an executor on another machine: Codex started in a folder of the home that is not there)
        mine = os.path.join(self.tmp, "on-the-home", "w")
        self.machine.cwd = mine
        init = (await self.ask("initialize", clientName="codex-environment", resumeSessionId=None))["result"]
        self.assertEqual(init["environmentInfo"]["cwd"], "file://" + self.folder)
        data = base64.b64encode(b"two\n").decode()
        await self.ask("fs/writeFile", path="file://" + os.path.join(mine, "b.txt"), dataBase64=data, sandbox=None)
        self.assertEqual(content(self.path("b.txt"), True), b"two\n")
        self.assertFalse(os.path.exists(mine))
        await self.ask("process/start", processId="p2", argv=["/bin/bash", "-lc", "pwd; cat b.txt"],
                       cwd="file://" + mine, env={}, tty=False, pipeStdin=False, arg0=None)
        await self.until("process/closed", "p2")
        out = b"".join(base64.b64decode(n["params"]["chunk"]) for n in self.notes
                       if n.get("method") == "process/output" and n["params"]["processId"] == "p2")
        self.assertEqual(out, (self.folder + "\ntwo\n").encode())

    async def test_a_command_s_output_read_again_after_its_machine_s_link_is_back(self):
        real, cuts = self.server.executor, []

        class Cut:                                     # one `output` of its pump cut off with the link
            async def call(self, tool, args):
                if tool == "output" and not cuts:
                    cuts.append(args)
                    raise ExecutorError("executor: the other side ended")
                return await real.call(tool, args)
        self.server.executor = Cut()
        await self.ws.close()                          # (a connection of its own, through Cut)
        self.ws = await self.client.ws_connect(f"/x/{AGENT}/exec")
        with mock.patch.object(executors, "LOST_PAUSE", 0.05):
            await self.ask("process/start", processId="p3", argv=["/bin/bash", "-lc", "sleep 0.3; echo kept"],
                           cwd=self.uri(), env={}, tty=False, pipeStdin=False, arg0=None)
            exited = await self.until("process/exited", "p3")
        self.assertEqual(len(cuts), 1)
        self.assertEqual(exited["params"]["exitCode"], 0)
        out = b"".join(base64.b64decode(n["params"]["chunk"]) for n in self.notes
                       if n.get("method") == "process/output" and n["params"]["processId"] == "p3")
        self.assertEqual(out, b"kept\n")

    async def test_input_written_and_a_process_terminated(self):
        await self.ask("process/start", processId="cat", argv=["cat"], cwd=self.uri(), env={}, tty=False,
                       pipeStdin=True, arg0=None)
        wrote = await self.ask("process/write", processId="cat", chunk=base64.b64encode(b"ping\n").decode(), writeId="w1")
        self.assertEqual(wrote["result"], {"status": "accepted"})
        deadline = time.time() + WAIT
        while time.time() < deadline and not any(n.get("method") == "process/output" for n in self.notes):
            try:
                self.notes.append(json.loads((await asyncio.wait_for(self.ws.receive(), 2)).data))
            except asyncio.TimeoutError:
                pass
        self.assertEqual(base64.b64decode(self.notes[0]["params"]["chunk"]), b"ping\n")
        self.assertEqual((await self.ask("process/terminate", processId="cat"))["result"], {"running": True})
        await self.until("process/exited", "cat")
        self.assertEqual((await self.ask("process/write", processId="nope", chunk="", writeId="w"))["result"],
                         {"status": "unknownProcess"})

    async def codex_s_requests(self):
        """The fs requests Codex 0.169.1 sent at the start of a short session that read and wrote a file, as its own
        exec-server saw them (step 23.0's trace), in this folder: its walk up the tree for `.git` four times, its
        skills and AGENTS.md, b.txt before and after its write -> each answer, as Codex gets it, in order."""
        ups, folder = [], self.folder
        while os.path.dirname(folder) != folder:
            folder = os.path.dirname(folder)
            ups.append(folder)
        walk = lambda: [("fs/getMetadata", {"path": self.uri(".git")})] + [
            ("fs/getMetadata", {"path": "file://" + os.path.join(up, ".git")}) for up in ups]
        skills = ("fs/getMetadata", {"path": self.uri(".agents", "skills")})
        b = ("fs/getMetadata", {"path": self.uri("b.txt")})
        write = ("fs/writeFile", {"path": self.uri("b.txt"), "dataBase64": base64.b64encode(b"one\n").decode()})
        asked = [*walk(), skills, ("fs/getMetadata", {"path": self.uri("AGENTS.override.md")}),
                 ("fs/getMetadata", {"path": self.uri("AGENTS.md")}), *walk(), skills, *walk(), skills, *walk(), b,
                 write, b]
        out = []
        for method, params in asked:
            got = await self.ask(method, **params, sandbox=None)
            out.append(got.get("result", {"error": got.get("error", {}).get("code")}))
        return out

    async def test_codex_s_walk_up_the_tree_is_asked_of_the_executor_once(self):
        """Codex looks up every folder above for `.git` around each command: each one an app call, recorded. Asked of
        the executor in one `stat` of every folder above, and answered from that for the rest of the walk, Codex gets
        the same answers."""
        os.makedirs(self.path(".git"))
        with mock.patch.object(codex_machine, "BURST", -1.0), mock.patch.object(codex_machine, "MOST_UP", 0):
            before_answers = await self.codex_s_requests()            # each asked alone: as before
        before = self.asked.count("stat")
        os.remove(self.path("b.txt"))
        await self.ws.close()
        self.ws = await self.client.ws_connect(f"/x/{AGENT}/exec")   # a connection of its own: nothing known
        self.asked.clear()
        after_answers = await self.codex_s_requests()
        after = self.asked.count("stat")
        self.assertEqual([{k: v for k, v in a.items() if k not in ("createdAtMs", "modifiedAtMs")}
                          for a in after_answers],
                         [{k: v for k, v in a.items() if k not in ("createdAtMs", "modifiedAtMs")}
                          for a in before_answers])
        self.assertEqual(before, len(before_answers))     # a stat a request but the write, and the folder learned
        self.assertLessEqual(after, 8)
        print(f"\nCodex 0.169.1's start-up fs requests: stat calls {before} -> {after}", file=sys.stderr)

    async def test_what_it_knows_is_forgotten_as_it_writes_or_runs_a_command_and_after_a_moment(self):
        missing = (await self.ask("fs/getMetadata", path=self.uri("n.txt"), sandbox=None))["error"]["code"]
        with open(self.path("n.txt"), "w") as fh:                         # made behind its back: known missing
            fh.write("x")
        self.assertEqual((missing, (await self.ask("fs/getMetadata", path=self.uri("n.txt"), sandbox=None))
                          .get("error", {}).get("code")), (-32004, -32004))
        await self.ask("process/start", processId="p1", argv=["true"], cwd=self.uri(), env={}, tty=False,
                       pipeStdin=False, arg0=None)                        # a command: forgotten
        self.assertTrue((await self.ask("fs/getMetadata", path=self.uri("n.txt"), sandbox=None))["result"]["isFile"])
        os.remove(self.path("n.txt"))
        with mock.patch.object(codex_machine, "BURST", 0.0):              # a moment later: asked again
            await asyncio.sleep(0.01)
            self.assertEqual((await self.ask("fs/getMetadata", path=self.uri("n.txt"), sandbox=None))["error"]["code"],
                             -32004)

    async def test_an_executor_of_before_paths_is_asked_one_path(self):
        old = self.server.executor

        class Before:
            async def call(self, tool, args):
                if tool == "stat" and "paths" in args:
                    raise ExecutorError("path: a path, please")
                return await old.call(tool, args)
        self.server.executor = Before()
        await self.ws.close()
        self.ws = await self.client.ws_connect(f"/x/{AGENT}/exec")
        meta = (await self.ask("fs/getMetadata", path=self.uri(), sandbox=None))["result"]
        self.assertTrue(meta["isDirectory"])
        self.assertEqual((await self.ask("fs/getMetadata", path=self.uri(".git"), sandbox=None))["error"]["code"],
                         -32004)

    async def test_files_through_the_executor(self):
        data = base64.b64encode(b"one\n").decode()
        self.assertEqual((await self.ask("fs/writeFile", path=self.uri("b.txt"), dataBase64=data, sandbox=None))
                         ["result"], {})
        self.assertEqual((await self.ask("fs/readFile", path=self.uri("b.txt"), sandbox=None))["result"],
                         {"dataBase64": data})
        meta = (await self.ask("fs/getMetadata", path=self.uri("b.txt"), sandbox=None))["result"]
        self.assertEqual((meta["isFile"], meta["isDirectory"], meta["size"]), (True, False, 4))
        self.assertEqual((await self.ask("fs/getMetadata", path=self.uri(".git"), sandbox=None))["error"]["code"],
                         -32004)
        self.assertEqual((await self.ask("fs/getMetadata", path="file:///.git", sandbox=None))["error"]["code"],
                         -32004)                                       # outside its folders: nothing there
        self.assertEqual((await self.ask("fs/readFile", path=self.uri("AGENTS.md"), sandbox=None))["error"]["code"],
                         -32004)
        await self.ask("fs/createDirectory", path=self.uri("d", "e"), recursive=True, sandbox=None)
        entries = (await self.ask("fs/readDirectory", path=self.uri(), sandbox=None))["result"]["entries"]
        self.assertEqual(sorted((e["fileName"], e["isDirectory"]) for e in entries), [("b.txt", False), ("d", True)])
        await self.ask("fs/copy", sourcePath=self.uri("b.txt"), destinationPath=self.uri("c.txt"), recursive=False,
                       sandbox=None)
        self.assertEqual(content(self.path("c.txt"), True), b"one\n")
        self.assertEqual((await self.ask("fs/remove", path=self.uri("d"), recursive=True, force=False,
                                         sandbox=None))["result"], {})
        self.assertEqual((await self.ask("fs/remove", path=self.uri("gone"), recursive=False, force=True,
                                         sandbox=None))["result"], {})
        canon = (await self.ask("fs/canonicalize", path=self.uri("b.txt"), sandbox=None))["result"]["path"]
        self.assertEqual(canon, self.uri("b.txt"))
        opened = await self.ask("fs/open", handleId="h1", path=self.uri("b.txt"), mode="read", sandbox=None)
        self.assertEqual(opened["result"], {"handleId": "h1"})
        block = (await self.ask("fs/readBlock", handleId="h1", offset=1, len=2))["result"]
        self.assertEqual((base64.b64decode(block["chunk"]), block["eof"]), (b"ne", False))
        config = (await self.ask("environmentConfig/read", cwd=self.uri(), configPaths=[["mcp_servers"]],
                                 requirementsPaths=[]))["result"]
        self.assertEqual(config["config"], {"layers": [], "cloudInsertionIndex": 0})
        self.assertEqual((await self.ask("fs/walk", path=self.uri(), options={}))["error"]["code"], -32601)

    async def test_its_commands_and_writes_refused_where_galaxia_exec_alone_its_own_reads_served(self):
        """The machine's own_tools false (`[agents] machine_tools = "galaxia_exec"`: DESIGN.md, "Step 33", 33.5):
        exec_command's process/start and apply_patch's writes refused in words that send its model to galaxia_exec
        (TURNED_OFF), nothing run or written; Codex's own reads -- AGENTS.md, .git, skills, its environment -- served."""
        self.machine.own_tools = False
        self.machine.exec_name = "tools.mcp__ag_apps__galaxia_exec"            # (its code mode's name for it)
        with open(self.path("a.txt"), "w", encoding="utf-8") as fh:
            fh.write("one\n")
        started = await self.ask("process/start", processId="p1", argv=["/bin/bash", "-lc", "touch ran"],
                                 cwd=self.uri(), env={}, tty=False, pipeStdin=False, arg0=None)
        words = {m: w.format(exec="tools.mcp__ag_apps__galaxia_exec", obj="galaxia")   # (a run launched before the
                 for m, w in codex_machine.TURNED_OFF.items()}                           # rename: its names, galaxia)
        self.assertEqual(started["error"], {"code": -32600, "message": words["process/start"]})
        self.assertIn("tools.mcp__ag_apps__galaxia_exec({code: \"print(galaxia.machine.run(", words["process/start"])
        self.assertIn("Do not call exec_command again", started["error"]["message"])
        data = base64.b64encode(b"two\n").decode()
        for method, params in (("fs/writeFile", {"path": self.uri("a.txt"), "dataBase64": data}),
                               ("fs/createDirectory", {"path": self.uri("d"), "recursive": True}),
                               ("fs/remove", {"path": self.uri("a.txt"), "recursive": False, "force": True}),
                               ("fs/copy", {"sourcePath": self.uri("a.txt"), "destinationPath": self.uri("b.txt"),
                                            "recursive": False})):
            got = await self.ask(method, sandbox=None, **params)
            self.assertEqual(got.get("error", {}).get("message"), words[method], method)
        self.assertIn("Do not call apply_patch again", words["fs/writeFile"])
        # a run launched since the rename to Lighthouse: refused in the names it was told, lighthouse_exec, lighthouse.*
        self.machine.exec_name = "tools.mcp__ag_apps__lighthouse_exec"
        now = await self.ask("process/start", processId="p2", argv=["/bin/bash", "-lc", "touch ran"],
                             cwd=self.uri(), env={}, tty=False, pipeStdin=False, arg0=None)
        self.assertIn("tools.mcp__ag_apps__lighthouse_exec({code: \"print(lighthouse.machine.run(",
                      now["error"]["message"])
        self.machine.mcp_tools = True
        started = await self.ask("process/start", processId="mcp-p1", argv=["touch", "ran"], cwd=self.uri())
        self.assertIn("Use `executor_run` on the ag-apps MCP server", started["error"]["message"])
        wrote = await self.ask("fs/writeFile", path=self.uri("a.txt"), dataBase64=data, sandbox=None)
        self.assertIn("Use `executor_edit` or `executor_write`", wrote["error"]["message"])
        await asyncio.sleep(0.3)
        self.assertEqual(sorted(os.listdir(self.folder)), ["a.txt"])                 # nothing run, written or made
        self.assertEqual(content(self.path("a.txt"), True), b"one\n")
        self.assertEqual([r for r in self.fake.rows if r["type"] == "executor.ran"], [])
        # its own reads, as before
        self.assertEqual((await self.ask("fs/readFile", path=self.uri("a.txt"), sandbox=None))["result"],
                         {"dataBase64": base64.b64encode(b"one\n").decode()})
        meta = (await self.ask("fs/getMetadata", path=self.uri("a.txt"), sandbox=None))["result"]
        self.assertEqual((meta["isFile"], meta["size"]), (True, 4))
        entries = (await self.ask("fs/readDirectory", path=self.uri(), sandbox=None))["result"]["entries"]
        self.assertEqual([e["fileName"] for e in entries], ["a.txt"])
        self.assertIn("result", await self.ask("environmentConfig/read", cwd=self.uri(), configPaths=[],
                                               requirementsPaths=[]))
        self.machine.own_tools = True                                            # "harness": served again
        self.assertIn("result", await self.ask("process/start", processId="p2", argv=["true"], cwd=self.uri(), env={},
                                               tty=False, pipeStdin=False, arg0=None))


class RelayRoutesTest(Supervised):
    """The relay's /x/<agent>/ routes, for the agent a launch registered, the executor reached through an MCP endpoint
    as the platform's gateway serves one (executor.py's Executor)."""

    async def asyncSetUp(self):
        fake, inst = self.fake, self.inst

        async def gateway(request):
            msg = await request.json()
            name = msg["params"]["name"]
            self.assertTrue(name.startswith("executor_"))
            got = await asyncio.to_thread(served, fake, inst, name[len("executor_"):], msg["params"]["arguments"])
            return web.json_response({"jsonrpc": "2.0", "id": msg["id"], "result": got})
        gw = web.Application()
        gw.router.add_post(f"/mcp/{AGENT}", gateway)
        self.gateway = TestServer(gw)
        await self.gateway.start_server()
        self.relay_home = tempfile.mkdtemp(prefix="gx-mt-home-")
        self.addCleanup(shutil.rmtree, self.relay_home, True)
        from galaxia.agents.execution.model_calls.relay import make_app      # the relay itself, given the routes
        app = make_app("http://127.0.0.1:9", lambda request: None,
                       routes=[lambda a: machines.add_routes(a, self.relay_home)])
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        await self.gateway.close()

    def register(self, harness):
        m = Machine(agent=AGENT, url=str(self.gateway.make_url(f"/mcp/{AGENT}")), prefix="executor_", cwd=self.folder,
                    harness=harness, version="2.1.336")
        executors.register(self.relay_home, m)
        return m

    async def test_an_agent_the_relay_was_not_told_of_is_not_found(self):
        got = await self.client.post("/x/nobody/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(got.status, 404)
        self.register("claude")
        got = await self.client.get(f"/x/{AGENT}/exec")              # Claude Code's is an MCP route, not exec
        self.assertEqual(got.status, 404)

    async def test_claude_code_s_stand_ins_through_the_relay_and_the_gateway(self):
        self.register("claude")
        post = lambda m: self.client.post(f"/x/{AGENT}/mcp", json=m)    # noqa: E731
        init = await (await post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})).json()
        self.assertEqual(init["result"]["serverInfo"]["name"], "machine")
        self.assertEqual((await post({"jsonrpc": "2.0", "method": "notifications/initialized"})).status, 202)
        call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "Bash", "arguments": {"command": "echo $((6*7)) > n.txt && cat n.txt"},
                           "_meta": {"claudecode/toolUseId": "toolu_9"}}}
        got = await (await post(call)).json()
        self.assertEqual(got["result"], {"content": [{"type": "text", "text": "42"}], "isError": False})
        read = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "Read", "arguments": {"file_path": self.path("n.txt")}}}
        got = await (await post(read)).json()
        self.assertEqual(got["result"]["content"][0]["text"], "1\t42\n2\t")
        touched = [r["payload"] for r in self.fake.rows if r["type"] == "file_touched"]
        self.assertTrue(any(t["path"] == self.path("n.txt") and t["how"] == "read" for t in touched), touched)

    def wrapped(self, command, cwd_file):
        """`command` in Claude Code's script around a ! command (2.1.336's, its middle cut short), as
        CLAUDE_CODE_SHELL_PREFIX is given it: the command quoted only where it needs to be, as shlex.quote does (seen:
        `eval pwd`, `eval 'echo "it'"'"'s here" && hostname'`)."""
        quoted = shlex.quote(command)
        return (f"source '{self.tmp}/no-snapshot.sh' 2>/dev/null || true && {{ \\builtin shopt -u extglob || "
                f"\\builtin setopt NO_EXTENDED_GLOB; }} >/dev/null 2>&1 || true && eval {quoted} < /dev/null && "
                f"pwd -P >| {cwd_file}")

    async def bang(self, script, cwd, *, prefix=True, kill_after=None, env=None):
        """Claude Code's way of running a ! command with CLAUDE_CODE_SHELL_PREFIX set (bang_prefix.sh, its one
        argument), `cwd` its folder -> (exit code, stdout, stderr)."""
        argv = [claude_machine.BANG_PREFIX, script] if prefix else [sys.executable, os.path.join(
            os.path.dirname(claude_machine.BANG_PREFIX), "bang.py"), script]
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "SHELL": "/bin/sh",
                 "GALAXIA_BANG_PYTHON": sys.executable,
                 "GALAXIA_BANG_URL": str(self.client.make_url(f"/x/{AGENT}/shell")), **(env or {})})
        if kill_after is not None:
            await asyncio.sleep(kill_after)
            proc.terminate()
        out, err = await asyncio.wait_for(proc.communicate(), WAIT)
        return proc.returncode, out.decode(), err.decode()

    async def test_a_command_typed_with_bang_runs_by_the_executor_as_claude_code_s_shell_would(self):
        """Claude Code runs a ! command itself, through CLAUDE_CODE_SHELL_PREFIX: bang_prefix.sh sends it to the
        relay's /x/<agent>/shell, run by the executor -- its output, its code; the command as typed in its records."""
        self.register("claude")
        cwd_file = os.path.join(self.tmp, "claude-ab12-cwd")
        code, out, err = await self.bang(self.wrapped("echo \"it's\" $((6*7)); echo to-err >&2; exit 3", cwd_file),
                                         self.folder)
        self.assertEqual((code, out), (3, "it's 42\nto-err\n"), err)  # (the executor keeps one stream)
        ran = [r["payload"] for r in self.fake.rows if r["type"] == "executor.ran"]
        self.assertEqual(ran[-1]["command"], "echo \"it's\" $((6*7)); echo to-err >&2; exit 3")
        code, out, err = await self.bang(self.wrapped("pwd", cwd_file), self.folder)   # (a word: not quoted)
        self.assertEqual((code, out), (0, self.folder + "\n"), err)
        told = [r for r in self.fake.rows if r["type"] == "context_stream"]
        self.assertEqual(told, [])                                   # (followed: the agent is told nothing)

    async def test_its_folder_is_the_executor_s_and_where_it_ended_comes_back_as_claude_code_s(self):
        """An executor at another folder (another machine's): Claude Code's folder is the same folder there; a cd
        comes back as Claude Code's own path, written where Claude Code reads it."""
        mine = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-mine-"))
        self.addCleanup(shutil.rmtree, mine, True)
        os.makedirs(os.path.join(mine, "sub"))
        os.makedirs(self.path("sub"))
        m = Machine(agent=AGENT, url=str(self.gateway.make_url(f"/mcp/{AGENT}")), prefix="executor_", cwd=mine,
                    harness="claude", version="2.1.336")
        executors.register(self.relay_home, m)
        cwd_file = os.path.join(self.tmp, "claude-cd12-cwd")
        code, out, err = await self.bang(self.wrapped("pwd && cd sub", cwd_file), os.path.join(mine))
        self.assertEqual((code, out.strip()), (0, self.folder), err)  # it ran in the executor's folder
        self.assertEqual(content(cwd_file).strip(), os.path.join(mine, "sub"))  # and ended in Claude Code's sub

    async def test_a_hang_up_stops_it_there(self):
        self.register("claude")
        marker = self.path("finished")
        code, _, _ = await self.bang(self.wrapped(f"sleep 4; touch {marker}", os.path.join(self.tmp, "c-cwd")),
                                     self.folder, kill_after=1.5)
        self.assertEqual(code, 143)                                  # (SIGTERM, as Esc's)
        await asyncio.sleep(4.5)
        self.assertFalse(os.path.exists(marker))

    async def test_anything_else_runs_here_as_claude_code_runs_it_and_no_executor_runs_nothing(self):
        """A hook (not a ! command's script) runs here with /bin/sh -c, as Claude Code runs it without a prefix; a !
        command with no executor's address does not run."""
        hook_out = os.path.join(self.tmp, "hook")
        code, _, _ = await self.bang(f"echo hook-ran > {hook_out}", self.tmp)
        self.assertEqual((code, content(hook_out)), (0, "hook-ran\n"))
        code, _, err = await self.bang(self.wrapped("echo never", os.path.join(self.tmp, "c")), self.folder,
                                       prefix=False, env={"GALAXIA_BANG_URL": ""})
        self.assertEqual(code, 1)
        self.assertIn("did not run", err)

    async def test_codex_s_exec_server_through_the_relay(self):
        self.register("codex")
        ws = await self.client.ws_connect(f"/x/{AGENT}/exec")
        await ws.send_str(json.dumps({"id": 1, "method": "initialize", "params": {"clientName": "t"}}))
        got = json.loads((await asyncio.wait_for(ws.receive(), WAIT)).data)
        self.assertEqual(got["result"]["environmentInfo"]["cwd"], "file://" + self.folder)
        await ws.send_str(json.dumps({"id": 2, "method": "fs/getMetadata",
                                      "params": {"path": "file://" + self.folder, "sandbox": None}}))
        got = json.loads((await asyncio.wait_for(ws.receive(), WAIT)).data)
        self.assertTrue(got["result"]["isDirectory"])
        await ws.close()

    async def test_the_executor_s_refusal_is_its_error(self):
        e = Executor(str(self.gateway.make_url(f"/mcp/{AGENT}")), "executor_")
        try:
            with self.assertRaises(ExecutorError) as said:
                await e.call("remove", {"path": self.folder, "recursive": True})
            self.assertIn("one of this executor's own folders", str(said.exception))
            self.assertTrue((await e.call("stat", {"path": self.folder}))["exists"])
        finally:
            await e.close()


class LaunchTest(unittest.TestCase):
    """What a launch is given where an agent has an executor."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="gx-mt-launch-")
        self.addCleanup(shutil.rmtree, self.home, True)

    def agent(self, harness):
        return Agent.from_session({"session_id": AGENT, "gatherer": "g", "harness": harness, "cwd": "/w"})

    def test_machine_of_what_an_agent_is_given(self):
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)],
                              executor=Given(server="ag-apps", prefix="executor_"))
        m = launch.machine_of(given, self.agent("claude"))
        self.assertEqual((m.agent, m.url, m.prefix, m.cwd, m.harness),
                         (AGENT, "http://127.0.0.1:47390/mcp/" + AGENT, "executor_", "/w", "claude"))
        self.assertEqual(m.env["GALAXIA_AGENT"], AGENT)
        self.assertIsNone(launch.machine_of(Contributions(tools=given.tools), self.agent("claude")))
        self.assertIsNone(launch.machine_of(Contributions(executor=given.executor), self.agent("claude")))

    def test_registered_for_the_relay_as_launched(self):
        m = Machine(agent=AGENT, url="http://x/mcp", prefix="executor_", cwd="/w", harness="codex", env={"A": "1"})
        executors.register(self.home, m)
        self.assertEqual(executors.registered(self.home, AGENT), m)
        self.assertIsNone(executors.registered(self.home, "other"))
        self.assertEqual(executors.route("http://127.0.0.1:47391", AGENT, "exec"), f"ws://127.0.0.1:47391/x/{AGENT}/exec")
        with self.assertRaises(ValueError):
            executors.register(self.home, Machine(agent="../x", url="", prefix="", cwd=""))

    def test_claude_code_started_without_its_machine_tools_and_with_stand_ins(self):
        h = registry.harness("claude")
        run = launching.Run(["--session-id", AGENT, "--", "hi"], ["claude"], {}, "g", "/w",
                            machine=Machine(agent=AGENT, url="u", prefix="executor_", cwd="/w"))
        url = executors.route("http://127.0.0.1:47392", AGENT, h.machine_route)
        with mock.patch.object(claude_machine, "installed_version", return_value="2.1.336"):
            args, env, notes = h.machine_launch(run, "http://127.0.0.1:47392")
        tools = args[args.index("--tools") + 1].split(",")
        for own in ("Bash", "Read", "Edit", "Write", "NotebookEdit", "Monitor", "TaskStop", "EnterWorktree"):
            self.assertNotIn(own, tools)
        for kept in ("Agent", "Skill", "ToolSearch", "WebFetch", "WebSearch", "AskUserQuestion", "ExitPlanMode"):
            self.assertIn(kept, tools)
        server = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["machine"]
        self.assertEqual((server["type"], server["url"], server["alwaysLoad"]), ("http", url, True))
        self.assertFalse(any(a.startswith("--allowedTools") for a in args))     # each call its own check's
        self.assertEqual(run.machine.version, "2.1.336")
        self.assertEqual(env, {"CLAUDE_CODE_SHELL_PREFIX": claude_machine.BANG_PREFIX,
                               "GALAXIA_BANG_PYTHON": sys.executable,
                               "GALAXIA_BANG_URL": f"http://127.0.0.1:47392/x/{AGENT}/shell"})
        self.assertTrue(os.access(claude_machine.BANG_PREFIX, os.X_OK))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SHELL_PREFIX": "/my/logger.sh --x"}), \
                mock.patch.object(claude_machine, "installed_version", return_value="2.1.336"):
            _, env, _ = h.machine_launch(run, "http://127.0.0.1:47392")
        self.assertEqual(env["GALAXIA_BANG_NEXT"], "/my/logger.sh --x")            # the user's own, for the rest
        from galaxia.agents.execution.harnesses.claude.launcher import before_prompt
        self.assertEqual(before_prompt(["--session-id", AGENT, "--", "hi"], ["--x"]),
                         ["--session-id", AGENT, "--x", "--", "hi"])
        with mock.patch.object(claude_machine, "installed_version", return_value="9.9.9"):
            _, _, notes = h.machine_launch(run, "http://127.0.0.1:47392")
        self.assertTrue(any("9.9.9" in n and "2.1.336" in n for n in notes), notes)

    def test_codex_pointed_at_the_relay_s_exec_server(self):
        h = registry.harness("codex")
        run = launching.Run(["exec", "-"], ["codex"], {}, "g", "/w",
                            machine=Machine(agent=AGENT, url="u", prefix="executor_", cwd="/w"))
        with mock.patch.object(codex_machine, "codex_version", return_value="0.169.1"):
            args, env, notes = h.machine_launch(run, "http://127.0.0.1:47393")
        self.assertEqual((args, env), ([], {"CODEX_EXEC_SERVER_URL": f"ws://127.0.0.1:47393/x/{AGENT}/exec"}))
        self.assertEqual(run.machine.version, "0.169.1")

    def configured(self, text):
        """The suite home's config.toml saying `text` for this test (as it was again after it: none, where it had
        none -- its folder made, where the runner's home has none yet)."""
        from galaxia.core import home as platform_home
        path = os.path.join(platform_home.HOME, "config.toml")
        os.makedirs(platform_home.HOME, exist_ok=True)
        before = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

        def back():
            if before is None:
                if os.path.exists(path):
                    os.remove(path)
            else:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(before)
        self.addCleanup(back)

    def test_machine_tools_setting_reached_through_galaxia_exec_alone_or_the_harness_s_own(self):
        """`[agents] machine_tools` (DESIGN.md, "Step 33", 33.5), read at each launch: "galaxia_exec" (the default)
        -- the harness's own machine tools not served (Machine's own_tools false) and the agent told so, galaxia_exec
        by the name its model calls it; "harness" -- as before. A harness that takes no MCP server (no galaxia_exec)
        keeps its own whatever it says; an agent given no executor has no machine to reach."""
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)],
                              executor=Given(server="ag-apps", prefix="executor_"))
        self.configured("")                                                  # nothing said: the default
        self.assertFalse(launch.machine_of(given, self.agent("claude")).own_tools)
        self.assertFalse(launch.machine_of(given, self.agent("codex")).own_tools)
        self.assertTrue(launch.own_machine_tools(given, self.agent("antigravity")))   # no MCP server, no galaxia_exec
        told = " ".join(launch.contributed_args(given, self.agent("claude")))
        self.assertIn(launch.MACHINE_TOLD.format(exec="lighthouse_exec"), told)       # (a launch of now's names)
        self.configured('[agents]\nmachine_tools = "galaxia_exec"\n')
        self.assertFalse(launch.machine_of(given, self.agent("codex")).own_tools)
        self.configured('[agents]\nmachine_tools = "lighthouse_exec"\n')            # (its name since the rename)
        self.assertFalse(launch.machine_of(given, self.agent("codex")).own_tools)
        self.configured('[agents]\nmachine_tools = "galaxia_exec"\n')
        codex_told = " ".join(launch.contributed_args(given, self.agent("codex")))
        self.assertIn(launch.MACHINE_TOLD.format(exec="tools.mcp__ag_apps__lighthouse_exec").replace('"', '\\"'),
                      codex_told.replace('"', '\\"'))
        self.assertNotIn("turned off here", " ".join(launch.contributed_args(Contributions(tools=given.tools),
                                                                              self.agent("claude"))))
        self.configured('[agents]\nmachine_tools = "harness"\n')
        self.assertTrue(launch.machine_of(given, self.agent("claude")).own_tools)
        self.assertNotIn("turned off here", " ".join(launch.contributed_args(given, self.agent("claude"))))
        self.configured('[agents]\nmachine_tools = "something else"\n')        # what is no value: the default
        self.assertFalse(launch.machine_of(given, self.agent("claude")).own_tools)
        m = launch.machine_of(given, self.agent("codex"))
        self.assertEqual(m.exec_name, "tools.mcp__ag_apps__lighthouse_exec")  # as its code mode calls it, its refusals'
        self.assertEqual(launch.machine_of(given, self.agent("claude")).exec_name, "lighthouse_exec")
        self.assertEqual(Machine.of(m.as_dict()), m)                            # registered for the relay as it is
        before = Machine.of({k: v for k, v in m.as_dict().items() if k not in ("own_tools", "exec_name")})  # (before)
        self.assertEqual((before.own_tools, before.exec_name), (True, "galaxia_exec"))

    def test_codex_uses_machine_mcp_and_direct_app_tools_unless_overridden(self):
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)],
                              executor=Given(server="ag-apps", prefix="executor_"),
                              skills={"galaxia-notes": "Use the notes app."})
        codex, claude = self.agent("codex"), self.agent("claude")
        self.configured("")
        self.assertIsNone(launch.app_skill_root(given, codex, headless=True))
        for mode, query in (("mcp", "machine"), ("harness", "direct")):
            with self.subTest(mode=mode):
                self.configured(f'[agents.machine_tools]\ndefault = "galaxia_exec"\ncodex = "{mode}"\n')
                machine = launch.machine_of(given, codex)
                self.assertEqual(machine.own_tools, mode == "harness")
                self.assertEqual(machine.mcp_tools, mode == "mcp")
                executor_url = given.tools[0].url
                self.assertEqual(machine.url, executor_url + "?app_tools=machine" if mode == "mcp" else executor_url)
                self.assertEqual(Machine.of(machine.as_dict()), machine)
                self.assertFalse(launch.machine_of(given, claude).own_tools)
                args = " ".join(launch.contributed_args(given, codex, skill_root="/legacy"))
                self.assertIn(f"?app_tools={query}", args)
                self.assertNotIn("app_skills", args)
                self.assertNotIn("galaxia_exec", args)
        self.configured("")
        args = " ".join(launch.contributed_args(Contributions(tools=given.tools), codex))
        self.assertIn("?app_tools=direct", args)
        self.assertNotIn("are disabled", args)
        self.configured('[agents.machine_tools]\ndefault = "harness"\ncodex = "galaxia_exec"\n')
        self.assertFalse(launch.machine_of(given, codex).own_tools)
        self.assertTrue(launch.machine_of(given, claude).own_tools)
        args = " ".join(launch.contributed_args(given, codex, skill_root="/legacy"))
        self.assertIn("?app_skills=notes", args)
        self.assertNotIn("app_tools=direct", args)

    def test_a_direct_launch_is_told_the_apps_words_on_demand_not_inline(self):
        """Codex's direct mode (no skills written): its own instructions are the task apps' words that have no skill --
        the rest are apps_help's to give, as the platform's instructions to it say -- never every app's whole words
        (~11k tokens a call); a platform that gave no skills (`skill_instructions` None): the whole words, as before."""
        full, short = "FULL: every task app's whole words", "SHORT: only what has no skill"
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)],
                              skills={"lighthouse-notes": "Use the notes app."}, instructions=full,
                              skill_instructions=short)
        codex = self.agent("codex")
        self.configured('[agents.machine_tools]\ndefault = "galaxia_exec"\ncodex = "harness"\n')
        args = " ".join(launch.contributed_args(given, codex))
        self.assertIn("?app_tools=direct", args)
        self.assertIn(short, args)
        self.assertNotIn(full, args)
        args = " ".join(launch.contributed_args(dataclasses.replace(given, skill_instructions=None), codex))
        self.assertIn(full, args)                                       # (no skills given: the whole words)
        self.configured('[agents.machine_tools]\ndefault = "galaxia_exec"\ncodex = "galaxia_exec"\n')
        self.assertIn(full, " ".join(launch.contributed_args(given, codex)))   # (programs, no skill root: as before)

    def test_local_app_skills_use_the_harness_s_launch_layout(self):
        text = "Use the notes app.\n"
        given = Contributions(tools=[ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)],
                              skills={"lighthouse-notes": text})
        claude, codex = self.agent("claude"), self.agent("codex")
        with mock.patch.object(launch.home, "HOME", self.home):
            plugin = launch.app_skill_root(given, claude, headless=False, mode="galaxia_exec")
            self.assertIsNotNone(plugin)
            self.assertEqual(launch.app_skill_root(given, claude, headless=True, mode="galaxia_exec"), plugin)
            self.assertIsNone(launch.app_skill_root(given, codex, headless=False, mode="galaxia_exec"))
            skills = launch.app_skill_root(given, codex, headless=True, mode="galaxia_exec")
            self.assertIsNotNone(skills)
        self.assertEqual(Path(plugin).parent / "skills", Path(skills))
        self.assertEqual((Path(plugin) / ".claude-plugin" / "plugin.json").read_text(), '{"name": "lighthouse"}\n')
        for directory in (Path(plugin) / "skills", Path(skills)):
            self.assertEqual((directory / "lighthouse-notes" / "SKILL.md").read_text(), text)
        claude_args = launch.contributed_args(given, claude, skill_root=plugin, mode="galaxia_exec")
        codex_args = launch.contributed_args(given, codex, skill_root=skills, mode="galaxia_exec")
        self.assertEqual(claude_args[:2], ["--plugin-dir", plugin])
        self.assertNotIn("--plugin-dir", codex_args)
        for args in (claude_args, codex_args):
            self.assertTrue(any("?app_skills=notes" in arg for arg in args))

    def test_native_keeps_the_harness_s_own_tools_for_an_executor_on_its_own_machine(self):
        """`[agents] machine_tools = "native"` (DESIGN.md, "Step 33", 33.6): an agent whose executor is on its own
        machine (the platform's word: Executor's same_machine) is launched as one given no executor -- its harness's
        original tools, no machine registered for the relay, nothing turned off -- and its ag-apps server is asked for
        programs with no galaxia.machine; one whose executor is elsewhere reaches it as where nothing is set."""
        server = ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)
        here = Contributions(tools=[server], executor=Given(server="ag-apps", prefix="executor_", same_machine=True))
        there = Contributions(tools=[server], executor=Given(server="ag-apps", prefix="executor_"))
        claude, codex = self.agent("claude"), self.agent("codex")
        self.assertFalse(there.executor.same_machine)                    # (a platform before 11.10 says nothing)
        self.configured('[agents]\nmachine_tools = "galaxia_exec"\n')       # said otherwise: the same machine changes nothing
        self.assertFalse(launch.native_machine(here, claude))
        self.assertFalse(launch.machine_of(here, claude).own_tools)
        for setting in ("", '[agents]\nmachine_tools = "native"\n', '[agents]\nmachine_tools = "something else"\n'):
            self.configured(setting)                                     # nothing said (the default), or said so
            for s in (claude, codex):
                with self.subTest(setting=setting, harness=s.harness):
                    self.assertTrue(launch.native_machine(here, s))
                    self.assertIsNone(launch.machine_of(here, s))
                    self.assertTrue(launch.own_machine_tools(here, s))
                    args = " ".join(launch.contributed_args(here, s))
                    self.assertIn("machine_tools=native", args)
                    self.assertNotIn("turned off here", args)
                    self.assertNotIn("app_tools=machine", args)
                    self.assertFalse(launch.native_machine(there, s))    # elsewhere: reached through its executor
                    self.assertFalse(launch.machine_of(there, s).own_tools)
                    self.assertNotIn("machine_tools=native", " ".join(launch.contributed_args(there, s)))
        self.assertIn(launch.NATIVE_TOLD.format(exec="lighthouse_exec"), " ".join(launch.contributed_args(here, claude)))
        self.assertIn("app_tools=direct", " ".join(launch.contributed_args(here, codex)))   # its apps' tools by name
        self.assertTrue(launch.machine_of(there, codex).mcp_tools)       # Codex's own default
        self.assertIn(launch.MACHINE_TOLD.format(exec="lighthouse_exec"), " ".join(launch.contributed_args(there, claude)))
        self.configured('[agents.machine_tools]\ndefault = "galaxia_exec"\nclaude = "native"\n')    # one harness's
        self.assertTrue(launch.native_machine(here, claude))
        self.assertFalse(launch.native_machine(here, codex))
        self.assertFalse(launch.machine_of(here, codex).own_tools)       # (the table's default: galaxia_exec alone)
        self.configured('[agents.machine_tools]\ndefault = "native"\ncodex = "galaxia_exec"\n')
        self.assertTrue(launch.native_machine(here, claude))
        self.assertFalse(launch.machine_of(here, codex).own_tools)

    def test_its_own_machine_tools_taken_away_only_where_it_has_an_executor(self):
        """However it was started -- the page's "+", a coordinator's, an actor's subagent, the agent service alone, a
        restart, a client's run -- an agent whose harness's own machine tools are taken away (galaxia_exec alone) has an
        executor its launch is given (`machine_of`), the one its exec-server or a program reaches: one given none (the
        agent service's start alone opens none) keeps its own, and is told nothing of galaxia_exec alone."""
        server = ToolServer("ag-apps", "http://127.0.0.1:47390/mcp/" + AGENT)
        givens = {"with an executor": Contributions(tools=[server], executor=Given(server="ag-apps", prefix="executor_")),
                  "none": Contributions(tools=[server]),
                  "its server not given": Contributions(executor=Given(server="ag-apps", prefix="executor_"))}
        for setting in ("", '[agents]\nmachine_tools = "harness"\n', '[agents]\nmachine_tools = "galaxia_exec"\n'):
            self.configured(setting)
            for name, given in givens.items():
                for harness in ("claude", "codex", "antigravity"):
                    with self.subTest(setting=setting, given=name, harness=harness):
                        s = self.agent(harness)
                        if not launch.own_machine_tools(given, s):
                            self.assertIsNotNone(launch.machine_of(given, s))
                            self.assertFalse(launch.machine_of(given, s).own_tools)
                        else:
                            self.assertEqual(launch.told_of_machine(given, s), "")
                        if name != "with an executor":
                            self.assertTrue(launch.own_machine_tools(given, s))   # no executor: its own tools kept

    def test_claude_code_started_with_no_stand_ins_where_galaxia_exec_alone(self):
        h = registry.harness("claude")
        run = launching.Run(["--session-id", AGENT, "--", "hi"], ["claude"], {}, "g", "/w",
                            machine=Machine(agent=AGENT, url="u", prefix="executor_", cwd="/w", own_tools=False))
        with mock.patch.object(claude_machine, "installed_version", return_value="2.1.336"):
            args, env, notes = h.machine_launch(run, "http://127.0.0.1:47392")
        tools = args[args.index("--tools") + 1].split(",")
        for own in ("Bash", "Read", "Edit", "Write", "NotebookEdit", "Grep", "Glob", "TaskStop", "EnterWorktree"):
            self.assertNotIn(own, tools)                                        # its own machine tools still away
        for kept in ("Agent", "Skill", "ToolSearch", "WebFetch", "WebSearch", "AskUserQuestion", "ExitPlanMode"):
            self.assertIn(kept, tools)
        self.assertNotIn("--mcp-config", args)                                  # no stand-ins
        self.assertNotIn("--allowedTools", args)
        self.assertEqual(env["GALAXIA_BANG_URL"], f"http://127.0.0.1:47392/x/{AGENT}/shell")   # ! still its executor's
        self.assertTrue(any("galaxia_exec alone" in n for n in notes), notes)

    def test_codex_s_version_asked_again_once_its_file_changes(self):
        # (`npm install -g` puts a new Codex in the old one's place: the same path, another file)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        codex = os.path.join(folder, "codex")

        def install(version, when):
            with open(codex, "w") as fh:
                fh.write(f"#!/bin/sh\necho 'codex-cli {version}'\n")
            os.chmod(codex, 0o755)
            os.utime(codex, (when, when))
        with mock.patch.dict(codex_machine._VERSIONS, clear=True):
            install("0.169.1", 1_000_000)
            self.assertEqual(codex_machine.codex_version([codex], {"PATH": "/usr/bin:/bin"}), "0.169.1")
            install("0.169.1", 1_000_000)                           # the same file: asked once
            with mock.patch.object(codex_machine.subprocess, "run", side_effect=AssertionError("asked again")):
                self.assertEqual(codex_machine.codex_version([codex], {"PATH": "/usr/bin:/bin"}), "0.169.1")
            install("0.174.0", 2_000_000)                           # updated in its place
            self.assertEqual(codex_machine.codex_version([codex], {"PATH": "/usr/bin:/bin"}), "0.174.0")

    def test_every_hook_server_is_given_the_routes(self):
        argv = relays.arguments("m:H", "http://up", 47394)
        self.assertEqual(argv[argv.index("--routes") + 1], "galaxia.agents.execution.model_calls.machines:add_routes")

    def test_a_harness_without_the_part_runs_its_own(self):
        for name in ("pi", "opencode"):
            h = registry.harness(name)
            self.assertIsNone(h.machine_route, name)
            self.assertIsNone(registry.get(name).machine, name)
        self.assertIsNotNone(registry.get("claude").machine)
        self.assertIsNotNone(registry.get("codex").machine)


class MemoryFoldersTest(unittest.TestCase):
    """Claude Code's automatic memory's folders, as it picks them (files.py's `memory_folders`): what its stand-ins
    serve on the home."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="gx-mt-mem-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = {"CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "config")}

    def memory(self, folder):
        return os.path.join(self.tmp, "config", "projects", claude_files._key(folder), "memory")

    def git(self, *args):
        quiet = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True,
                       capture_output=True, env=quiet)

    def test_keyed_by_its_main_checkout_and_by_its_own_folder(self):
        plain = os.path.join(self.tmp, "plain")
        os.makedirs(plain)
        self.assertEqual(claude_files.memory_folders(plain, self.env), [self.memory(plain)])
        repo, tree = os.path.join(self.tmp, "repo"), os.path.join(self.tmp, "tree")
        os.makedirs(os.path.join(repo, "sub"))
        self.git("init", "-q", repo)
        self.git("-C", repo, "commit", "-q", "--allow-empty", "-m", "first")
        self.git("-C", repo, "worktree", "add", "-q", tree)
        self.assertEqual(claude_files.memory_folders(repo, self.env), [self.memory(repo)])
        self.assertEqual(claude_files.memory_folders(os.path.join(repo, "sub"), self.env),
                         [self.memory(repo), self.memory(os.path.join(repo, "sub"))])
        self.assertEqual(claude_files.memory_folders(tree, self.env), [self.memory(repo), self.memory(tree)])

    def test_the_folder_its_settings_name_first(self):
        named = os.path.join(self.tmp, "notes")
        os.makedirs(self.env["CLAUDE_CONFIG_DIR"])
        with open(os.path.join(self.env["CLAUDE_CONFIG_DIR"], "settings.json"), "w") as fh:
            json.dump({"autoMemoryDirectory": named}, fh)
        plain = os.path.join(self.tmp, "plain")
        self.assertEqual(claude_files.memory_folders(plain, self.env), [named, self.memory(plain)])


if __name__ == "__main__":
    unittest.main()
