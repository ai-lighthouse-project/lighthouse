"""Chat's Files view (the agent layer's turn_files.py since step 36, which Chat's backend asks: AgentAPI's turn_files,
turn_file): a turn's files as ag's hook recorded what its calls did to them -- the lines read, the changes, whether it
checked them on disk -- and every call it made; what git did as calls ran (calls.py's `git`); and harness_kit's reading
of a shell command (shell.py), which the hook and ag's own reads of a call are made of. A file known only from a
command's output, with no record of the hook's, is not among a turn's files (step 36's gap)."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import chat_backend  # noqa: E402
from lighthouse.agents import log as agent_log
from lighthouse.agents.knowledge.history import parts as view_parts
from lighthouse.agents.knowledge.history import files, calls as readings  # noqa: E402
from lighthouse.utils.files import shell  # noqa: E402
from lighthouse.agents import db as store  # noqa: E402
from lighthouse.core import home as platform_home  # noqa: E402

words = lambda replies: [{k: v for k, v in r.items() if k != "after"} for r in replies]   # what they say, not where


class ShellReadsTest(unittest.TestCase):
    """What a shell command read, told from its output."""

    def test_reads_are_split_out_of_one_output(self):
        found, other = shell.shell_reads("sed -n 3,4p a.py; grep -n x b.py | head -3; sed -n 10,11p c.py",
                                         "L3\nL4\n5:x\n9:xx\nL10\nL11", "/w")
        self.assertEqual(found, [("/w/a.py", "lines", 3, ["L3", "L4"]), ("/w/b.py", "hit", 5, "x"),
                                 ("/w/b.py", "hit", 9, "xx"), ("/w/c.py", "lines", 10, ["L10", "L11"])])
        self.assertTrue(other)                                   # a search is not only reading

    def test_cd_sets_the_directory_and_a_command_of_unknown_size_is_split_from_the_back(self):
        found, other = shell.shell_reads("cd /r && git status --short; cat d.txt | head -2; sed -n 1,2p e.py",
                                         " M f\n?? g\nd1\nd2\ne1\ne2", "/w")
        self.assertEqual(found, [("/r/d.txt", "lines", 1, ["d1", "d2"]), ("/r/e.py", "lines", 1, ["e1", "e2"])])
        self.assertTrue(other)

    def test_a_read_between_two_of_unknown_size_is_not_guessed(self):
        found, _ = shell.shell_reads("ls; cat a.py; git log", "x\ny\nz", "/w")
        self.assertEqual(found, [("/w/a.py", "unsplit", None, [])])

    def test_numbered_and_recursive_searches(self):
        self.assertEqual(shell.shell_reads("cat -n a.py", "     7\tseven", "/w")[0], [("/w/a.py", "lines", 7, ["seven"])])
        self.assertEqual(shell.shell_reads("grep -rn foo src", "src/a.py:3:foo", "/w")[0], [("/w/src/a.py", "hit", 3, "foo")])
        only_reads = shell.shell_reads("sed -n 1p a.py", "one", "/w")
        self.assertEqual(only_reads, ([("/w/a.py", "lines", 1, ["one"])], False))

    def test_what_cannot_be_read_plainly_is_left_as_a_command(self):
        self.assertEqual(shell.shell_reads("cat $(ls)", "x", "/w"), ([], True))
        self.assertEqual(shell.shell_reads("python3 - <<'EOF'\nprint(1)\nEOF", "1", "/w"), ([], True))


class ShellChangesTest(unittest.TestCase):
    """What a shell command changed, read from the command."""

    def test_git_changing_a_checkout_s_files_is_told(self):
        for command in ("git pull -q origin main", "cd /r && git status; git merge origin/main 2>&1 | tail -2",
                        "git -C ../wt checkout -- a.py", "GIT_EDITOR=true git rebase --continue", "(cd /r && git stash pop)",
                        "git worktree add -b x ../x origin/main", "gh pr checkout 12"):
            self.assertTrue(shell.runs_git(command), command)
        for command in ("git status --short", "git log --oneline -5 > log.txt", "git commit -qm 'x'", "git diff | cat",
                        "echo git pull", "gh pr view 12", "cat > notes.md <<'EOF'\ngit pull\nEOF"):
            self.assertFalse(shell.runs_git(command), command)

    def test_the_work_trees_git_worktree_add_makes_are_told(self):
        self.assertEqual(shell.worktrees_added("cd /r && git worktree add -q -b x ../wt origin/main && cd ../wt && git log", "/w"),
                         ["/wt"])
        self.assertEqual(shell.worktrees_added("git -C /r worktree add --reason 'a b' -B y wt2; WT=/tmp/x; git worktree add $WT",
                                               "/w"), ["/r/wt2", "/tmp/x"])
        for command in ("git worktree list", "git worktree remove ../wt", "echo git worktree add x", "git worktree add $NOT_SET"):
            self.assertEqual(shell.worktrees_added(command, "/w"), [], command)

    def test_a_heredoc_or_echo_into_a_file_writes_it(self):
        self.assertEqual(shell.shell_changes("cat > n.txt <<'EOF'\nhello\nworld\nEOF", "/w"),
                         ([("/w/n.txt", "write", "hello\nworld")], True))
        self.assertEqual(shell.shell_changes("cd sub && cat >> log <<EOF\nmore\nEOF\necho done", "/w"),
                         ([("/w/sub/log", "append", "more")], True))
        self.assertEqual(shell.shell_changes("S=/tmp/x; echo 1 > $S/id", "/w"), ([("/tmp/x/id", "write", "1")], True))
        self.assertEqual(shell.shell_changes("ls 2>err.log >/dev/null", "/w"), ([], False))   # stderr, and nowhere

    def test_rm_mv_and_cp_are_a_command_s_own_changes(self):
        self.assertEqual(shell.shell_changes("rm -f a.txt b/c.txt && mv x.py y.py && cp t.json u.json out/", "/w"), ([
            ("/w/a.txt", "deleted", "rm"), ("/w/b/c.txt", "deleted", "rm"),
            ("/w/x.py", "deleted", "mv to /w/y.py"), ("/w/y.py", "changed", "mv from /w/x.py"),
            ("/w/out/t.json", "changed", "cp from /w/t.json"), ("/w/out/u.json", "changed", "cp from /w/u.json")], True))
        self.assertEqual(shell.shell_changes("mv $X done/", "/w"), ([], False))   # (a file not known: left out)

    def test_sed_in_place_changes_files_it_cannot_say_where(self):
        self.assertEqual(shell.shell_changes("sed -i 's/a/b/' x.py y.py && git diff", "/w"),
                         ([("/w/x.py", "changed", "sed -i s/a/b/"), ("/w/y.py", "changed", "sed -i s/a/b/")], False))

    def test_a_python_script_s_replacements_go_to_the_file_it_writes(self):
        script = """cd /r && python3 - <<'EOF'
p = "a/b.py"; s = open(p).read()
def sub(old, new):
    global s
    s = s.replace(old, new)
