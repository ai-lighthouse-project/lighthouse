"""A tool call's files (lighthouse/utils/files/): the command parser's reading of a call, and the rules (rules.json) of what
is left out or marked."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.utils.files import rules  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.transcript import tool_call  # noqa: E402
from lighthouse.utils.files.shell import (  # noqa: E402
    opened_script, own_output, printed_output, script_calls, script_output, shell_changes, shell_reads, read_only)

# As codex 0.164 wrote it live: its code-mode script (`exec`), and what the call gave back
SCRIPT = ("const r = await tools.exec_command({cmd:\"printf 'one\\\\n' > notes.txt && printf 'two\\\\n' > notes.txt "
          "&& cat notes.txt\",max_output_tokens:1000});\ntext(r.output);\n")
SCRIPT_OUT = [{"type": "input_text", "text": "Script completed\nWall time 0.1 seconds\nOutput:\n"}, {"type": "input_text", "text": "two\n"}]


class CommandsTest(unittest.TestCase):
    """A call read from its words and output alone: what was found wrong in real sessions."""

    def test_a_command_is_read_once_each_caller_given_lists_of_its_own(self):
        from lighthouse.utils.files import shell
        command = "cd sub && echo 1 > a.txt; cat <<'EOF' > b.txt\nhi\nEOF"
        shell._parsed.cache_clear()
        first = shell.simple_commands(command)
        first[0][0].append("changed")                                   # the caller's to change
        second = shell.simple_commands(command)
        self.assertEqual(second, [(["cd", "sub"], []), (["echo", "1"], [(">", "a.txt")]), (["cat"], [("<<", "hi"), (">", "b.txt")])])
        self.assertEqual(shell._parsed.cache_info().misses, 1)         # read once
        self.assertIsNone(shell.simple_commands("echo 'unclosed"))     # what cannot be read: kept as such
        self.assertIsNone(shell.simple_commands("echo 'unclosed"))

    def test_a_quoted_heredoc_marker_with_a_digit_after_it_stands_as_its_word(self):
        """`<<'EOF'1` is read `<< \\x0001`: no heredoc's body is the 1st, nor is `\\x000²` a number -- the word stands, as
        Chat's port reads it (frontend/packages/turns/src/shell.ts; the same cases in work.test.ts)."""
        from lighthouse.utils.files import shell
        self.assertEqual(shell.simple_commands("cat <<'EOF'1 > f\nx\nEOF"), [(["cat"], [("<<", "\x0001"), (">", "f")])])
        self.assertEqual(shell.simple_commands("cat <<'EOF'²\nx\nEOF"), [(["cat"], [("<<", "\x000²")])])
        self.assertEqual(shell.simple_commands('cat <<"A"٣\nx\nA'), [(["cat"], [("<<", "\x000٣")])])
        self.assertEqual(shell.simple_commands("cat <<'A' <<'B'0\nx\nA\ny\nB"), [(["cat"], [("<<", "x"), ("<<", "\x0010")])])

    def test_a_line_of_another_command_s_output_is_not_a_search_match(self):
        found, _ = shell_reads("grep -n foo a.py; date", "3:foo\nSat Oct 24 18:12:34 2026", "/r")
        self.assertEqual(found, [("/r/a.py", "hit", 3, "foo")])
        found, _ = shell_reads("grep -n x src/*.py | head -5; ps -o lstart", "src/a.py:3:x\n78938 Sat Oct 24 18:12:34", "/r")
        self.assertEqual(found, [("/r/src/a.py", "hit", 3, "x")])       # a path the pattern matches, only
        self.assertEqual(shell_reads("grep -rn x src --include=*.py", "(eval):1: no matches found", "/r")[0], [])
        self.assertEqual(shell_reads("grep -n x a.py; sqlite3 db 'select 1'", "1|user_message|2026-10-24T21:43:20", "/r")[0], [])

    def test_searches_of_one_file_each_cannot_be_told_apart(self):
        found, _ = shell_reads("grep -n foo a.py; grep -n bar b.py", "3:foo\n12:bar", "/r")
        self.assertEqual(found, [("/r/a.py", "maybe", 3, "foo"), ("/r/b.py", "maybe", 3, "foo"),
                                 ("/r/a.py", "maybe", 12, "bar"), ("/r/b.py", "maybe", 12, "bar")])

    def test_a_search_s_paths_are_from_where_it_ran(self):
        found, _ = shell_reads("cd sub && grep -n foo a.py b.py", "a.py:3:foo\nb.py:9:foo", "/r")
        self.assertEqual(found, [("/r/sub/a.py", "hit", 3, "foo"), ("/r/sub/b.py", "hit", 9, "foo")])

    def test_a_path_with_a_variable_the_command_does_not_set_is_not_known(self):
        self.assertEqual(shell_reads("cat $T/../log.txt", "hello", "/r")[0], [])          # not /r/log.txt
        self.assertEqual(shell_reads("S=/tmp/x; cat $S/../log.txt", "hello", "/r")[0], [("/tmp/log.txt", "lines", 1, ["hello"])])
        self.assertEqual(shell_changes("echo 1 > $Q/../x; S=/s; echo 2 > $S/y", "/r")[0], [("/s/y", "write", "2")])
        self.assertEqual(shell_changes("cd $D && echo 1 > x", "/r")[0], [])               # in a directory not known

    def test_bsd_sed_s_empty_backup_suffix_is_not_its_script(self):
        self.assertEqual(shell_changes("sed -i '' 's/a/b/' conf.toml", "/r")[0], [("/r/conf.toml", "changed", "sed -i s/a/b/")])


