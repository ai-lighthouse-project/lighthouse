"""A new harness, the platform untouched (lighthouse/agents/execution/harnesses/DESIGN.md): the platform's code names no harness -- what it knows
of one it reads through its class (lighthouse/agents/execution/harnesses/) -- and a harness registered from outside (a toy one, here) is listed, started and
drawn by the platform as it is, with nothing of the platform changed for it."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import tokenize
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402

#: Where stage 3 moved part of the platform's code: the agent layer's packages, and the home's kit both layers use.
MOVED_TO = ("lighthouse/agents/knowledge", "lighthouse/agents/execution/runtime", "lighthouse/agents/organization",
            "lighthouse/agents/service", "lighthouse/agents/db.py", "lighthouse/agents/log.py")
NAMES = set(harnesses.HARNESSES) | {"agy"}                      # agy: Antigravity's command
LONG = sorted(n for n in NAMES if len(n) >= 5)                    # named in any text; a short one ("pi") only whole
LABELS = sorted({h.label for h in harnesses.HARNESSES.values() if h.label})
IN_TEXT = re.compile(r"(?i:%s)|\b(?:%s)\b" % ("|".join(LONG), "|".join(map(re.escape, LABELS))))
IDENT = re.compile(r"(?i)(?:^|_)(?:%s)(?:_|$)" % "|".join(sorted(NAMES - {"pi"})))   # codex_rules, _claude_status, AGY_HEAD
#: A harness's own module named: its folder's (lighthouse/agents/execution/harnesses/<folder>/), or harness_kit's as it was.
MODULE = re.compile(r"(?:harness_kit|harnesses)\.(?:%s)\b|from (?:harness_kit|lighthouse\.agents\.harnesses) import [^\n#]*\b(?:%s)\b"
                    r"|from lighthouse\.agents\.harnesses\.(?:%s)\b" % ("|".join(NAMES), "|".join(NAMES), "|".join(NAMES)))

#: What the platform's code may still say that names a harness, and why it is not a harness's rule: (file, the words).
ALLOWED = {
    ("lighthouse/agents/knowledge/history/reads.py", '"codex"'): "the Gatherer model's providers (codex/..., claude-code/...): a model, not a session's harness",
    ("lighthouse/agents/knowledge/history/reads.py", '"claude-code"'): "the same",
    ("lighthouse/agents/service/handlers/settings.py", '"name a model, e.g. claude-code/'): "the context model's providers, "
    "in `set_model`'s refusal: a model, not a session's harness (the agent service's, since step 22.4a)",
    ("frontend/compositor/src/features/settings/AgSettings.tsx", '"claude-code/'): "the Gatherer model's providers: a model, not a session's harness",
    ("frontend/compositor/src/features/settings/AgSettings.tsx", '"codex/'): "the same",
    ("frontend/compositor/src/features/settings/AgSettings.tsx", '"No model set'): "the same, in its note",
    ("frontend/compositor/src/features/settings/AgSettings.tsx", "'[cli] gatherer: where `ag claude`"): "ag's own command, as config.toml's [cli] gatherer says it",
    ("frontend/compositor/src/features/history/Save.tsx", '"claude"'): "a History record's kind (a CLAUDE.md, made before AGENTS.md), not a harness",
    ("frontend/compositor/src/features/history/store.ts", '"claude"'): "the same: saved as an AGENTS.md (history.save)",
    ("frontend/compositor/src/features/history/kinds.ts", "'\\n\\nFrom it, write an AGENTS.md: the standing instructions coding agents (Claude Code, Codex"):
        "what the Gatherer's model is asked for (extracts.py's, the History view runs it now): who reads an AGENTS.md",
    ("frontend/compositor/src/features/history/Side.tsx", "claude"): "the same (KINDS.claude)",
    ("frontend/compositor/src/features/history/Side.tsx", '"CLAUDE.md"'): "the same: its name and its file's",
    ("frontend/packages/protocol/src/interface.gen.ts", "'the harness it runs on: \"claude\""): "the contributions' "
    "`when` fields described, generated from the interface's contributions.json (step 15.2): an example of a value, "
    "which contributions.json itself says (the interface's data, not the platform's code)",
}


def _said(text: str) -> bool:
    return text in NAMES or bool(IN_TEXT.search(text))


def python_names(path: str) -> list:
    """Where a platform module's code names a harness: a string (not a docstring) that is one's name, or holds its
    label or a long name; an identifier with a harness's name for a part; an import of a harness's module. Comments
    and docstrings say what they like."""
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    out, prev = [], tokenize.NEWLINE
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type in (tokenize.COMMENT, tokenize.NL):
            continue
        if t.type == tokenize.STRING and prev not in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            body = re.sub(r"^[A-Za-z]*('''|\"\"\"|'|\")|('''|\"\"\"|'|\")$", "", t.string)
            if _said(body):
                out.append((t.start[0], t.string[:100]))
        elif t.type == getattr(tokenize, "FSTRING_MIDDLE", -1) and _said(t.string):
            out.append((t.start[0], t.string[:100]))
        elif t.type == tokenize.NAME and IDENT.search(t.string):
            out.append((t.start[0], t.string))
        prev = t.type
    out += [(i, line.strip()[:100]) for i, line in enumerate(src.split("\n"), 1)
            if MODULE.search(line) and not line.lstrip().startswith("#")]
    return out


LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\\n]|\\.)*`')


def page_names(path: str, whole: bool = False) -> list:
    """The same for the page's script, line by line: comments (a line's own, or after ` // `) say what they like.
    `whole`: a file that is all script (a module of the page's), not a page with a <script> in it."""
    out, inside = [], whole
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    for i, line in enumerate(lines, 1):
        inside = whole or (inside or "<script" in line) and "</script>" not in line
        if not inside or line.strip().startswith(("//", "/*", "*")):
            continue
        code = re.split(r"\s//\s", re.sub(r"/\*.*?\*/", "", line))[0]
        out += [(i, m.group(0)[:100]) for m in LITERAL.finditer(code) if _said(m.group(0)[1:-1])]
        out += [(i, m.group(0)) for m in re.finditer(r"[A-Za-z_$][\w$]*", LITERAL.sub('""', code)) if IDENT.search(m.group(0))]
    return out


_CHAT_STYLE = "frontend/packages/ui/src/chat-style.ts"
_TERMINAL_ALIASES = ('"Claude Code–inspired"', '"Codex-inspired"')
_CHAT_PRESET_READER = (
    "export function chatStylePreset(value: unknown): (typeof chatStylePresets)[number] | undefined {",
    "  switch (value) {",
    '    case "Chat view":',
    '    case "Lighthouse":',
    '      return "Chat view";',
    '    case "Terminal view":',
    *(f"    case {alias}:" for alias in _TERMINAL_ALIASES),
    '      return "Terminal view";',
    "  }",
    "}",
)


def _terminal_preset_cases(path: str) -> set[tuple[int, str]]:
    """The two saved preset labels in the exact compatibility switch; changes to the switch fail closed."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    count = len(_CHAT_PRESET_READER)
    starts = [i for i, line in enumerate(lines) if line == _CHAT_PRESET_READER[0]
              and tuple(lines[i:i + count]) == _CHAT_PRESET_READER]
    if len(starts) != 1:
        return set()
    return {(starts[0] + _CHAT_PRESET_READER.index(f"    case {alias}:") + 1, alias) for alias in _TERMINAL_ALIASES}


class PlatformNamesNoHarnessTest(unittest.TestCase):
    def test_the_platform_s_code_names_no_harness(self):
        found = []
        names = []                                                 # (the Python server's own modules: gone, step 15.12a)
        for package in MOVED_TO:                                   # and the modules stage 3 moved out of it
            if os.path.isfile(os.path.join(ROOT, package)):        # a module of its own (db.py, log.py)
                names.append(package)
            for folder, dirs, files in os.walk(os.path.join(ROOT, package)):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                names += sorted(os.path.relpath(os.path.join(folder, n), ROOT) for n in files)
        for name in names:
            path = os.path.join(ROOT, name)
            got = python_names(path) if name.endswith(".py") else []
            found += [f"{name}:{line}: {what}" for line, what in got
                      if not any(f == name and what.startswith(words) for f, words in ALLOWED)]
        # the page's script (core/, features/, the app's own files) and the TypeScript of the packages it is built on
        # (frontend/packages/: the panel kit's plain scripts, for apps' panels, aside)
        fronts = [(os.path.join(ROOT, "frontend", "compositor", "src"), (".ts", ".tsx", ".js"))] + sorted(
            (os.path.join(ROOT, "frontend", "packages", p, "src"), (".ts", ".tsx"))
            for p in os.listdir(os.path.join(ROOT, "frontend", "packages")))
        for folder, names, kinds in ((d, n, k) for front, k in fronts for d, _, n in os.walk(front)):
            for name in sorted(n for n in names if n.endswith(kinds) and ".test." not in n):
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, ROOT)
                preset_cases = _terminal_preset_cases(path) if rel == _CHAT_STYLE else set()
                found += [f"{rel}:{line}: {what}" for line, what in page_names(path, whole=True)
                          if (line, what) not in preset_cases
                          and not any(f == rel and what.startswith(words) for f, words in ALLOWED)]
        self.assertEqual(found, [], "a harness's rule in the platform: put it in its harness's class, and read it "
                                    "through a generic field (lighthouse/agents/execution/harnesses/DESIGN.md)")

    def test_it_would_be_found(self):
        """The checks themselves: what the old platform had is found; what is only words about one is not."""
        with tempfile.TemporaryDirectory() as tmp:
            mod = os.path.join(tmp, "m.py")
            with open(mod, "w") as fh:
                fh.write('"""Claude Code\'s, codex\'s."""\nfrom harness_kit import claude as claude_rules\n'
                         'if h == "codex":  # Claude Code\n    x = CODEX_HEAD\n    y = f"{a} Claude Code {b}"\n'
                         'z = "-pi"\nw = "pi"\n')
            self.assertEqual([line for line, _ in python_names(mod)], [2, 2, 3, 4, 5, 7, 2])
            page = os.path.join(tmp, "page.html")
            with open(page, "w") as fh:
                fh.write('<script>\n// codex\'s\nconst x = h === "codex" ? 1 : 2;   // Codex\nconst AGY_HEAD = 1;\n'
                         'const u = "http://x" + (h === "codex");\nconst v = `Or tell ${who} what`;  // not Claude\n'
                         'const w = `Or tell Claude what`;\n</script>\n')
            self.assertEqual([line for line, _ in page_names(page)], [3, 4, 5, 7])

    def test_only_the_two_persisted_terminal_preset_cases_are_classified(self):
        path = os.path.join(ROOT, _CHAT_STYLE)
        with open(path, encoding="utf-8") as fh:
            source = fh.read()

        def unexpected(path):
            cases = _terminal_preset_cases(path)
            return [token for line, token in page_names(path, whole=True) if (line, token) not in cases]

        self.assertEqual([token for _, token in page_names(path, whole=True)], list(_TERMINAL_ALIASES))
        self.assertEqual(len(_terminal_preset_cases(path)), 2)
        self.assertEqual(unexpected(path), [])
        alias = _TERMINAL_ALIASES[1]
        mutations = [
            (source + f"\nconst duplicate = {alias};\n", [alias]),
            (source.replace('return "Terminal view";', 'return "Chat view";'), list(_TERMINAL_ALIASES)),
            (source.replace(f"case {alias}:", f'case {alias}: use("codex");'),
             [*_TERMINAL_ALIASES, '"codex"']),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chat-style.ts")
            for changed, expected in mutations:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(changed)
                self.assertEqual(unexpected(path), expected)


TOY_HARNESS = textwrap.dedent(r'''
    import os
    from lighthouse.agents.execution.harnesses import Action, Harness, Kind, Part, Shape, ToolCall, ToolResult

    class Toy(Harness):
        """Its messages are {say}, {ask}, {look, id} (a read) and {run, id} (a shell command), {saw, id} a result."""
        name, label = "toy", "Toy"
        headless = "turn"
        session_env = ("TOY_SESSION",)
        memory_folder = r"/\.toy/memory/([^/]+)"

        def own_folders(self, env=None):
            return [os.path.join(os.environ["TOY_TMP"], ".toy")]

        def command(self, session, resume=False, model=None, permission_mode=None, fullscreen=True, instructions=None,
                    cwd=None):
            return ["--session", session, *(["--resume"] if resume else [])]

        def headless_args(self, session, resume=False, model=None, permission_mode=None, instructions=None, extra=()):
            return ["run", "--session", session, *(["--resume"] if resume else []), "-"]

        def headless_event(self, event):
            return {"ended": True, "error": event.get("why")} if event.get("kind") == "done" else None

        def items(self, history):
            return list(history)

        def read(self, items):
            out = []
            for x in items:
                if "say" in x:
                    out.append(Part(Kind.AGENT, "assistant", x["say"]))
                elif "ask" in x:
                    out.append(Part(Kind.USER, "user", x["ask"], words=x["ask"]))
                elif "look" in x:
                    out.append(Part(Kind.TOOL_CALL, "assistant", tool=ToolCall(x["id"], "look", {"file": x["look"]}, Action.READ,
                                    [x["look"]], view={"shape": Shape.READ, "title": "Look", "path": x["look"]})))
                elif "run" in x:
                    out.append(Part(Kind.TOOL_CALL, "assistant", tool=ToolCall(x["id"], "run", {"line": x["run"]}, Action.SHELL,
                                    view={"shape": Shape.SHELL, "title": "Run", "command": x["run"]})))
                elif "saw" in x:
                    out.append(Part(Kind.TOOL_RESULT, "user", x["saw"], result=ToolResult(x["id"], False, x["saw"])))
                else:
                    out.append(Part(Kind.OTHER))
            return out
''')


#: A harness of the test's own (TOY_HARNESS), named by the home's settings -- [harnesses.toy] class (DESIGN.md,
#: "Step 20c": the registry from settings) -- as one in a package of its own would be, then listed, started headless
#: (a fake ag stands in for it) and drawn, all by the platform as it is.
TOY = textwrap.dedent(r'''
    import json, os, sqlite3, sys, time
    sys.path.insert(0, sys.argv[1])
    tmp = os.environ["TOY_TMP"]                                   # Lighthouse's home (LIGHTHOUSE_HOME)
    cli = os.path.join(tmp, "toy-cli")
    with open(cli, "w") as fh:
        fh.write("#!/bin/sh\n")
    os.chmod(cli, 0o755)
    with open(os.path.join(tmp, "config.toml"), "w") as fh:           # the harness named in the home's settings
        fh.write(f'[agents]\nchat = "headless"\n\n[harnesses.toy]\nclass = "{tmp}/toy_harness.py:Toy"\n'
                 f'command = ["{cli}"]\n')
    from lighthouse.agents.knowledge.agents import agents as view_agents   # only now: as they load with the harness there
    from lighthouse.agents.knowledge.history import calls as readings, parts as view_parts
    import lighthouse
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(lighthouse.__file__)), "tests"))
    import chat_backend                                           # (a turn's files: Chat's backend's, its pages read here)
    from lighthouse.agents.execution.runtime import sessions
    from lighthouse.core import home

    out = {"listed": {"runnable": "toy" in sessions.HARNESSES, "available": sessions.available(),
                      "info": {k: view_agents.harness_info()["toy"][k] for k in ("label", "runs")}},
           "own": {"folder": os.path.join(tmp, ".toy") in readings.HARNESS_FOLDERS, "env": "TOY_SESSION" in sessions.PARENT_SESSION,
                   "memory": readings.short_path("/x/.toy/memory/long-key/notes.md", "/w")}}

    s = sessions.Sessions()                                      # started: headless, a turn by the fake ag
    sid = s.create("g", tmp, harness="toy").id
    s.send(sid, "hello")
    row = lambda: next(view_agents.session_of(x) for x in s.list() if x.agent.id == sid)
    end = time.time() + 15
    while time.time() < end and not (row()["turns"] == 1 and row()["pid"] is None):
        time.sleep(0.05)
    with open(os.environ["FAKE_AG_LOG"]) as fh:
        run = json.loads(fh.readline())
    out["started"] = {"argv": run["argv"], "stdin": run["stdin"], "turns": row()["turns"], "status": row()["status"],
                      "error": row()["last_error"]}
    s.close()

    db = os.path.join(home.HOME, "log.db")   # drawn: its events, as its hook would store them
    os.makedirs(os.path.dirname(db), exist_ok=True)
    conn = sqlite3.connect(db)
    conn.executescript("""CREATE TABLE IF NOT EXISTS event_types (event_type_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events (row_id INTEGER PRIMARY KEY, inserted_at TEXT NOT NULL, event_id TEXT, event_type_id INTEGER NOT NULL,
          payload_json TEXT NOT NULL, tokens INTEGER NOT NULL, text TEXT, counted INTEGER, p_channel);""")
    for typ, payload in [("model_call", {"kind": "turn", "harness": "toy"}), ("user_message", {"ask": "what is in a.py?"}),
                         ("tool_call", {"look": "/w/a.py", "id": "l1"}), ("tool_output", {"saw": "x = 1", "id": "l1"}),
                         ("tool_call", {"run": "ls /w", "id": "r1"}), ("tool_output", {"saw": "a.py", "id": "r1"}),
                         ("agent_message", {"say": "It sets x."})]:
        got = conn.execute("SELECT event_type_id FROM event_types WHERE name = ?", (typ,)).fetchone()
        tid = got[0] if got else conn.execute("INSERT INTO event_types (name, created_at) VALUES (?, '')", (typ,)).lastrowid
        conn.execute("INSERT INTO events (inserted_at, event_type_id, payload_json, tokens, p_channel) VALUES "
                     "('2026-11-01 08:00:00', ?, ?, 1, 'toy-1')", (tid, json.dumps(payload)))
    conn.commit()
    conn.close()
    parts = [p for typ, x in [("user_message", {"ask": "q"}), ("tool_call", {"look": "/w/a.py", "id": "l1"}),
                              ("tool_output", {"saw": "x = 1", "id": "l1"}), ("agent_message", {"say": "It sets x."})]
             for p in view_parts.parts(typ, json.dumps(x), None, harness="toy")]
    chat = chat_backend.files("g", "toy-1", cwd="/w")
    out["drawn"] = {"parts": [{k: p.get(k) for k in ("kind", "role", "text", "name", "view")} for p in parts],
                    "commands": [{k: c.get(k) for k in ("text", "output")} for c in chat["commands"]],
                    "files": [f["path"] for f in chat["files"]]}
    print(json.dumps(out))
''')

#: The fake `ag ... toy run`: its arguments and the message logged, a reply, the turn's end.
FAKE_AG = textwrap.dedent('''
    import json, os, sys
    message = sys.stdin.read()
    with open(os.environ["FAKE_AG_LOG"], "a") as log:
        log.write(json.dumps({"argv": sys.argv[1:], "stdin": message}) + "\\n")
    print(json.dumps({"kind": "say", "text": "hi"}), flush=True)
    print(json.dumps({"kind": "done"}), flush=True)
''')


class ToyHarnessTest(unittest.TestCase):
    def test_a_harness_from_outside_is_listed_started_and_drawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            for name, text in (("toy.py", TOY), ("toy_harness.py", TOY_HARNESS), ("fake_ag.py", FAKE_AG)):
                with open(os.path.join(tmp, name), "w") as fh:
                    fh.write(text)
            env = {k: v for k, v in os.environ.items() if k not in ("LIGHTHOUSE_AGENT", "LIGHTHOUSE_PLATFORM", "ANTHROPIC_BASE_URL")}
            env.update({"TOY_TMP": tmp, "LIGHTHOUSE_HOME": tmp, "FAKE_AG_LOG": os.path.join(tmp, "fake.log"),
                        "LIGHTHOUSE_STUB_HARNESS": f"{sys.executable} {os.path.join(tmp, 'fake_ag.py')}"})
            got = subprocess.run([sys.executable, os.path.join(tmp, "toy.py"), ROOT], capture_output=True, text=True,
                                 env=env, timeout=120, cwd=tmp)
            self.assertEqual(got.returncode, 0, got.stderr[-3000:])
            out = json.loads(got.stdout.strip().split("\n")[-1])
            sid = out["started"]["argv"][out["started"]["argv"].index("--session") + 1]
        self.assertEqual(out["listed"], {"runnable": True, "available": ["toy"], "info": {"label": "Toy", "runs": True}})
        self.assertEqual(out["own"], {"folder": True, "env": True, "memory": "memory/notes.md"})
        self.assertEqual(out["started"], {"argv": ["--group", "g", "toy", "run", "--session", sid, "-"], "stdin": "hello",
                                          "turns": 1, "status": "stopped", "error": None})
        self.assertEqual(out["drawn"]["parts"], [
            {"kind": "text", "role": "user", "text": "q", "name": None, "view": None},
            {"kind": "call", "role": None, "text": None, "name": "look", "view": {"shape": "read", "title": "Look", "path": "/w/a.py"}},
            {"kind": "result", "role": None, "text": "x = 1", "name": None, "view": None},
            {"kind": "text", "role": "assistant", "text": "It sets x.", "name": None, "view": None}])
        self.assertEqual(out["drawn"]["commands"], [{"text": "look a.py", "output": "x = 1"},   # by its name
                                                     {"text": "ls /w", "output": "a.py"}])
        self.assertEqual(out["drawn"]["files"], ["/w/a.py"])


if __name__ == "__main__":
    unittest.main()