sub("x = 1", "x = 2")
for o, n in [("foo", "bar"), (\"\"\"two
lines\"\"\", "one")]:
    s = s.replace(o, n)
open(p, "w").write(s)
from pathlib import Path
Path("c.txt").write_text("hi")
EOF"""
        self.assertEqual(shell.shell_changes(script, "/w"), ([
            ("/r/a/b.py", "pairs", [("x = 1", "x = 2"), ("foo", "bar"), ("two\nlines", "one")]),
            ("/r/c.txt", "changed", "a Python script")], False))
        self.assertEqual(shell.python_changes("s = open('a').read().replace(x, 'y')\nopen('a', 'w').write(s)", "/w"),
                         [("/w/a", [])])                    # a replacement not made of constants: changed, lines unknown

    def test_a_shell_call_s_writes_are_read_from_no_directory(self):
        """A shell call's `writes` (calls.py's, a part's in every page of events): the files its command says it
        changes, each as it names them -- what tells Chat's backend a script that writes files, which only Python's
        reading of the script can tell."""
        def part(command, cwd=None, shape="shell"):
            return {"kind": "call", "view": {"shape": shape, "command": command, **({"cwd": cwd} if cwd else {})}}
        script = "python3 - <<'EOF'\np = 'a.py'\nopen(p, 'w').write(open(p).read().replace('x', 'y'))\nEOF"
        self.assertEqual(readings.writes(part(script)), ["a.py"])
        self.assertEqual(readings.writes(part("cd sub && cat > n <<'EOF'\nhi\nEOF\nsed -i s/a/b/ /abs/x *.py")),
                         ["/abs/x", "sub/*.py", "sub/n"])             # relative ones from where it ran; a pattern too
        self.assertEqual(readings.writes(part("echo 1 > out", cwd="/w")), ["/w/out"])
        self.assertEqual(readings.writes(part("python3 -c 'print(1)' | head; git diff")), [])
        self.assertEqual(readings.writes(part("x", shape="edit")), [])   # an edit's view names its own


class CallKindTest(unittest.TestCase):
    """What Chat's backend reads the kind of work a call does from (frontend/packages/turns/src/work.ts: its work.test.ts
    holds the kinds to these): each harness's rules' `action` and view's `shape` of its tools -- and for a shell
    command, its command and the part's `writes`."""

    @staticmethod
    def read(harness, name, inp=None):
        from lighthouse.agents.execution import harnesses
        if harness == "claude":
            item = {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": inp or {}}]}
        elif harness == "codex":
            item = {"type": "function_call", "call_id": "t", "name": name, "arguments": "{}"}
        else:
            item = {"role": "model", "parts": [{"functionCall": {"id": "t", "name": name, "args": inp or {}}}]}
        [p] = harnesses.get(harness).read_one(item)
        return p.tool.action, (p.tool.view or {}).get("shape")

    def test_each_tool_s_action_and_shape(self):
        self.assertEqual([self.read("claude", n) for n in ("Read", "Grep", "WebFetch", "Edit", "Agent", "Monitor",
                                                          "TodoWrite", "Artifact", "mcp__x__y")],
                         [("read", "read"), ("search", "search"), ("web", "web"), ("edit", "edit"),
                          ("delegate", "agent"), ("task", "other"), ("other", "todo"), ("publish", "other"),
                          ("other", "other")])
        self.assertEqual([self.read("codex", n) for n in ("apply_patch", "spawn_agent", "update_plan", "view_image",
                                                         "web_search")],
                         [("edit", "patch"), ("delegate", "agent"), ("other", "todo"), ("read", "read"), ("web", "web")])
        self.assertEqual([self.read("antigravity", n) for n in ("read_file", "edit_file", "invoke_subagent", "search_web")],
                         [("read", "read"), ("edit", "edit"), ("delegate", "agent"), ("web", "web")])
        self.assertEqual(self.read("antigravity", "run_command", {"CommandLine": "npm test"}), ("shell", "shell"))


def call(cid, name, inp):
    return ("tool_call", {"role": "assistant", "content": [{"type": "tool_use", "id": cid, "name": name, "input": inp}]})


def result(cid, text, error=False):
    return ("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": cid, "is_error": error, "content": text}]})


def said(text):
    return ("agent_message", {"role": "assistant", "content": [{"type": "text", "text": text}]})


def thought(text):
    return ("agent_reasoning", {"role": "assistant", "content": [{"type": "thinking", "thinking": text, "signature": "s"}]})


def asked(text):
    return ("user_message", {"role": "user", "content": [{"type": "text", "text": text}]})


def note(text, role="user"):
    """A note of Claude Code's own, stored as ag's Claude adaptor stores it: context."""
    return ("context", {"role": role, "content": [{"type": "text", "text": text}]})


# As codex 0.164 wrote it live: its code-mode script (`exec`), and what the call gave back
SCRIPT = ("const r = await tools.exec_command({cmd:\"printf 'one\\\\n' > notes.txt && printf 'two\\\\n' > notes.txt "
          "&& cat notes.txt\",max_output_tokens:1000});\ntext(r.output);\n")