class ReadOnlyTest(unittest.TestCase):
    """Commands that only read: nothing on disk changes for them, whatever files they name."""

    def test_reading_commands_and_those_that_may_write(self):
        reads = ["ls -l a.tex", "cat a.tex | grep x | wc -l", "sed -n 1,5p a.tex", "git log -1 -- a.tex",
                 "git -C ../p diff", "git branch -a", "find . -name '*.tex'", "curl -s --resolve h:1:127.0.0.1 http://h/x",
                 "sqlite3 -readonly db 'select 1'", "echo hi >/dev/null 2>&1", "cd .. && ls", "env -u X ls a",
                 "for f in a b; do cat $f; done", "cat <<EOF\nhi\nEOF", "ls -l a | awk '{print $6}'",
                 "x=$(date +%s); ls", "since=$(( $(date +%s) - 1800 )); ls",
                 "curl -s http://h/x | python3 -c \"import json,sys; print(json.load(sys.stdin)['a'])\""]
        writes = ["echo hi > a.tex", "sed -i s/a/b/ a.tex", "rm a.tex", "make", "npm run build", "git pull",
                  "git branch -d x", "find . -delete", "curl -o out http://h/x", "curl -sO http://h/x",
                  "curl -X POST http://h/x", "curl -d a=1 http://h/x", "sqlite3 db 'select 1'", "tee a < b",
                  "x=$(rm a); ls", "ls `touch a`", "diff <(ls) b", "cat > a <<EOF\nhi\nEOF", "env X=1 rm a",
                  "awk '{print > \"o\"}' a", "python3 x.py", "python3 -c \"open('x', 'w').write('1')\"",
                  "python3 -c \"import subprocess\"", "python3 -c \"import os; os.remove('a')\"",
                  "python3 -c \"from pathlib import Path; Path('a').write_text('x')\"", "osascript -e 'x'"]
        self.assertEqual([c for c in reads if not read_only(c)], [])
        self.assertEqual([c for c in writes if read_only(c)], [])


class CodeModeTest(unittest.TestCase):
    """Codex's code mode: one `exec` call whose JavaScript script makes the calls that touch files."""

    def test_the_calls_a_script_makes_and_what_it_writes_out(self):
        self.assertEqual(script_calls(SCRIPT), [("exec_command", {"cmd": "printf 'one\\n' > notes.txt && printf 'two\\n' > "
                                                                       "notes.txt && cat notes.txt", "max_output_tokens": 1000})])
        patch = '// @exec: {"yield_time_ms": 10000}\nawait tools.apply_patch(`*** Begin Patch\n*** Add File: a.txt\n+hi \\`x\\`\n*** End Patch`);'
        self.assertEqual(script_calls(patch), [("apply_patch", "*** Begin Patch\n*** Add File: a.txt\n+hi `x`\n*** End Patch")])
        many = ('for (const f of ["a", "b"]) { const r = await tools.exec_command({cmd: "cat " + f}); text(r.output); }\n'
                "await tools.exec_command({ 'cmd': 'sed -n 1,5p x.py', workdir: '/w', tty: false, n: 1.5e3, list: [1, 'a'] });")
        self.assertEqual(script_calls(many), [("exec_command", None), ("exec_command", {"cmd": "sed -n 1,5p x.py", "workdir": "/w",
                                                                                       "tty": False, "n": 1500.0, "list": [1, "a"]})])
        tricky = ('const cmd = "ls"; await tools.exec_command({cmd}); mytools.exec_command({cmd: "no"});\n'
                  '// tools.exec_command({cmd: "a comment"})\nconst s = "tools.exec_command({cmd: 1})"; await tools.exec_command(`ls ${d}`);'
                  'await tools.exec_command("echo \\u00e9\\uD83D\\uDE00");')
        self.assertEqual(script_calls(tricky), [("exec_command", None), ("exec_command", None), ("exec_command", "echo \u00e9\U0001F600")])
        self.assertEqual(script_calls("text(1)"), [])

    def test_a_computed_property_can_override_a_program_description(self):
        tool = "mcp__ag_apps__lighthouse_exec"
        for fields in (
            'code, description: "First", description: title',
            'code, description: "First", ...overrides',
            'code, description: "First", [key]: title',
            'code: /, description: "From a regex", /',
        ):
            with self.subTest(fields=fields):
                self.assertEqual(script_calls(f"await tools.{tool}({{{fields}}});"), [(tool, None)])

    def test_whose_output_a_script_printed_is_told_exactly_or_not_at_all(self):
        result = {"chunk_id": "7b868d", "wall_time_seconds": 0.38, "exit_code": 0, "original_token_count": 5,
                  "output": "the word is HERON\n"}            # exec_command's result, as codex 0.174.0 printed it
        out, j = result["output"], json.dumps(result, separators=(",", ":"))
        cat = 'const r = await tools.exec_command({cmd:"cat notes.txt"});\n'
        say = 'await tools.mcp__ag_apps__chat_say({text:"Reading the notes.", type:"progress_update"});\n'
        told = [
            (cat + "text(r.output);", out, {0: out}),
            (cat.rstrip(";\n") + "\ntext(r.output)", out, {0: out}),                           # no semicolons
            ('text((await tools.exec_command({cmd:"cat notes.txt"})).output)', out, {0: out}),
            (cat + "text(r);", j, {0: out}),                                                     # text's JSON.stringify
            (cat + "text(JSON.stringify(r));", j, {0: out}),
            (cat + "text(JSON.stringify(r, null, 2));", json.dumps(result, indent=2), {0: out}),
            ('const a = await tools.exec_command({cmd:"cat notes.txt", workdir:"/w"});\n'   # as Codex 0.174.0
                                                                                            # wrote it live
             "const n = ALL_TOOLS.find(x=>/notes_read/.test(x.name));\ntext(JSON.stringify({shell:a, notes:n}));",
             json.dumps({"shell": result, "notes": {"name": "n"}}, separators=(",", ":")), {0: out}),
            (say + cat + "text(r.output);", out, {1: out}),                       # chat_say prints nothing
            ("const m = " + say + cat + "text(r.output);", out, {1: out}),
            (cat + 'text(JSON.stringify({"out": r.output, code: r.exit_code}, null, 2));',
             json.dumps({"out": out, "code": 0}, indent=2), {0: out}),
            ('const a = await tools.exec_command({cmd:"cat a"});\nconst b = await tools.exec_command({cmd:"cat b"});\n'
             "text(JSON.stringify({a: a.output, b: b.output}));", '{"a":"A\\n","b":"B\\n"}', {0: "A\n", 1: "B\n"}),
            ('const a = await tools.exec_command({cmd:"cat a"});\nconst b = await tools.exec_command({cmd:"cat b"});\n'
             "text(b.output);", "B\n", {1: "B\n"}),
            (cat + "text(r.output);", j, {0: j}),                   # a cat of a JSON file: its output, not unwrapped
            (cat + 'const s = "text(x)";\ntext(r.output);', out, {0: out}),
        ]
        not_told = [
            (cat + "text(r.output);\ntext(`exit_code=${r.exit_code}`);", out + "\nexit_code=0"),   # two prints
            (cat + "if (r.exit_code === 0) text(r.output);", out),
            (cat + "if (r.exit_code === 0) { text(r.output); }", out),
            (cat + "if (!r) {} else text(r.output);", out),
            (cat + "text(r.output.trim());", out),
            (cat + 'text(r.output || "done");', out),
            (cat + "text(r.exit_code);", "0"),
            (cat + "text(JSON.stringify(r.output));", json.dumps(out)),
            ('for (const f of ["a","b"]) { const r = await tools.exec_command({cmd:"cat "+f}); text(r.output); }', "x\ny"),
            (cat + "for (const x of [1,2]) text(r.output);", "x\nx"),
            (cat + "const f = () => text(r.output);\nf();", "x"),
            ('const [a,b] = await Promise.all([tools.exec_command({cmd:"cat a"}), tools.exec_command({cmd:"cat b"})]);\n'
             "text(JSON.stringify({a,b}));", json.dumps({"a": result, "b": result})),
            (cat + 'r = {output: "x"};\ntext(r.output);', "x"),
            (cat + 'r.output = "x";\ntext(r.output);', "x"),
            (cat + 'text(JSON.stringify({r, before: load("x")}));', json.dumps({"r": result})),
            (cat + "const n = 1;\ntext(JSON.stringify({code: r.exit_code, n}));", '{"code":0,"n":1}'),
            (cat + 'notify("hi");\ntext(r.output);', out),
            (cat + "text(r.output);", "Warning: truncated output (original token count: 9)\nTotal output lines: 1\n\nx"),
            (cat + "const o = {}; text(JSON.stringify({...o, out: r.output}));", '{"out":"x"}'),
            (cat + "text(JSON.stringify({out: r.output}, (k, v) => v));", '{"out":"x"}'),
            (cat + "text(JSON.stringify({out: r.output, out: 1}));", '{"out":1}'),
            (cat + 'const k = "o"; text(JSON.stringify({[k]: r.output}));', '{"o":"x"}'),
            (cat + "text(JSON.stringify({out: r.output.trim()}));", '{"out":"x"}'),
            (cat + "text(JSON.stringify({out: r.output /* , x: 1 */}));", '{"out":"x"}'),
            (cat + "text(JSON.stringify({out: r.output}));", '{"out":null}'),
            (cat + "text(r);", '{"output":"x"}'),                                 # not a result: no time
        ]
        for script, printed, want in told:
            self.assertEqual(printed_output(script, printed), want, script)
        for script, printed in not_told:
            self.assertEqual(printed_output(script, printed), {}, script)

    def test_each_call_of_a_script_its_own_output_or_the_script_s_whole_saying_so(self):
        self.assertEqual(script_output("Script completed\nWall time 0.1 seconds\nOutput:\n\ntwo\n"), ("two\n", "completed"))
        self.assertEqual(script_output("Script failed\nWall time 0.1 seconds\nOutput:\n\nError: x")[1], "failed")
        self.assertEqual(script_output("plain"), ("plain", None))
        done = ("Script completed\nWall time 0.1 seconds\nOutput:\ntwo\n", False)
        (cid, name, inp, got), = opened_script("c1", SCRIPT, done)
        self.assertEqual((cid, name, inp["cmd"].split(" > ")[0], got), ("c1", "exec_command", "printf 'one\\n'", ("two\n", False)))
        self.assertTrue(own_output(got))
        two = opened_script("c2", 'await tools.exec_command({cmd: "ls"});\nawait tools.exec_command({cmd: "pwd"});', done)
        self.assertEqual([(i, r) for i, _, _, r in two], [("c2#1", ("two\n", False, False)), ("c2#2", ("two\n", False, False))])
        self.assertFalse(own_output(two[0][3]))                  # whose output: somewhere in the script's, not known
        said = opened_script("c6", 'await tools.mcp__ag_apps__chat_say({text: "Looking.", type: "progress_update"});\n'
                                   'const r = await tools.exec_command({cmd: "ls"});\ntext(r.output);', done)
        self.assertEqual([(i, n, r) for i, n, _, r in said], [("c6#1", "mcp__ag_apps__chat_say", ("", False)),
                                                               ("c6#2", "exec_command", ("two\n", False))])
        patch = opened_script("c7", 'await tools.apply_patch("*** Begin Patch");\nconst r = await tools.exec_command('
                                    '{cmd: "ls"});\ntext(r.output);\ntext(r.exit_code);', done)
        self.assertEqual([r for _, _, _, r in patch], [("", False), ("two\n", False, False)])   # a patch prints nothing
        failed = opened_script("c3", SCRIPT, ("Script failed\nWall time 0.1 seconds\nOutput:\n\nError: x", False))
        self.assertEqual(failed[0][3], ("", True))
        running = opened_script("c8", SCRIPT, ("Script running\nWall time 10.0 seconds\nOutput:\n\none\n", False))
        self.assertEqual(running[0][3], ("", False))
        self.assertEqual(opened_script("c4", SCRIPT), [("c4", "exec_command", script_calls(SCRIPT)[0][1], None)])
        self.assertEqual(opened_script("c5", "text(1)", done), [])