SCRIPT_OUT = [{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"}, {"type": "input_text", "text": "two\n"}]


class FilesTest(unittest.TestCase):
    """A session of two turns, in a gatherer database of the test's own."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.saved = platform_home.point_at(self.tmp.name)   # Lighthouse's home; ag's its ag/
        self.addCleanup(platform_home.point_at, self.saved)
        os.makedirs(os.path.join(platform_home.HOME, "groups"))
        open(os.path.join(platform_home.HOME, "groups", "g.toml"), "w").close()
        self.db = os.path.join(platform_home.HOME, "log.db")
        conn = sqlite3.connect(self.db)
        conn.executescript("""CREATE TABLE event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
            CREATE TABLE events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
              payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel);
            CREATE UNIQUE INDEX events_id ON events (ifnull(p_channel, ''), event_id);""")
        conn.close()
        self.add(("model_call", {"kind": "turn", "harness": "claude"}))       # its hook recorded its call, and the harness
        self.add(
            asked("look at a.py"),
            thought("Read it first."), thought(""),
            call("r1", "Read", {"file_path": "/w/a.py"}), result("r1", "1\tdef f():\n2\t    return 1\n3\t\n4\tdef g():\n5\t    return 2"),
            said("It returns 1."),
            asked("change g"),
            call("b1", "Bash", {"command": "sed -n 4,5p a.py", "description": "Show g"}), result("b1", "def g():\n    return 2"),
            call("e1", "Edit", {"file_path": "/w/a.py", "old_string": "    return 2", "new_string": "    return 3\n    # three"}),
            result("e1", "The file /w/a.py has been updated successfully."),
            call("e2", "Edit", {"file_path": "/w/b.py", "old_string": "x = 1", "new_string": "x = 2"}), result("e2", "ok"),
            call("w1", "Write", {"file_path": "/w/new.py", "content": "print(1)\n"}), result("w1", "created"),
            call("t1", "Bash", {"command": "python3 -m unittest", "description": "Run the tests"}), result("t1", "FAILED", True),
            call("p1", "Bash", {"command": "python3 - <<'EOF'\np = 'a.py'\ns = open(p).read().replace('    # three', '    # 3')\n"
                                           "open(p, 'w').write(s)\nEOF", "description": "Shorten the comment"}), result("p1", ""),
            call("c1", "Bash", {"command": "cat > notes.md <<'EOF'\n# notes\nEOF", "description": "Write notes"}), result("c1", ""),
            call("i1", "Read", {"file_path": "/w/shot.png"}),
            ("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "i1", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}]}]}),
        )

    def add(self, *events, channel="c1", at="2026-10-24 08:00:00"):
        """Events of `channel`, after those there (written at `at`)."""
        conn = sqlite3.connect(self.db)
        for typ, payload in events:
            got = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (typ,)).fetchone()
            tid = got[0] if got else conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, '')", (typ,)).lastrowid
            eid = f"file_touched:{payload['call']}:{payload.get('how') or '-'}:{payload.get('path') or '-'}" \
                if typ == "file_touched" else None             # (a touch's id, as ag's hook makes it)
            conn.execute("INSERT INTO events (inserted_at, event_id, event_type_id, payload_json, tokens, p_channel) VALUES "
                         "(?, ?, ?, ?, 1, ?)", (at, eid, tid, json.dumps(payload), channel))
        conn.commit()
        conn.close()

    #: What ag's hook records of setUp's calls, as it records every call's since 2026-10-25: (call, path, how, checked,
    #: named, detail) -- the lines read, each change where the file says it is, a file made whole.
    HOOK = [("r1", "/w/a.py", "read", True, True, {"lines": [[1, ["def f():", "    return 1", "", "def g():", "    return 2"]]]}),
            ("b1", "/w/a.py", "read", True, True, {"lines": [[4, ["def g():", "    return 2"]]]}),
            ("e1", "/w/a.py", "modified", True, True, {"hunks": [{"at": 5, "old": ["    return 2"],
                                                                  "new": ["    return 3", "    # three"],
                                                                  "above": [[3, ""], [4, "def g():"]], "below": []}]}),
            ("e2", "/w/b.py", "modified", True, True, {"hunks": [{"at": 1, "old": ["x = 1"], "new": ["x = 2"],
                                                                  "above": [], "below": []}]}),
            ("w1", "/w/new.py", "created", True, True, {"lines": ["print(1)", ""]}),
            ("p1", "/w/a.py", "modified", True, True, {"hunks": [{"at": 6, "old": ["    # three"], "new": ["    # 3"],
                                                                  "above": [[5, "    return 3"]], "below": []}]}),
            ("c1", "/w/notes.md", "created", True, True, {"lines": ["# notes"]}),
            ("i1", "/w/shot.png", "read", True, True, {"image": True})]

    def hook(self):
        """setUp's calls as ag's hook recorded them (HOOK)."""
        self.add(*[("file_touched", {"call": c, "path": p, "how": h, "checked": k, "named": n, "detail": d})
                   for c, p, h, k, n, d in self.HOOK])

    def test_a_codex_script_is_the_calls_it_makes(self):
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), asked("make notes"),           # a codex thread
                 ("tool_call", {"type": "custom_tool_call", "call_id": "x1", "name": "exec", "input": SCRIPT}),
                 ("tool_output", {"type": "custom_tool_call_output", "call_id": "x1", "output": SCRIPT_OUT}), channel="cx")
        got = chat_backend.files("g", "cx", cwd="/w")
        self.add(asked("the same, run directly"),
                 ("tool_call", {"type": "function_call", "call_id": "f1", "name": "exec_command", "arguments": json.dumps(
                     {"cmd": "printf 'one\\n' > notes.txt && printf 'two\\n' > notes.txt && cat notes.txt"})}),
                 ("tool_output", {"type": "function_call_output", "call_id": "f1", "output": "two\n"}), channel="cx")
        direct = chat_backend.files("g", "cx", cwd="/w")
        (one,), (other,) = got["commands"], direct["commands"]                # read as its call would be on its own
        self.assertEqual({k: one[k] for k in ("text", "output")}, {k: other[k] for k in ("text", "output")})
        self.assertEqual(one["output"], "two\n")                          # what it printed, without codex's head
        part, = [p for p in view_parts.parts("tool_call", json.dumps({"type": "custom_tool_call", "call_id": "x1", "name": "exec",
                                                                "input": SCRIPT}), None, harness="codex") if p["kind"] == "call"]
        self.assertEqual([c["name"] for c in part["calls"]], ["exec_command"])  # the Chat view titles it by its call

    def test_a_codex_script_s_command_shows_its_output_as_it_printed_it(self):
        result = {"chunk_id": "7b868d", "wall_time_seconds": 0.39, "exit_code": 0, "original_token_count": 3,
                  "output": "two\n"}
        cat = 'const r = await tools.exec_command({cmd:"cat notes.txt"});\n'
        self.add(("model_call", {"kind": "turn", "harness": "codex"}), channel="cx")       # a codex thread

        def run(cid, script, printed):
            self.add(asked(f"read it ({cid})"),
                     ("tool_call", {"type": "custom_tool_call", "call_id": cid, "name": "exec", "input": script}),
                     ("tool_output", {"type": "custom_tool_call_output", "call_id": cid, "output": SCRIPT_OUT[:1] + [
                         {"type": "input_text", "text": t} for t in printed]}), channel="cx")
            return chat_backend.files("g", "cx", cwd="/w")["commands"]

        wrapped = run("j1", cat + "text(JSON.stringify(r));", [json.dumps(result, separators=(",", ":"))])
        whole = run("j2", cat + "text(r.output);\ntext(`exit_code=${r.exit_code}`);", ["two\n", "exit_code=0"])
        self.assertEqual([c["text"] for c in (wrapped[-1], whole[-1])], ["cat notes.txt"] * 2)      # the call it made
        self.assertEqual(wrapped[-1]["output"], json.dumps(result, separators=(",", ":")))       # what the script printed
        self.assertEqual(whole[-1]["output"], "two\n\nexit_code=0")

    def test_a_turn_s_parts_as_chat_draws_them(self):
        """The head (the latest commands whole, the others by their kind), a run of commands' lines, one command whole,
        the files alone -- each what the whole turn holds of it -- read once, until a newer row."""
        from lighthouse.agents.knowledge.history import turn_files
        self.hook()
        start = chat_backend.files("g", "c1", 1, cwd="/w")["turns"][1]["row_id"]
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        part = lambda p, **kw: turn_files.files(conn, "c1", turn_files.Span(start), "/w", p, **kw)
        everything = part("all")
        cmds, n = everything["commands"], everything["count"]
        self.assertEqual(n, len(cmds))
        head = part("head")
        self.assertNotIn("files", head)
        latest = head["commands"][-turn_files.HEAD:]                                             # the latest, by their lines
        self.assertEqual([(c["have"], c["text"], c["error"]) for c in latest],
                         [("line", c["text"], c["error"]) for c in cmds[-turn_files.HEAD:]])
        self.assertEqual(head["commands"][:-turn_files.HEAD],                              # the others' kinds and IDs
                         [{"have": "kind", "shape": c["call"]["view"]["shape"], "id": c["id"]}
                          for c in cmds[:-turn_files.HEAD]])
        lines = part("lines", first=1, last=3)
        self.assertEqual((lines["first"], [c["text"] for c in lines["commands"]]), (1, [c["text"] for c in cmds[1:3]]))
        self.assertEqual({k for c in lines["commands"] for k in c} & {"files", "did"}, set())
        self.assertEqual([c["id"] for c in lines["commands"]], [c["id"] for c in cmds[1:3]])
        self.assertEqual([c.get("output", "") for c in lines["commands"]],
                         [(c.get("output") or "")[:600] for c in cmds[1:3]])
        self.assertEqual([c["call"]["view"]["shape"] for c in lines["commands"]], [c["call"]["view"]["shape"] for c in cmds[1:3]])
        self.assertEqual(part("one", index=2)["command"], cmds[2])
        self.assertIsNone(part("one", index=n)["command"])
        self.assertEqual(part("files")["files"], everything["files"])
        self.assertIs(turn_files.listed(conn, "c1", turn_files.Span(start), "/w"), turn_files.listed(conn, "c1", turn_files.Span(start), "/w"))
        was = turn_files.listed(conn, "c1", turn_files.Span(start), "/w")
        self.add(said("And more."))                                     # a newer row: read again
        self.assertIsNot(turn_files.listed(conn, "c1", turn_files.Span(start), "/w"), was)
        with self.assertRaises(ValueError):
            turn_files.turn_files("g", "c1", start, part="some")

    def test_the_turns_and_the_latest_by_default(self):
        self.hook()
        got = chat_backend.files("g", "c1", cwd="/w")
        self.assertEqual([t["text"] for t in got["turns"]], ["look at a.py", "change g"])
        self.assertEqual(got["turn"], 1)
        self.assertEqual([t["replies"] for t in got["turns"]],              # what the agent thought and said back
                         [[{"kind": "thinking", "texts": ["Read it first."], "after": 0},
                           {"kind": "text", "text": "It returns 1.", "after": 1}], []])
        self.assertEqual([t["now"] for t in got["turns"]], [None, None])    # done: nothing under way
        self.assertEqual([f["path"] for f in got["files"]], ["/w/a.py", "/w/b.py", "/w/new.py", "/w/notes.md", "/w/shot.png"])

    def test_each_reply_says_how_many_of_its_turn_s_calls_came_before_it(self):
        # the order the agent spoke and worked in, which the turns' replies and their commands, listed apart, lose
        self.add(asked("fix it"), said("Looking first."),
                 call("x1", "Bash", {"command": "ls", "description": "List"}), result("x1", "a.py"),
                 thought("Odd."), call("x2", "Bash", {"command": "cat a.py", "description": "Show a.py"}), result("x2", "x = 1"),
                 said("Found it."), call("x3", "Edit", {"file_path": "/w/a.py", "old_string": "x = 1", "new_string": "x = 2"}),
                 result("x3", "ok"), said("Fixed."))
        got = chat_backend.files("g", "c1", cwd="/w")
        t = got["turns"][-1]
        self.assertEqual([(r["kind"], r["after"]) for r in t["replies"]],
                         [("text", 0), ("thinking", 1), ("text", 2), ("text", 3)])
        self.assertEqual([c["text"] for c in got["commands"]], ["List", "Show a.py", "Edit a.py"])   # the 1st, 2nd and 3rd
        earlier = chat_backend.files("g", "c1", 0, cwd="/w")["turns"][0]["replies"]                  # an earlier turn's, the same
        self.assertEqual([r["after"] for r in earlier], [0, 1])

    def test_a_turn_ends_at_its_last_event(self):
        self.add(asked("and now?"), at="2026-10-24 09:00:00")
        self.add(said("Thinking it over."), at="2026-10-24 09:00:20")
        self.add(said("Done."), at="2026-10-24 09:01:05")
        t = chat_backend.files("g", "c1")["turns"][-1]
        self.assertEqual(t["end"] - t["at"], 65)                         # how long it took: its message to its last word

    def test_what_it_changed_of_a_file_since_a_time(self):
        self.add(asked("fix b"), at="2026-10-24 09:00:00")
        self.add(call("f1", "Edit", {"file_path": "/w/b.py", "old_string": "x = 1", "new_string": "x = 2"}), at="2026-10-24 09:00:10")
        self.add(result("f1", "ok"), at="2026-10-24 09:00:11")
        self.add(call("f2", "Edit", {"file_path": "/w/b.py", "old_string": "x = 2", "new_string": "x = 3"}), at="2026-10-24 09:05:00")
        self.add(result("f2", "ok"), at="2026-10-24 09:05:01")
        self.add(call("f3", "Read", {"file_path": "/w/b.py"}), at="2026-10-24 09:06:00")
        self.add(result("f3", "x = 3"), at="2026-10-24 09:06:01")
        self.touched(("f1", "/w/b.py", "modified", True, {"hunks": [{"at": 1, "old": ["x = 1"], "new": ["x = 2"]}]}),
                     ("f2", "/w/b.py", "modified", True, {"hunks": [{"at": 1, "old": ["x = 2"], "new": ["x = 3"]}]}),
                     ("f3", "/w/b.py", "read", True, {"lines": [[1, ["x = 3"]]]}))
        since = agent_log.seconds("2026-10-24 09:01:00")
        got = chat_backend.changes("g", "c1", "/w/b.py", since, cwd="/w")["changes"]
        self.assertEqual([c["call"]["input"]["new_string"] for c in got], ["x = 3"])   # the edit since then; not the read
        self.assertEqual((got[0]["asked"], got[0]["at"]), ("fix b", agent_log.seconds("2026-10-24 09:05:00")))
        both = chat_backend.changes("g", "c1", "/w/b.py", agent_log.seconds("2026-10-24 08:59:00"), cwd="/w")["changes"]
        self.assertEqual([c["call"]["input"]["new_string"] for c in both], ["x = 2", "x = 3"])
        self.assertEqual(chat_backend.changes("g", "c1", "/w/b.py", agent_log.seconds("2026-10-24 09:10:00"), cwd="/w")["changes"], [])

    def test_what_the_agent_is_doing_while_its_turn_runs(self):
        self.add(asked("and now?"), thought(""))
        self.assertEqual(words(chat_backend.files("g", "c1")["turns"][-1]["replies"]), [{"kind": "thinking", "texts": []}])   # encrypted
        self.assertEqual(chat_backend.files("g", "c1")["turns"][-1]["now"], {"kind": "thinking"})
        self.add(call("b9", "Bash", {"command": "make", "description": "Build it"}))
        self.assertEqual(chat_backend.files("g", "c1")["turns"][-1]["now"], {"kind": "call", "id": "b9", "text": "Build it"})
        self.add(result("b9", "ok"))
        self.assertIsNone(chat_backend.files("g", "c1")["turns"][-1]["now"])        # its result in: the model's turn again

    def test_the_latest_call_is_kept_while_nothing_readable_follows_it(self):
        got = chat_backend.files("g", "c1", cwd="/w")["turns"]
        self.assertIsNone(got[0]["last"])                                   # a reply after its call
        self.assertEqual({k: got[1]["last"][k] for k in ("id", "running", "error")}, {"id": "i1", "running": False, "error": False})
        self.add(asked("and now?"), thought(""), call("b9", "Bash", {"command": "make", "description": "Build it"}))
        last = chat_backend.files("g", "c1")["turns"][-1]["last"]
        self.assertEqual((last["text"], last["running"], last["call"]["input"]["command"]), ("Build it", True, "make"))
        self.add(result("b9", "make: *** failed", True), thought(""))        # encrypted thinking: nothing to show after it
        last = chat_backend.files("g", "c1")["turns"][-1]["last"]
        self.assertEqual((last["running"], last["error"], last["output"]), (False, True, "make: *** failed"))
        self.add(thought("Try again."))                                     # thinking shown after it: no longer the last
        self.assertIsNone(chat_backend.files("g", "c1")["turns"][-1]["last"])
        self.add(call("b10", "Bash", {"command": "make"}), result("b10", "ok"), said("Built."))
        self.assertIsNone(chat_backend.files("g", "c1")["turns"][-1]["last"])     # a reply after it

    def test_what_its_calls_are_doing_and_how_they_ended(self):
        work = chat_backend.files("g", "c1")["turns"][-1]["work"]                  # the edits, the failed tests, then the reads
        self.assertEqual((work["doing"], work["last"], work["failed"]), (None, "read", 0))
        self.assertEqual({k: work["ended"][k] for k in ("id", "kind", "ok")}, {"id": "i1", "kind": "read", "ok": True})
        self.add(asked("again"), call("t2", "Bash", {"command": "cd tests && python -m unittest"}))
        work = chat_backend.files("g", "c1")["turns"][-1]["work"]
        self.assertEqual((work["doing"], work["last"], work["ended"]), ("test", "test", None))
        self.add(result("t2", "Ran 3 tests\n\nFAILED (failures=1)"))       # exits 0 through a pipe, all the same failed
        work = chat_backend.files("g", "c1")["turns"][-1]["work"]
        self.assertEqual((work["doing"], work["last"], work["ended"]["ok"], work["failed"]), (None, "test", False, 1))
        self.add(call("g1", "Grep", {"pattern": "x"}), result("g1", "nothing", True), call("a1", "Agent", {"prompt": "p"}),
                 call("a2", "Agent", {"prompt": "q"}))
        work = chat_backend.files("g", "c1")["turns"][-1]["work"]
        self.assertEqual((work["doing"], work["helpers"], work["failed"]), ("team", 2, 2))
        self.add(result("a1", "done"), said("Both helpers are working."))
        work = chat_backend.files("g", "c1")["turns"][-1]["work"]
        self.assertEqual((work["doing"], work["last"], work["failed"]), ("team", None, 0))   # a reply after: no last call

    def test_a_read_shows_its_lines_at_their_numbers(self):
        self.hook()
        a = chat_backend.files("g", "c1", 0, whole=True)["files"][0]
        self.assertEqual(a["kinds"], ["read"])
        self.assertEqual(a["sources"][0]["blocks"][0]["start"], 1)
        self.assertEqual(a["sources"][0]["blocks"][0]["lines"][:2], ["def f():", "    return 1"])

    def test_each_call_shows_what_it_did_to_the_file(self):
        # from what each call says (step 39: call_files.py), an edit placed among the lines the turn's calls saw
        got = chat_backend.files("g", "c1", 1, cwd="/w", whole=True)
        a = got["files"][0]
        self.assertEqual(a["kinds"], ["edit", "read"])
        read, edit, script = a["sources"]
        self.assertEqual(read["via"], "Show g")                     # a command's own description names it
        self.assertEqual(read["blocks"], [{"t": "lines", "start": 4, "lines": ["def g():", "    return 2"], "cut": 0}])
        self.assertEqual(edit["blocks"], [{"t": "diff", "at": 5, "old": ["    return 2"], "new": ["    return 3", "    # three"],
                                           "above": [[4, "def g():"]], "below": []}])    # (line 3 never seen this turn)
        self.assertEqual([(b["at"], b["old"], b["new"]) for b in script["blocks"]],   # its replacement, where the edit
                         [(6, ["    # three"], ["    # 3"])])                       # before it left the line
        b = got["files"][1]                                         # never read: its change, not placed
        self.assertEqual([(x["at"], x["old"], x["new"]) for x in b["sources"][0]["blocks"]], [(None, ["x = 1"], ["x = 2"])])
        new = got["files"][2]
        self.assertTrue(new["created"])
        self.assertEqual(new["sources"][0]["blocks"][0]["lines"], ["print(1)", ""])

    def test_a_shell_command_s_changes_show_on_its_files_not_as_commands(self):
        self.hook()
        got = chat_backend.files("g", "c1", 1, cwd="/w", whole=True)
        a = got["files"][0]
        self.assertEqual([s["via"] for s in a["sources"]], ["Show g", "Edit", "Shorten the comment"])
        notes = got["files"][3]
        self.assertEqual((notes["kinds"], notes["created"], notes["sources"][0]["blocks"][0]["lines"]), (["write"], True, ["# notes"]))

    def test_an_image_read_is_shown_from_where_it_is_stored(self):
        self.hook()
        shot = chat_backend.files("g", "c1", 1, cwd="/w", whole=True)["files"][4]
        self.assertEqual(shot["kinds"], ["read"])                       # an image is read like any file
        b = shot["sources"][0]["blocks"][0]
        self.assertEqual((b["t"], b["id"]), ("image", "i1"))
        self.assertEqual(files.image("g", b["row_id"], "i1"), ("image/png", b"\x89PNG\r\n\x1a\n"))
        self.assertIsNone(files.image("g", b["row_id"], "other"))       # another call's: not this one

    #: What File activity's watcher recorded of setUp's calls, as it did until step 39: a read not as on disk, a change
    #: at the lines the file says, a file made that no call names.
    WATCHED = [("b1", "/w/a.py", "read", 0, 1, {"lines": [[4, ["def g():", "    return 2"]]]}),
               ("e2", "/w/b.py", "modified", None, 1, {"hunks": [{"at": 7, "old": ["x = 1"], "new": ["x = 2"],
                                                                  "above": [[6, "y = 0"]], "below": []}]}),
               ("p1", "/w/out.txt", "created", None, 0, {"lines": ["made"]})]

    def test_a_command_s_files_are_those_it_says_it_changes(self):
        """Step 39: a command's own writes (`>`, `sed -i`, `rm`, ...) are its files; what else changed as it ran -- a
        build's output, a test's -- is no call's."""
        self.add(asked("clean and test"), call("r9", "Bash", {"command": "rm notes.md && python3 -m unittest > out.log",
                                                              "description": "Clean and test"}), result("r9", ""))
        self.touched(("r9", "/w/build/x.pyc", "created", False, None), ("r9", "/w/notes.md", "deleted", True, None))
        got = chat_backend.files("g", "c1", 2, cwd="/w", whole=True)
        self.assertEqual(self.kinds(got), {"/w/notes.md": ["delete"], "/w/out.log": ["edit"]})
        by = {f["path"]: f["sources"][0]["blocks"] for f in got["files"]}
        self.assertEqual(by["/w/notes.md"], [{"t": "note", "text": "deleted by rm"}])
        self.assertEqual([(c["text"], c["files"]) for c in got["commands"]], [("Clean and test", ["/w/notes.md", "/w/out.log"])])

    def test_a_watcher_s_records_are_not_read_the_executor_s_are(self):
        """Step 39: what a call did to files is what it says -- the watcher's records of a call (File activity's, what it
        found on disk as the call ran) are not read, so a file no call names is not among the turn's; the executor's
        records of its file tools' calls are what each did, exactly."""
        before = chat_backend.files("g", "c1", 1, cwd="/w", whole=True)
        self.add(*[("file_touched", {"call": c, "path": path, "how": how, "checked": None if k is None else bool(k),
                                     "named": bool(n), "detail": d}) for c, path, how, k, n, d in self.WATCHED])
        got = chat_backend.files("g", "c1", 1, cwd="/w", whole=True)
        self.assertEqual(got["files"], before["files"])
        self.assertNotIn("/w/out.txt", [f["path"] for f in got["files"]])
        self.assertNotIn("checked", got["files"][0]["sources"][0])
        self.add(asked("note it"), call("x9", "mcp__ag-apps__executor_write", {"path": "/w/c.txt", "content": "hi"}),
                 ("file_touched", {"call": "x9", "path": "/w/c.txt", "how": "created", "checked": True, "named": True,
                                   "detail": {"lines": ["hi", ""]}}), result("x9", '{"written": true}'))
        c, = chat_backend.files("g", "c1", 2, cwd="/w", whole=True)["files"]
        self.assertEqual((c["path"], c["kinds"], c["created"], c["changed"]), ("/w/c.txt", ["write"], True, [1, 0]))
        self.assertEqual((c["sources"][0]["checked"], c["sources"][0]["blocks"][0]["lines"]), (True, ["hi", ""]))

    def test_a_change_found_in_ag_s_home_is_left_out_unless_the_call_says_it_writes_it(self):
        db, notes = os.path.join(platform_home.HOME, "log.db"), os.path.join(self.tmp.name, "notes.txt")
        self.add(asked("look it up"), call("q1", "Bash", {"command": f"sqlite3 {db} 'SELECT 1'", "description": "Query"}),
                 result("q1", "1"), call("n1", "Bash", {"command": f"echo hi > {notes}", "description": "Note"}), result("n1", ""))
        self.add(*[("file_touched", {"call": call_id, "path": path, "how": "modified", "checked": None, "named": True,
                                     "detail": {}}) for call_id, path in [("q1", db), ("n1", notes)]])   # as the hook records them
        got = chat_backend.files("g", "c1", 2, cwd="/w")
        self.assertEqual([f["path"] for f in got["files"]], [notes])        # the query's: ag's own write
        self.assertEqual([(c["text"], c["files"]) for c in got["commands"]], [("Query", []), ("Note", [notes])])
        self.assertEqual(got["home"], os.path.expanduser("~"))

    def touched(self, *rows, channel="c1", at="2026-10-24 08:00:00"):
        """What ag's hook found calls did on disk: (call, path, how, named, detail)."""
        self.add(*[("file_touched", {"call": c, "path": path, "how": how, "checked": None, "named": named, "detail": detail or {}})
                   for c, path, how, named, detail in rows], channel=channel, at=at)

    @staticmethod
    def kinds(got):
        """Each file's kinds."""
        return {f["path"]: f["kinds"] for f in got["files"]}

    def test_a_file_the_hook_found_read_whole_in_a_command_s_output_shows_all_of_it_said_so(self):
        self.add(asked("read both"), call("u2", "Bash", {"command": "cat c.py; cat d.py"}), result("u2", "def c():\n    pass\n"),
                 call("u3", "Bash", {"command": "cat e.py; cat f.py"}), result("u3", "\n"))
        self.add(*[("file_touched", {"call": c, "path": path, "how": "read", "checked": None, "named": True,
                                     "detail": {"unsplit": True}}) for c, path in (("u2", "/w/c.py"), ("u2", "/w/d.py"), ("u3", "/w/e.py"))])
        got = chat_backend.files("g", "c1", 2, cwd="/w", whole=True)
        by = {f["path"]: f["sources"][0]["blocks"] for f in got["files"]}
        for path in ("/w/c.py", "/w/d.py"):                             # which lines are whose: not known
            out, = by[path]
            self.assertEqual((out["t"], out["lines"]), ("output", ["def c():", "    pass"]))
            self.assertIn("somewhere in it", out["note"])
        self.assertEqual(by["/w/e.py"], [{"t": "note", "text": "read, but the output was empty"}])

    def test_files_in_temporary_folders_are_marked_and_every_command_is_listed(self):
        tmp = os.path.join(readings.TEMPORARY[0], "scratch", "x.txt")
        self.add(asked("scratch"), call("s1", "Bash", {"command": f"cat {tmp}", "description": "Read scratch"}), result("s1", "hi"),
                 call("s2", "Bash", {"command": f"cat {tmp}; sed -n 1p a.py", "description": "Both"}), result("s2", "hi\ndef f():"))
        self.touched(("s1", tmp, "read", True, {"lines": [[1, ["hi"]]]}), ("s2", tmp, "read", True, {"lines": [[1, ["hi"]]]}),
                     ("s2", "/w/a.py", "read", True, {"lines": [[1, ["def f():"]]]}))
        got = chat_backend.files("g", "c1", 2, cwd="/w")
        self.assertEqual({f["path"]: f["temporary"] for f in got["files"]}, {tmp: True, "/w/a.py": False})
        self.assertEqual([c["text"] for c in got["commands"]], ["Read scratch", "Both"])
        self.assertTrue(readings.temporary("/tmp/x") and readings.temporary("/private/tmp/x") and not readings.temporary("/tmpx/y"))

    def test_every_call_is_listed_in_order_with_its_files(self):
        self.hook()
        cmds = chat_backend.files("g", "c1", 1, cwd="/w")["commands"]
        self.assertEqual([(c["text"], c["error"], c["files"]) for c in cmds], [
            ("Show g", False, ["/w/a.py"]), ("Edit a.py", False, ["/w/a.py"]), ("Edit b.py", False, ["/w/b.py"]),
            ("Write new.py", False, ["/w/new.py"]), ("Run the tests", True, []),
            ("Shorten the comment", False, ["/w/a.py"]), ("Write notes", False, ["/w/notes.md"]),
            ("Read shot.png", False, ["/w/shot.png"])])

    def test_each_change_counts_the_lines_it_added_and_removed_and_each_command_says_what_it_did_to_each_file(self):
        self.hook()
        got = chat_backend.files("g", "c1", 1, cwd="/w")
        self.assertEqual([(c["text"], c.get("did"), c.get("changed")) for c in got["commands"]], [
            ("Show g", {"/w/a.py": ["read"]}, None), ("Edit a.py", {"/w/a.py": ["edit"]}, [2, 1]),
            ("Edit b.py", {"/w/b.py": ["edit"]}, [1, 1]), ("Write new.py", {"/w/new.py": ["write"]}, [1, 0]),
            ("Run the tests", None, None), ("Shorten the comment", {"/w/a.py": ["edit"]}, [1, 1]),
            ("Write notes", {"/w/notes.md": ["write"]}, [1, 0]), ("Read shot.png", {"/w/shot.png": ["read"]}, None)])
        a = got["files"][0]
        self.assertEqual([s["changed"] for s in a["sources"]], [None, [2, 1], [1, 1]])   # counted as a diff: "return" changed
        self.assertEqual(a["changed"], [3, 2])
        self.assertIsNone(got["files"][4]["changed"])                                    # only read

    # Claude Code's own notes, as Claude Code 2.1.310 sends them (saved from a live session) and ag stores them
    SKILL = "Base directory for this skill: /w/.claude/skills/greet\n\n# Greeting\n\nReply with exactly: \"Ahoy, <name>!\"\n\n\nARGUMENTS: {}"

    def test_a_message_s_words_as_kept_when_it_was_stored(self):
        conn = sqlite3.connect(self.db)                  # a gatherer whose events carry what the rules read of them
        conn.executescript("ALTER TABLE events ADD COLUMN p_kind; ALTER TABLE events ADD COLUMN p_words;")
        conn.close()
        self.add(asked("<command-message>deploy</command-message>\n<command-name>/deploy</command-name>"))
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE events SET p_kind = 'user_command', p_words = '/deploy now' WHERE row_id = (SELECT max(row_id) FROM events)")
        conn.commit()
        conn.close()
        last = chat_backend.files("g", "c1", cwd="/w")["turns"][-1]
        self.assertEqual((last["text"], last["kind"]), ("/deploy now", "user_command"))     # as kept, not read again

    def test_claude_code_s_notes_show_among_the_messages(self):
        handback = ('Another Claude session sent a message:\n<agent-message from="ab81">\n[Subagent hand-back] The text below is the '
                    "final report of a subagent ... The report follows:\n  Ran ls.\n  \n  - a.py\n</agent-message>\n\nThat \"other Claude session\" ...")
        self.add(asked("Greet Alice. Use the greet skill."),
                 call("k1", "Skill", {"skill": "greet", "args": "Alice"}), result("k1", "Launching skill: greet"),
                 note(self.SKILL.format("Alice")), said("Ahoy, Alice!"),
                 asked("<command-message>greet</command-message>\n<command-name>/greet</command-name>\n<command-args>Bob</command-args>\n"),
                 note(self.SKILL.format("Bob")), said("Ahoy, Bob!"),
                 asked("<bash-input>echo hi</bash-input>\n"), note("<bash-stdout>hi</bash-stdout><bash-stderr></bash-stderr>"),
                 said("It printed hi."),
                 asked("Count the files with a subagent."),
                 call("a1", "Agent", {"description": "List files", "prompt": "Run ls", "subagent_type": "general-purpose"}),
                 result("a1", "Async agent launched successfully.\nagentId: ab81 (internal ID - do not mention to user.)"),
                 said("It runs in the background."), note(handback), said("There is 1 file."),
                 note("<command-name>/context</command-name>\n            <command-message>context</command-message>\n"
                      "            <command-args></command-args>\n"),
                 note("<local-command-stdout> \x1b[1mContext Usage\x1b[22m\n⛀ ⛁</local-command-stdout>"),
                 note("## Context Usage\n\n**Model:** claude-haiku-5-5\n"),
                 note("<local-command-stdout>Login successful</local-command-stdout>"))
        turns = chat_backend.files("g", "c1", cwd="/w")["turns"][2:]
        self.assertEqual([t["text"][:16] for t in turns], ["Greet Alice. Use", "/greet Bob", "! echo hi", "Count the files "])
        self.assertEqual([t["kind"] for t in turns], ["user", "user_command", "user_command", "user"])   # as typed
        alice, bob, bang, count = [words(t["replies"]) for t in turns]
        self.assertEqual((alice, bob), ([{"kind": "text", "text": "Ahoy, Alice!"}], [{"kind": "text", "text": "Ahoy, Bob!"}]))
        instructions = "# Greeting\n\nReply with exactly: \"Ahoy, <name>!\""             # a skill loaded: among the commands
        self.assertEqual([(c["text"], c["output"]) for c in chat_backend.files("g", "c1", 2, cwd="/w")["commands"]],
                         [("Load skill greet Alice", instructions)])           # its Skill call
        self.assertEqual([(c["text"], c["output"]) for c in chat_backend.files("g", "c1", 3, cwd="/w")["commands"]],
                         [("Load skill greet Bob", instructions)])             # the user's /greet: a call of its own
        self.assertEqual((turns[2]["output"], bang), ("hi", [{"kind": "text", "text": "It printed hi."}]))
        self.assertEqual(count[1], {"kind": "report", "name": "List files", "text": "Ran ls.\n\n- a.py"})
        self.assertEqual(len(count), 3)                                     # /context and /login run: not shown
        self.assertEqual(turns[3]["ran"], ["/context"])                     # only matched with what the page sent

    def test_a_bundled_skill_loaded_bare_shows_with_its_skill_call(self):
        conn = sqlite3.connect(self.db)              # a gatherer whose events carry what the rules read of them
        conn.executescript("ALTER TABLE events ADD COLUMN p_kind; ALTER TABLE events ADD COLUMN p_words; "
                           "ALTER TABLE events ADD COLUMN p_call_id;")
        conn.close()
        self.add(asked("Draw the pipeline."), call("k1", "Skill", {"skill": "artifact-diagramming"}),
                 result("k1", "Launching skill: artifact-diagramming"),
                 note("Draw as the engineer who has to live with the decision.\n\nARGUMENTS: a map"), said("Drawn."))
        conn = sqlite3.connect(self.db)              # as ag's Claude adaptor stores it: a skill's, loaded by k1
        conn.execute("UPDATE events SET p_kind = 'skill', p_call_id = 'k1' WHERE row_id = (SELECT max(row_id) - 1 FROM events)")
        conn.commit()
        conn.close()
        got = chat_backend.files("g", "c1", cwd="/w")
        self.assertEqual(got["turns"][-1]["text"], "Draw the pipeline.")         # not a turn of the user's own
        self.assertEqual(words(got["turns"][-1]["replies"]), [{"kind": "text", "text": "Drawn."}])
        self.assertEqual([(c["text"], c["output"]) for c in got["commands"]],
                         [("Load skill artifact-diagramming", "Draw as the engineer who has to live with the decision.")])

    def test_a_turn_counts_its_calls_as_its_commands_list_them(self):
        self.add(asked("Greet Alice, then list the files."),
                 call("k1", "Skill", {"skill": "greet", "args": "Alice"}), result("k1", "Launching skill: greet"),
                 note(self.SKILL.format("Alice")),                          # with its Skill call: one command
                 call("t1", "TodoWrite", {"todos": []}), result("t1", "ok"),  # a to-do list: none
                 call("b1", "Bash", {"command": "ls", "description": "List the files"}), result("b1", "a.py"),
                 said("There is a.py."),
                 asked("<command-message>greet</command-message>\n<command-name>/greet</command-name>\n<command-args>Bob</command-args>\n"),
                 note(self.SKILL.format("Bob")), said("Ahoy, Bob!"))          # the user's /greet: a command of its own
        turns = chat_backend.files("g", "c1", cwd="/w")["turns"]
        self.assertEqual([t["calls"] for t in turns[2:]], [2, 1])
        for t in turns:
            self.assertEqual(t["calls"], len(chat_backend.files("g", "c1", t["n"], cwd="/w")["commands"]))

    def test_a_message_not_the_user_s_that_started_the_agent_again_is_the_user_s_turn_s_and_its_files_too(self):
        """A coordinator agent's message given once the user's turn was over (not mid-turn): no turn of its own -- a row
        of the user's turn (heads.ts's givenAsRow, `anew`), and the work it started that turn's: its files, its commands."""
        self.add(asked("fix c.py"),
                 call("e3", "Edit", {"file_path": "/w/c.py", "old_string": "c = 1", "new_string": "c = 2"}), result("e3", "ok"),
                 said("Fixed c."),
                 asked('Message from the coordinator agent over "g":\n\nAlso fix d.py.'),
                 call("e4", "Edit", {"file_path": "/w/d.py", "old_string": "d = 1", "new_string": "d = 2"}), result("e4", "ok"),
                 said("Fixed d."))
        self.touched(("e3", "/w/c.py", "modified", True, {"hunks": [{"at": 1, "old": ["c = 1"], "new": ["c = 2"]}]}),
                     ("e4", "/w/d.py", "modified", True, {"hunks": [{"at": 1, "old": ["d = 1"], "new": ["d = 2"]}]}))
        got = chat_backend.files("g", "c1", cwd="/w")
        self.assertEqual([t["text"] for t in got["turns"]], ["look at a.py", "change g", "fix c.py"])
        last = got["turns"][-1]
        self.assertNotIn("sender", last)                                    # the user's turn
        self.assertEqual([(r["kind"], (r.get("sender") or {}).get("from"), r.get("anew")) for r in last["replies"]],
                         [("text", None, None), ("received", "coordinator", True), ("text", None, None)])
        self.assertEqual(last["calls"], 2)
        self.assertEqual([f["path"] for f in got["files"]], ["/w/c.py", "/w/d.py"])  # the turn's files: both
        self.assertEqual(len(got["commands"]), 2)

    def test_another_session_s_message_shows_among_the_messages_by_its_sender(self):
        peer = ('Another Claude session sent a message:\n<cross-session-message from="uds:/tmp/cc-socks/81007.sock" '
                'from-name="ucbepic-actor-gatherer-6c" from-mode="prompting">\nYour branch predates #108.\n\nMerge main.\n'
                "</cross-session-message>\n\nThis came from another Claude session \u2014 not typed by your user ...")
        self.add(asked("Build the hamster."), said("Building it."), note(peer), said("The other session is right."))
        replies = chat_backend.files("g", "c1", cwd="/w")["turns"][-1]["replies"]
        self.assertEqual(words(replies), [{"kind": "text", "text": "Building it.", "ends_turn": True},  # (its reply then)
                                   {"kind": "peer", "name": "ucbepic-actor-gatherer-6c", "text": "Your branch predates #108.\n\nMerge main."},
                                   {"kind": "text", "text": "The other session is right."}])

    def test_long_messages_are_sent_whole(self):
        long = lambda what: f"{what} " + "word " * 3000 + "the end."      # over 15,000 characters: as long replies run
        midturn = ("The user sent a new message while you were working:\n" + long("Also") + "\n\nThis is how Claude Code "
                   "surfaces messages the user sends mid-turn — within the running turn, often alongside the next tool result, "
                   "rather than as a separate conversation turn. Address the message above as you continue this turn.")
        self.add(asked(long("Read this")), thought(long("Thinking")), call("b8", "Bash", {"command": "ls"}),
                 result("b8", "a.py"), asked(midturn), said(long("Here")))
        turn, mid = chat_backend.files("g", "c1", cwd="/w")["turns"][-2:]   # (step 30) the mid-turn message a turn of its own
        got = [turn["text"], mid["text"], *turn["replies"][0]["texts"], mid["replies"][0]["text"]]
        self.assertEqual([len(t) for t in got], [len(long(w)) for w in ("Read this", "Also", "Thinking", "Here")])
        self.assertEqual(got, [long(w) for w in ("Read this", "Also", "Thinking", "Here")])

    def test_files_claude_code_gives_the_agent_are_read_in_the_turn(self):
        start = ("<system-reminder>\nCodebase and user instructions are shown below.\n\nContents of /w/CLAUDE.md (project instructions, "
                 "checked into the codebase):\n\n# Project\n\nBe brief.\n\nContents of /h/.claude/projects/-w/memory/MEMORY.md (user's "
                 "auto-memory, persists across conversations):\n\n- [Color](color.md) — teal\n</system-reminder>")
        mention = ('Called the Read tool with the following input: {"file_path":"/w/facts.txt"}\nResult of calling the Read tool:\n'
                   "1\tThe number is 42.\n2\t\n\n# Environment\nYou have been invoked in the following environment: ...")
        self.add(note(start), note(mention, "system"), asked("@facts.txt What is the number?"), said("42."),
                 asked("Read sub/notes.txt"), call("n1", "Read", {"file_path": "/w/sub/notes.txt"}), result("n1", "1\tThursday."),
                 note("<system-reminder>\nContents of /w/sub/CLAUDE.md:\n\n# Notes\n\nQuote them.\n</system-reminder>"), said("Thursday."))
        self.touched(("n1", "/w/sub/notes.txt", "read", True, {"lines": [[1, ["Thursday."]]]}))
        got = chat_backend.files("g", "c1", 2, cwd="/w", whole=True)               # the message they came with
        by = {f["path"]: f for f in got["files"]}
        self.assertEqual(list(by), ["/w/CLAUDE.md", "/h/.claude/projects/-w/memory/MEMORY.md", "/w/facts.txt"])
        self.assertEqual(by["/w/facts.txt"]["sources"][0]["blocks"], [{"t": "lines", "start": 1, "lines": ["The number is 42.", ""], "cut": 0}])
        self.assertEqual((by["/w/CLAUDE.md"]["kinds"], by["/w/CLAUDE.md"]["sources"][0]["call"]), (["read"], None))
        self.assertEqual(by["/w/CLAUDE.md"]["sources"][0]["blocks"][0]["lines"], ["# Project", "", "Be brief."])
        self.assertEqual(got["commands"], [])                               # none of the agent's calls
        got = chat_backend.files("g", "c1", 3, cwd="/w")
        self.assertEqual([(f["path"], f["sources"][-1]["via"]) for f in got["files"]],
                         [("/w/sub/notes.txt", "Read"), ("/w/sub/CLAUDE.md", "loaded into the context by Claude Code")])

    def test_a_call_s_line_names_mcp_tools_and_memory_files_as_read(self):
        self.add(asked("add them"), call("t1", "ToolSearch", {"query": "select:mcp__calc__add", "max_results": 1}),
                 ("tool_output", {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1",
                                                               "content": [{"type": "tool_reference", "tool_name": "mcp__calc__add"}]}]}),
                 call("m1", "mcp__calc__add", {"a": 2, "b": 3}), result("m1", "5"),
                 call("w1", "Write", {"file_path": os.path.expanduser("~/.claude/projects/-w/memory/food.md"), "content": "ramen"}),
                 result("w1", "ok"), call("r1", "Read", {"file_path": os.path.expanduser("~/notes/todo.md")}), result("r1", "1\tx"))
        cmds = chat_backend.files("g", "c1", 2, cwd="/w")["commands"]
        self.assertEqual([(c["text"], c["output"]) for c in cmds], [("Load calc · add", "Loaded mcp__calc__add"), ("calc · add", "5"),
                                                                    ("Write memory/food.md", "ok"), ("Read ~/notes/todo.md", "1\tx")])


if __name__ == "__main__":
    unittest.main()