class RulesTest(unittest.TestCase):
    """rules.json: the one list of what is left out or marked (the user's choice 2: Lighthouse's home, ~/.claude and
    ~/.codex left out unless a call says it writes the file)."""

    def test_what_is_left_out_always_and_what_is_marked(self):
        home = os.path.expanduser("~")
        self.assertTrue(rules.skipped(os.path.join(home, "w", ".git", "index")))
        self.assertTrue(rules.skipped(os.path.join(home, "w", "node_modules", "x", "a.js")))
        self.assertTrue(rules.skipped("/w/__pycache__/a.pyc"))
        self.assertFalse(rules.skipped("/w/src/a.py"))
        self.assertTrue(rules.skipped("/w/.venv/x/a.py"))
        self.assertTrue(rules.temporary("/tmp/x/a.py"))
        self.assertTrue(rules.temporary(os.path.join(tempfile.gettempdir(), "a.py")))
        self.assertFalse(rules.temporary("/w/a.py"))

    def test_lighthouse_s_home_and_the_harnesses_folders_are_left_out_unless_written(self):
        home = os.path.expanduser("~")
        g = os.path.join(tempfile.gettempdir(), "a-lighthouse-home")
        for path in (os.path.join(g, "log.db"), os.path.join(g, "lighthouse.db"),
                     os.path.join(home, ".claude", "projects", "x", "s.jsonl"), os.path.join(home, ".codex", "a.jsonl")):
            self.assertTrue(rules.unless_written(path, g), path)
        self.assertFalse(rules.unless_written(os.path.join(home, "w", "a.py"), g))
        self.assertFalse(rules.unless_written(os.path.join(home, ".claude-not", "a"), g))


if __name__ == "__main__":
    unittest.main()
