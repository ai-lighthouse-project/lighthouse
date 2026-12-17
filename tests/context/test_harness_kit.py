"""harness_kit: each harness's rules, apart from ag -- what its calls are, what each piece of its conversation is,
what its tools do."""
import ast
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.execution import harnesses  # noqa: E402
from lighthouse.agents.execution.harnesses import Action, CallKind, Kind  # noqa: E402
from lighthouse.agents.execution.harnesses.claude.transcript import RETRY_NOTES  # noqa: E402

CLAUDE, CODEX = harnesses.get("claude"), harnesses.get("codex")


def user(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def said(text):
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def item(role, text):
    return {"type": "message", "role": role, "content": [
        {"type": "input_text" if role == "user" else "output_text", "text": text}]}


class SeparateTest(unittest.TestCase):
    #: The modules of a harness's folder that run the context manager: in its hook server, or as a policy reads its
    #: adaptor. All else of the harnesses -- each one's facts, its class, its launch, the one launch path, the stub --
    #: is the standard library's, core's (lighthouse/core: the standard library alone too), the libraries of no layer's
    #: (lighthouse/utils: shell.py, screen.py, processes, which import the standard library alone), the agent layer's model
    #: (its event types: the standard library alone), the settings' (lighthouse/agents/settings: the standard library
    #: and the model alone -- tests/test_settings_files.py -- which read the harnesses' sections, step 20c's phase 6) and
    #: its own alone (the launch path asks the context code, ag's, only inside functions, never as it is imported).
    CONTEXT_SIDE = ("adaptor.py", "hook.py")

    def test_it_imports_nothing_but_the_standard_library_and_itself(self):
        root = os.path.dirname(harnesses.__file__)
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for name in files:
                if not name.endswith(".py") or name in self.CONTEXT_SIDE:
                    continue
                path = os.path.join(folder, name)
                with open(path) as fh:
                    tree = ast.parse(fh.read())
                top_level = {id(n) for n in tree.body}
                for node in ast.walk(tree):
                    mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                        [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
                    for m in mods:
                        rel = os.path.relpath(path, root)
                        if m.startswith("lighthouse.agents.execution.harnesses") or m.split(".")[:2] in (["lighthouse", "core"],
                                                                                              ["lighthouse", "utils"]) \
                                or m.startswith("lighthouse.agents.model") or m.startswith("lighthouse.agents.settings") \
                                or m in ("lighthouse.agents.execution.model_calls.relays",
                                         "lighthouse.agents.execution.runtime.claims",
                                         "lighthouse.agents.execution.runtime.run_tokens"):
                            continue                    # (core: the standard library alone too -- the supervisor's
                            #                             client, the home's layout: the relays a launch starts
                            #                             (execution's since step 22.5a), the session a launch claims
                            #                             (execution's claims, step 22.5b), the token a launch from
                            #                             a shell mints (execution's run tokens, step 32.3a), the stub;
                            #                             the libraries of no layer: shell, screen, processes)
                        if m.startswith("lighthouse.agents.context") and id(node) not in top_level and name == "launching.py":
                            continue                    # the context code, asked as a run is launched
                        self.assertIn(m.split(".")[0], sys.stdlib_module_names, f"{rel} imports {m}")

    #: A harness's rules, its parts' modules split from its facts.py (today's harness_kit/<h>.py) at step 20c: each the
    #: rules before it in this order alone, of its own folder. Its driver (DESIGN.md, "Headless drivers": claude's and
    #: codex's) is one: its terminal part's headless protocol -- what to write to the harness run headless and what its
    #: lines mean, no I/O of its own -- reading its transcript's facts (what it asks, how a call shows), and its
    #: terminal part's `headless_driver` hands it out; so before the terminal.
    RULES = ("info", "files", "transcript", "record", "driver", "terminal")

    def test_facts_are_their_own(self):
        """Each harness's rules (RULES, its facts.py's before step 20c): the standard library, the harnesses' own base,
        the libraries of no layer (lighthouse/utils: shell, screen, processes) and the rules before it in its folder alone
        -- never its adaptor, hook, launcher or calls."""
        root = os.path.dirname(harnesses.__file__)
        seen = 0
        for folder in sorted(os.listdir(root)):
            for i, part in enumerate(self.RULES):
                path = os.path.join(root, folder, f"{part}.py")
                if not os.path.isfile(path):
                    continue
                seen += 1
                with open(path) as fh:
                    tree = ast.parse(fh.read())
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.level == 2:
                        self.assertIn(node.module, ("base", None), f"{folder}/{part}.py")
                    elif isinstance(node, ast.ImportFrom) and node.level == 1:
                        self.assertIn(node.module, self.RULES[:i], f"{folder}/{part}.py imports .{node.module}")
                    elif isinstance(node, ast.ImportFrom) and node.level:
                        self.fail(f"{folder}/{part}.py imports {'.' * node.level}{node.module}")
        self.assertGreater(seen, 10)


class ClaudeCodeTest(unittest.TestCase):
    def kinds(self, *messages):
        return [(p.kind, p.words) for p in CLAUDE.read(CLAUDE.items(list(messages)))]

    def test_the_user_s_words_as_they_typed_them(self):
        wrapped = ("The user sent a new message while you were working:\nalso b\n\nThis is how Claude Code surfaces "
                   "messages the user sends mid-turn — within the running turn.")
        self.assertEqual(self.kinds(user("hi"), user("<bash-input>ls -la</bash-input>"), user(wrapped),
                                    user('a <pasted_content id="5">long</pasted_content id="5"> b')),
                         [(Kind.USER, "hi"), (Kind.USER_COMMAND, "! ls -la"), (Kind.MID_TURN, "also b"),
                          (Kind.USER, "a\n\nlong\n\nb")])

    def test_a_typed_command_is_the_user_s_and_its_prompt_claude_code_s(self):
        typed = user("<command-message>greet</command-message>\n<command-name>/greet</command-name>\n"
                     "<command-args>Bob</command-args>")
        self.assertEqual(self.kinds(typed, user("Say hi to Bob."), said("Hi Bob")),
                         [(Kind.USER_COMMAND, "/greet Bob"), (Kind.COMMAND_PROMPT, None), (Kind.AGENT, None)])

    def test_its_own_notes_each_of_its_kind(self):
        notes = {"<system-reminder>x</system-reminder>": Kind.ENVIRONMENT,
                 "[Request interrupted by user]": Kind.INTERRUPT,
                 "Base directory for this skill: /s/greet\n\nSay hi.": Kind.SKILL,
                 "<bash-stdout>a\n</bash-stdout><bash-stderr></bash-stderr>": Kind.COMMAND_OUTPUT,
                 "<command-name>/context</command-name>\n<command-message>context</command-message>": Kind.LOCAL_COMMAND,
                 "[Image: original 1400x2400, displayed at 1167x2000.]": Kind.ATTACHMENT_NOTE,
                 "Stop hook feedback:\nnot yet": Kind.HOOK_FEEDBACK,
                 "Tool loaded.": Kind.TOOL_NOTICE, RETRY_NOTES[0]: Kind.RETRY_NOTE}
        for text, kind in notes.items():
            self.assertEqual(self.kinds(user(text)), [(kind, None)], text)
        report = user('Another Claude session sent a message:\n<agent-message from="a1b2">\n[Subagent hand-back] The '
                      'report follows:\n  Done.\n</agent-message>')
        peer = user('Another Claude session sent a message:\n<cross-session-message from="uds:/s" from-name="other">\n'
                    'hello\n</cross-session-message>')
        got = CLAUDE.read(CLAUDE.items([report, peer]))
        self.assertEqual([(p.kind, p.detail.get("from") or p.detail.get("name"), p.detail["text"]) for p in got],
                         [(Kind.AGENT_REPORT, "a1b2", "Done."), (Kind.PEER_MESSAGE, "other", "hello")])
        skill, = CLAUDE.read(CLAUDE.items([user("Base directory for this skill: /s/greet\n\nSay hi.\n\nARGUMENTS: Bob")]))
        self.assertEqual((skill.detail["name"], skill.detail["args"], skill.detail["instructions"]), ("greet", "Bob", "Say hi."))
        system, = CLAUDE.read(CLAUDE.items([{"role": "system", "content": "<task-notification><task-id>t1</task-id>"
                                                                          "<status>completed</status></task-notification>"}]))
        self.assertEqual((system.kind, system.detail["notices"][0]["id"], system.detail["notices"][0]["ended"]),
                         (Kind.TASK_NOTICE, "t1", True))

    # as Claude Code 2.1.314 sends them: the Skill tool's results, then each skill's instructions after them all, bare
    # for a bundled skill with no files of its own (artifact-diagramming), opened by the base directory for one on disk
    @staticmethod
    def skills(*loads):
        return {"role": "assistant", "content": [
            {"type": "tool_use", "id": f"t{i}", "name": "Skill", "input": {"skill": name}} for i, name in enumerate(loads)]}

    @staticmethod
    def results(*texts):
        return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": text}
                                            for i, text in enumerate(texts)]}

    def test_a_skill_the_skill_tool_loads_bare_is_claude_code_s(self):
        message = self.results("Quickstart: 3 types.", "Launching skill: artifact-diagramming")
        message["content"].append({"type": "text", "text": "Draw as the engineer ...\n\n## What to draw\n\nARGUMENTS: a map"})
        got = CLAUDE.read(CLAUDE.items([user("Draw it."), self.skills("Artifact", "artifact-diagramming"), message]))
        self.assertEqual([(p.kind, p.words) for p in got], [(Kind.USER, "Draw it."), (Kind.TOOL_CALL, None),
                                                            (Kind.TOOL_CALL, None), (Kind.TOOL_RESULT, None),
                                                            (Kind.TOOL_RESULT, None), (Kind.SKILL, None)])
        self.assertEqual({k: got[-1].detail[k] for k in ("name", "args", "instructions", "call")},
                         {"name": "artifact-diagramming", "args": "a map",
                          "instructions": "Draw as the engineer ...\n\n## What to draw", "call": "t1"})
        self.assertEqual(harnesses.claude.transcript.note_detail(got[-1].text, Kind.SKILL),       # read again, stored as a skill's
                         {"kind": Kind.SKILL, "name": "", "args": "a map", "instructions": "Draw as the engineer ...\n\n## What to draw"})
        self.assertIsNone(harnesses.claude.transcript.note_detail(got[-1].text))                  # its words alone don't say so

    def test_skills_loaded_together_each_in_the_order_of_their_results(self):
        message = self.results("Launching skill: keybindings-help", "Launching skill: greet", "Launching skill: draw")
        message["content"] += [{"type": "text", "text": "# Keybindings\n\nEdit ~/.claude/keybindings.json."},
                               {"type": "text", "text": "<system-reminder>a note</system-reminder>"},
                               {"type": "text", "text": "Base directory for this skill: /w/.claude/skills/greet\n\nSay hi."},
                               {"type": "text", "text": "(Re-invocation of /draw — the skill instructions were previously "
                                                        "loaded; the arguments or dynamic output below are new.)"},
                               {"type": "text", "text": "Skill /draw is already loaded above; instructions unchanged."}]
        got = CLAUDE.read(CLAUDE.items([self.skills("keybindings-help", "greet", "draw"), message]))[6:]
        self.assertEqual([(p.kind, p.detail.get("name"), p.detail.get("call")) for p in got],
                         [(Kind.SKILL, "keybindings-help", "t0"), (Kind.ENVIRONMENT, None, None),
                          (Kind.SKILL, "greet", "t1"), (Kind.OTHER, None, None), (Kind.SKILL, "draw", "t2")])

    def test_the_user_s_words_after_a_skill_loads_are_theirs(self):
        wrapped = ("The user sent a new message while you were working:\nalso b\n\nThis is how Claude Code surfaces "
                   "messages the user sends mid-turn — within the running turn.")
        for after, kinds in (([user(wrapped)], [(Kind.MID_TURN, "also b")]),          # written while it loaded
                             ([user("[Request interrupted by user]"), user("stop that")],  # stopped, then asked anew
                              [(Kind.INTERRUPT, None), (Kind.USER, "stop that")]),
                             ([user("hi again")], [(Kind.USER, "hi again")])):     # a turn with no answer, joined to the next
            message = self.results("Launching skill: draw")
            message["content"] += [{"type": "text", "text": "Draw it well."}] + [b for m in after for b in m["content"]]
            got = CLAUDE.read(CLAUDE.items([self.skills("draw"), message]))
            self.assertEqual([(p.kind, p.words) for p in got[2:]], [(Kind.SKILL, None)] + kinds)
        got = CLAUDE.read(CLAUDE.items([self.skills("draw"), self.results("Launching skill: draw"), said("Drawn."),
                                        user("Draw it well.")]))             # a message of its own, after the agent's: theirs
        self.assertEqual((got[-1].kind, got[-1].words), (Kind.USER, "Draw it well."))
        message = self.results("error: Unknown skill: draw")                 # no skill loaded: what follows is theirs
        message["content"][0]["is_error"] = True
        message["content"].append({"type": "text", "text": "Draw it well."})
        self.assertEqual(CLAUDE.read(CLAUDE.items([self.skills("draw"), message]))[-1].kind, Kind.USER)

    def test_a_compacted_history_s_summary_and_what_it_sends_again(self):
        summary = user("This session is being continued from a previous conversation that ran out of context. ...")
        got = CLAUDE.read(CLAUDE.items([summary, user("<system-reminder>env</system-reminder>"), user("go on"),
                                        user("<system-reminder>late</system-reminder>"), said("ok")]))
        self.assertEqual([p.kind for p in got], [Kind.COMPACTION_SUMMARY, Kind.COMPACTION_REPEAT, Kind.USER,
                                                 Kind.COMPACTION_REPEAT, Kind.AGENT])
        self.assertTrue(got[0].detail["opens"])

    def test_tool_calls_say_what_they_do_and_results_the_tasks_they_start(self):
        call = {"role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "Edit", "input": {"file_path": "/a.py", "old_string": "x"}},
            {"type": "tool_use", "id": "t2", "name": "AskUserQuestion", "input": {"questions": [
                {"question": "Which?", "header": "Pick", "options": [{"label": "A"}, {"label": "B"}]}]}},
            {"type": "tool_use", "id": "t3", "name": "ExitPlanMode", "input": {}}]}
        result = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t4", "content": "Command running in background with ID: b77. "
                                                                     "Output is being written to: /tmp/b77.output"},
            {"type": "tool_result", "tool_use_id": "t5", "content": "Successfully stopped task: b77"}]}
        edit, ask, plan, started, stopped = CLAUDE.read(CLAUDE.items([call, result]))
        self.assertEqual((edit.tool.action, edit.tool.paths, edit.tool.ask), (Action.EDIT, ["/a.py"], None))
        self.assertEqual((ask.tool.action, ask.tool.ask["kind"], [o["label"] for o in ask.tool.ask["questions"][0]["options"]]),
                         (Action.ASK, "question", ["A", "B"]))
        self.assertEqual(plan.tool.ask, {"kind": "plan", "plan": None})          # the plan is in its file, not the call
        self.assertEqual((started.result.task["kind"], started.result.task["how"], started.result.task["output"]),
                         ("command", "started", "/tmp/b77.output"))
        self.assertEqual((stopped.result.task["id"], stopped.result.task["how"]), ("b77", "stopped"))

    def test_what_each_call_is(self):
        tools = [{"name": "Read"}]
        turn = {"messages": [user("hi")], "tools": tools}
        call = CLAUDE.call("POST", "/v1/messages", {"X-Claude-Code-Session-Id": "s1", "User-Agent": "claude-cli/2.1.310 (x)"}, turn)
        self.assertEqual((call.kind, call.session, call.version), (CallKind.TURN, "s1", "2.1.310"))
        recap = {"messages": [user("hi"), said("ok"), user("The user stepped away and is coming back. Recap.")], "tools": tools}
        call = CLAUDE.call("POST", "/v1/messages", {}, recap)
        self.assertEqual((call.kind, len(call.history), len(call.own)), (CallKind.RECAP, 2, 1))
        compact = {"messages": [user("hi"), said("ok"), user("CRITICAL: Respond with TEXT ONLY. Summarize.")], "tools": tools}
        self.assertEqual(CLAUDE.call("POST", "/v1/messages", {}, compact).kind, CallKind.COMPACTION)
        self.assertEqual(CLAUDE.call("POST", "/v1/messages", {"X-Claude-Code-Agent-Id": "a"}, turn).kind, CallKind.SUBAGENT)
        self.assertEqual(CLAUDE.call("POST", "/v1/messages", {}, {"messages": [user("title?")]}).kind, CallKind.OTHER)
        self.assertIsNone(CLAUDE.call("GET", "/v1/models", {}, None))


class CodexTest(unittest.TestCase):
    def test_its_own_context_its_replies_and_its_agents_messages(self):
        reply = item("user", '<send_user_message_question_reply>\n[{"answer":"mango","question":"Which fruit?",'
                             '"questionItemId":"[\\"request_user_input_async\\",\\"c1\\",0]"}]\n</send_user_message_question_reply>')
        report = {"type": "agent_message", "author": "/root/a", "content": [{"type": "input_text", "text":
                  "Message Type: FINAL_ANSWER\nTask name: a\nSender: /root/a\nPayload:\nDone."}]}
        got = CODEX.read([item("user", "<environment_context><cwd>/w</cwd></environment_context>"), item("user", "hi"),
                          reply, report, item("user", "<turn_aborted>x</turn_aborted>")])
        self.assertEqual([(p.kind, p.words) for p in got],
                         [(Kind.ENVIRONMENT, None), (Kind.USER, "hi"), (Kind.ASK_REPLY, "Which fruit? → mango"),
                          (Kind.AGENT_REPORT, None), (Kind.INTERRUPT, None)])
        self.assertEqual((got[0].cwd, got[3].detail["from"], got[3].detail["text"]), ("/w", "/root/a", "Done."))
        # 0.164 sends its note that the turn was stopped as the developer's: still its note, by its marker
        aborted = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text":
                   "<turn_aborted>\nThe previous turn was interrupted on purpose.\n</turn_aborted>"}]}
        instructions = {"type": "message", "role": "developer", "content": [{"type": "input_text", "text": "You are Codex."}]}
        self.assertEqual([p.kind for p in CODEX.read([aborted, instructions])], [Kind.INTERRUPT, Kind.ENVIRONMENT])

    def test_after_a_compaction_what_came_before_is_sent_again(self):
        got = CODEX.read([item("user", "kept"), {"type": "compaction", "encrypted_content": "x"}, item("user", "new")])
        self.assertEqual([p.kind for p in got], [Kind.COMPACTION_REPEAT, Kind.COMPACTION_SUMMARY, Kind.USER])

    def test_compacted_on_its_own_side_its_summary_is_a_user_message_and_its_prompt_the_trigger(self):
        from lighthouse.agents.execution.harnesses.codex.transcript import LOCAL_SUMMARY
        summary = item("user", LOCAL_SUMMARY + " Here is the summary produced by the other language model:\nDid x.")
        got = CODEX.read([item("user", "kept"), summary, item("user", "new")])
        self.assertEqual([p.kind for p in got], [Kind.COMPACTION_REPEAT, Kind.COMPACTION_SUMMARY, Kind.USER])
        self.assertEqual([p.kind for p in CODEX.read([item("user", "Did x. " + LOCAL_SUMMARY)])], [Kind.USER])  # not its start
        prompt = item("user", "You are performing a CONTEXT CHECKPOINT COMPACTION.")
        history = [item("user", "<environment_context><cwd>/w</cwd></environment_context>"), item("user", "hi"),
                   item("assistant", "hello")]
        compact = CODEX.call("POST", "/v1/responses", {"x-codex-turn-metadata": '{"thread_source": "user", '
                             '"request_kind": "compaction", "compaction": {"implementation": "responses"}}'},
                             {"input": history + [prompt]})
        self.assertEqual((compact.kind, compact.history, compact.own), (CallKind.COMPACTION, history, [prompt]))
        # one whose input does not end with a user's message: no trigger to take
        bare = CODEX.call("POST", "/v1/responses", {"x-codex-turn-metadata": '{"request_kind": "compaction"}'},
                          {"input": history})
        self.assertEqual((bare.kind, bare.history, bare.own), (CallKind.COMPACTION, history, []))

    def test_its_calls_and_side_calls(self):
        ask = {"type": "function_call", "call_id": "c1", "name": "request_user_input",
               "arguments": '{"questions": [{"id": "q", "question": "Which?", "options": [{"label": "A"}]}]}'}
        call, = CODEX.read([ask])
        self.assertEqual((call.tool.id, call.tool.action, call.tool.ask["questions"][0]["question"]), ("c1", Action.ASK, "Which?"))
        body = {"input": [item("user", "hi")]}
        title = CODEX.call("POST", "/v1/responses", {"x-codex-turn-metadata": '{"thread_source": "thread_title"}',
                                                     "thread-id": "t1", "user-agent": "codex_cli_rs/0.164.0"}, body)
        self.assertEqual((title.kind, title.session, title.version), (CallKind.TITLE, "t1", "0.164.0"))
        self.assertEqual(CODEX.title(CODEX.read([item("assistant", '{"title": "Fix  the tests"}')])), "Fix the tests")
        self.assertEqual(CODEX.recap(CODEX.read([item("assistant", '{"summary": "Did x.", "next_action": "Do y."}')])),
                         "Did x.\n\nNext: Do y.")
        turn = CODEX.call("POST", "/v1/responses", {"x-codex-turn-metadata": '{"thread_source": "user"}',
                                                    "user-agent": "codex-tui/0.164.0 (Mac OS 15.7.9; arm64) xterm-256color "
                                                                  "(codex-tui; 0.164.0)"}, body)
        self.assertEqual((turn.kind, turn.version), (CallKind.TURN, "0.164.0"))    # its terminal's User-Agent


class DerivedTest(unittest.TestCase):
    """What an answer's and a call's pieces say besides the conversation (`derived`), keyed by the harness's own ids."""

    def facts(self, *messages, history=None):
        return [(f.type, f.key, f.data) for f in CLAUDE.derived(CLAUDE.read(CLAUDE.items(list(messages))), 100.0, history)]

    def test_what_an_answer_asks_and_what_its_result_says_of_it(self):
        ask = {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "AskUserQuestion", "input": {
            "questions": [{"question": "Which?", "header": "Pick", "options": [{"label": "A"}, {"label": "B"}]}]}}]}
        [(typ, key, data)] = self.facts(ask)
        self.assertEqual((typ, key, data["call"], data["kind"], data["async"]), ("asked", "t1", "t1", "question", False))
        self.assertEqual([o["label"] for o in data["questions"][0]["options"]], ["A", "B"])
        answered = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": 'User has answered: "Which?"="B"'}]}
        # Esc, as Claude Code 2.1.311 sends it on (saved from a live session): the call rejected, and its note
        dismissed = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                                                  "content": "The user doesn't want to proceed with this tool use. The tool "
                                                             "use was rejected (eg. if it was a file edit, the new_string was "
                                                             "NOT written to the file). STOP what you are doing and wait for "
                                                             "the user to tell you how to proceed."},
                                                 {"type": "text", "text": "[Request interrupted by user for tool use]"}]}
        self.assertEqual([(t, d["how"]) for t, _, d in self.facts(ask, answered) if t == "ask_settled"], [("ask_settled", "answered")])
        self.assertEqual([(t, d["how"]) for t, _, d in self.facts(ask, dismissed) if t == "ask_settled"], [("ask_settled", "dismissed")])

    def test_a_plan_sent_back_with_what_to_change_is_answered(self):
        # "Tell Claude what to change", as Claude Code 2.1.311 sends it on (saved from a live session): rejected, no note,
        # and its turn goes on with the reader's words
        ask = {"role": "assistant", "content": [{"type": "tool_use", "id": "t2", "name": "ExitPlanMode", "input": {}}]}
        change = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2", "is_error": True,
                                               "content": "The user doesn't want to proceed with this tool use. The tool use "
                                                          "was rejected (eg. if it was a file edit, the new_string was NOT "
                                                          "written to the file). To tell you how to proceed, the user said:\n"
                                                          "Append the word ciao instead of bye"}]}
        [(_, _, data)] = [f for f in self.facts(ask, change) if f[0] == "ask_settled"]
        self.assertEqual(data["how"], "answered")
        self.assertIn("ciao", data["result"])

    def test_a_plan_s_text_from_the_file_it_wrote(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, ".claude", "plans", "p.md")
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as fh:
                fh.write("## Plan\n1. Do it")
            wrote = {"role": "assistant", "content": [{"type": "tool_use", "id": "w1", "name": "Write",
                                                       "input": {"file_path": path, "content": "draft"}}]}
            ask = {"role": "assistant", "content": [{"type": "tool_use", "id": "t9", "name": "ExitPlanMode", "input": {}}]}
            [(_, _, data)] = self.facts(ask, history=[wrote, {"role": "user", "content": "ok"}])
            self.assertEqual((data["kind"], data["plan"]), ("plan", "## Plan\n1. Do it"))     # as it is now
            os.remove(path)
            [(_, _, data)] = self.facts(ask, history=[wrote])
            self.assertEqual(data["plan"], "draft")                                            # as that write had it

    def test_tasks_started_stopped_noticed_and_handed_back(self):
        calls = {"role": "assistant", "content": [
            {"type": "tool_use", "id": "c1", "name": "Bash", "input": {"command": "sleep 99", "description": "Wait a while",
                                                                        "run_in_background": True}},
            {"type": "tool_use", "id": "c2", "name": "TaskStop", "input": {"task_id": "b2"}}]}
        results = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "c1", "content": "Command running in background with ID: b1. "
                                                                     "Output is being written to: /tmp/b1.output"},
            {"type": "tool_result", "tool_use_id": "c2", "content": "Successfully stopped task: b2"},
            {"type": "text", "text": "<task-notification>\n<task-id>b3</task-id>\n<status>completed</status>\n</task-notification>"},
            {"type": "text", "text": "<task-notification>\n<task-id>m1</task-id>\n<event>line 4 matched</event>\n</task-notification>"}]}
        got = self.facts(calls, results)
        self.assertEqual([(t, k, d) for t, k, d in got if t == "task_started"],
                         [("task_started", "b1.c1", {"task": "b1", "kind": "command", "how": "started", "label": "Wait a while",
                                                     "output": "/tmp/b1.output", "call": "c1"})])
        self.assertEqual({(d["task"], d["status"]) for t, _, d in got if t == "task_ended"}, {("b2", "stopped"), ("b3", "completed")})
        self.assertEqual([(d["task"], d["event"]) for t, _, d in got if t == "task_activity"], [("m1", "line 4 matched")])
        self.assertEqual(self.facts(calls, results), got)                      # read again: the same facts, the same keys
        self.assertEqual(CODEX.derived(CODEX.read([item("assistant", "hi")]), 1.0), [])   # codex's are in its record

    def test_a_call_claude_code_moved_to_the_background_is_a_task_of_its_own(self):
        """(2.1.341) An MCP call Claude Code moved to the background itself -- at once, for a message sent while it ran,
        or once it ran 120 s -- is a background task of kind "call", named by its tool and what it said it was for;
        words that only quote such a result start nothing."""
        calls = {"role": "assistant", "content": [
            {"type": "tool_use", "id": "c1", "name": "mcp__ag-apps__browser_wait", "input": {
                "until": [{"js": "!document.body.innerText.includes('Exporting')"}], "seconds": 150,
                "says": "the export to finish"}},
            {"type": "tool_use", "id": "c2", "name": "mcp__ag-apps__lighthouse_exec", "input": {
                "code": "print(1)", "description": "Run the tests"}},
            {"type": "tool_use", "id": "c3", "name": "mcp__ag-apps__browser_snapshot", "input": {}},
            {"type": "tool_use", "id": "c4", "name": "Bash", "input": {"command": "grep moved log"}}]}
        results = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "c1", "content": [{"type": "text", "text":
                'MCP tool "ag-apps/browser_wait" was moved to the background as task kq3m8x1zt so that a message that '
                "arrived while it was running can reach you; it was not interrupted and keeps running; you'll receive a "
                'notification with the result when it completes. To stop it, use TaskStop with task_id "kq3m8x1zt".'}]},
            {"type": "tool_result", "tool_use_id": "c2", "content":
                'MCP tool "ag-apps/lighthouse_exec" is still running after 120s. It was moved to the background as task '
                "kd7w2p5re and keeps running; you'll receive a notification with the result when it completes."},
            {"type": "tool_result", "tool_use_id": "c3", "content":
                'MCP tool "ag-apps/browser_snapshot" is still running after 120s. It was moved to the background as task '
                "q1 and keeps running."},
            {"type": "tool_result", "tool_use_id": "c4", "content":
                'log: MCP tool "ag-apps/browser_wait" was moved to the background as task q2'}]}
        got = [(k, d["task"], d["kind"], d["label"]) for t, k, d in self.facts(calls, results) if t == "task_started"]
        self.assertEqual(got, [("kq3m8x1zt.c1", "kq3m8x1zt", "call", "browser_wait: the export to finish"),
                               ("kd7w2p5re.c2", "kd7w2p5re", "call", "lighthouse_exec: Run the tests"),
                               ("q1.c3", "q1", "call", "browser_snapshot")])

    def test_one_notice_is_one_end_however_often_claude_code_writes_it(self):
        """Claude Code writes a task's notice three times in its record -- queued, taken off its queue, delivered as a
        queued_command -- and a call carries it once more: each keyed by the task and the notice's words, so the log
        keeps one end (four task_ended for one end, before)."""
        from lighthouse.agents.execution.harnesses.claude import record as claude_record
        note = ("<task-notification>\n<task-id>kq3m8x1zt</task-id>\n<status>completed</status>\n<summary>MCP task "
                "kq3m8x1zt (ag-apps/browser_wait) completed.</summary>\n<result>\nMet after 41.0 s.\n</result>\n"
                "</task-notification>")
        stamp = "2026-12-10T17:45:20.563Z"
        lines = [{"type": "queue-operation", "operation": "enqueue", "timestamp": stamp, "sessionId": "s", "content": note},
                 {"type": "queue-operation", "operation": "remove", "timestamp": stamp, "sessionId": "s", "content": note},
                 {"type": "attachment", "timestamp": stamp, "uuid": "u1", "parentUuid": "u0", "isSidechain": False,
                  "attachment": {"type": "queued_command", "prompt": note}}]
        from lighthouse.agents.execution.harnesses import records
        record = claude_record.Record("s")
        ends = [f for n, line in enumerate(lines) for f in record.take(json.dumps(line).encode(), f"s.jsonl:{n * 100}")
                if f.type == "task_ended"]
        carried = {"role": "user", "content": [{"type": "text", "text": "[SYSTEM NOTIFICATION - NOT USER INPUT]\n" + note}]}
        made = CLAUDE.derived(CLAUDE.read(CLAUDE.items([{"role": "assistant", "content": "ok"}, carried])), 100.0)
        derived = [records.derived(f)["id"] for f in made if f.type == "task_ended"]
        stored = [records.fact(f, "/x/projects/-w/s.jsonl")["id"] for f in ends]     # as the log keeps each: one id
        self.assertEqual(len(stored), 3)
        self.assertEqual(set(stored) | set(derived), {stored[0]})
        keys = [f.key for f in ends]
        other = note.replace("Met after 41.0 s.", "Met after 3.0 s.")              # another end of it: another fact
        [again] = [f.key for f in record.take(json.dumps(dict(lines[0], content=other)).encode(), "s.jsonl:900")]
        self.assertNotEqual(again, keys[0])

    def test_a_stand_in_s_background_command_says_whether_it_is_waited_on(self):
        """The stand-in Bash's own field, `waited_on` (machine.py's WAITED_ON), on the task's start as its call gave it --
        left out where the call did not say, or said it as no boolean."""
        calls = {"role": "assistant", "content": [
            {"type": "tool_use", "id": "s1", "name": "mcp__machine__Bash", "input": {
                "command": "python3 serve.py", "description": "Serve the preview", "run_in_background": True,
                "waited_on": False}},
            {"type": "tool_use", "id": "t1", "name": "mcp__machine__Bash", "input": {
                "command": "npm test", "description": "Run the tests", "run_in_background": True, "waited_on": True}},
            {"type": "tool_use", "id": "u1", "name": "mcp__machine__Bash", "input": {
                "command": "make", "description": "Build", "run_in_background": True, "waited_on": "yes"}}]}
        results = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c, "content": f"Command running in background with ID: b{c}. "
                                                                   f"Output is being written to: /tmp/b{c}.output"}
            for c in ("s1", "t1", "u1")]}
        got = {d["task"]: d.get("waited_on", "left out") for t, _, d in self.facts(calls, results) if t == "task_started"}
        self.assertEqual(got, {"bs1": False, "bt1": True, "bu1": "left out"})

    def test_its_task_tools_change_its_own_list_once_their_results_come_back(self):
        """(step 30) TaskCreate adds an item, its id from the result; TaskUpdate changes one by its id; TodoWrite sets
        the whole list -- each once its result came back with no error; a call with no result yet, or a refused one,
        changes nothing."""
        calls = {"role": "assistant", "content": [
            {"type": "tool_use", "id": "c1", "name": "TaskCreate", "input": {"subject": "Write the  parser",
                                                                              "activeForm": "Writing the parser"}},
            {"type": "tool_use", "id": "c2", "name": "TaskUpdate", "input": {"taskId": "3", "status": "in_progress"}},
            {"type": "tool_use", "id": "c3", "name": "TodoWrite", "input": {"todos": [
                {"content": "A", "status": "completed", "activeForm": "Doing A"}, {"content": "B", "status": "odd"}]}},
            {"type": "tool_use", "id": "c4", "name": "TaskUpdate", "input": {"taskId": "9", "status": "completed"}},
            {"type": "tool_use", "id": "c5", "name": "TaskCreate", "input": {"subject": "Never answered"}}]}
        results = {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "c1", "content": "Task #3 created successfully: Write the parser"},
            {"type": "tool_result", "tool_use_id": "c2", "content": "Updated task #3 status"},
            {"type": "tool_result", "tool_use_id": "c3", "content": "Todos have been modified successfully."},
            {"type": "tool_result", "tool_use_id": "c4", "content": "Task not found", "is_error": True}]}
        backwards = {"role": "user", "content": list(reversed(results["content"]))}   # (ended in another order)
        self.assertEqual([k for t, k, _ in self.facts(calls, backwards) if t == "todos"], ["todos.c1", "todos.c2", "todos.c3"])
        got = [(k, d) for t, k, d in self.facts(calls, results) if t == "todos"]
        self.assertEqual(got, [
            ("todos.c1", {"op": "add", "item": {"id": "3", "text": "Write the parser", "active_form": "Writing the parser",
                                                "status": "pending"}, "done_cleared_after": 5.0}),
            ("todos.c2", {"op": "update", "id": "3", "status": "in_progress"}),
            ("todos.c3", {"op": "set", "items": [{"id": "1", "text": "A", "active_form": "Doing A", "status": "completed"},
                                                 {"id": "2", "text": "B", "active_form": None, "status": "pending"}]})])


class RunTest(unittest.TestCase):
    """Each harness started in a terminal (`command`), as the platform starts it."""

    def test_claude_code_s_options(self):
        self.assertEqual(CLAUDE.command("s1", permission_mode="auto", model="sonnet"),
                         ["--permission-mode", "auto", "--model", "sonnet", "--session-id", "s1"])
        self.assertEqual(CLAUDE.command("s1", resume=True, permission_mode="plan"), ["--permission-mode", "plan", "--resume", "s1"])
        self.assertEqual(CLAUDE.models(), {"models": [], "default": None})                               # its own default

    def test_codex_s_options(self):
        off = ["-c", "check_for_update_on_startup=false"]      # its update check off: no update menu holds its messages
        self.assertEqual(CODEX.command("t1", permission_mode="auto", model="gpt-x", fullscreen=False),
                         [*off, "-m", "gpt-x", "--approve-for-me", "--no-alt-screen"])
        self.assertEqual(CODEX.command("t1", resume=True, permission_mode="manual"), [*off, "resume", "t1"])  # it asks
        self.assertNotIn("check_for_update_on_startup=false", CODEX.headless_args("t1"))  # (its app server shows none)


class LookTest(unittest.TestCase):
    """What a reader of a harness's sessions shows of it, and how its terminal behaves: each harness's own, so the
    platform names none of them."""

    def test_every_harness_has_a_name_for_a_person_and_a_mark(self):
        import xml.etree.ElementTree as ET
        self.assertEqual(list(harnesses.HARNESSES), ["claude", "codex", "antigravity", "pi", "opencode"])
        for name, h in harnesses.HARNESSES.items():
            self.assertEqual(h.name, name)
            self.assertTrue(h.label, name)
            root = ET.fromstring(h.mark())                       # an SVG, whole
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg", name)
            self.assertEqual(root.get("viewBox"), "0 0 24 24", name)
        self.assertEqual(harnesses.DEFAULT, "claude")

    def test_the_harnesses_a_session_starts_on_say_how_to_run_them(self):
        self.assertEqual(harnesses.runnable(), ["claude", "codex", "antigravity"])
        self.assertFalse(harnesses.get("pi").runs_in_terminal)                       # its rules are its adaptor's
        self.assertEqual(harnesses.get("pi").read_one({"role": "user", "content": "hi"})[0].kind, Kind.OTHER)

    def test_each_terminal_s_screen_its_ids_and_its_esc(self):
        agy = harnesses.get("antigravity")
        self.assertEqual((CLAUDE.fullscreen, CODEX.fullscreen, agy.fullscreen), (True, False, True))
        self.assertEqual(CLAUDE.screen_env(False), {"CLAUDE_CODE_DISABLE_ALTERNATE_SCREEN": "1"})
        self.assertEqual(CLAUDE.screen_env(True), {"CLAUDE_CODE_DISABLE_ALTERNATE_SCREEN": None})   # unset
        self.assertEqual(CODEX.screen_env(False), {})                  # its own option says it (`command`)
        self.assertEqual([h.picks_session_id for h in (CLAUDE, CODEX, agy)], [False, True, True])
        self.assertEqual([h.esc_takes_back for h in (CLAUDE, CODEX, agy)], [True, False, False])

    def test_how_its_terminal_says_a_turn_stopped_short(self):
        self.assertEqual(CLAUDE.stopped_says["error_status"].format(status=529), "API Error: 529")
        self.assertEqual(CODEX.stopped_says["reasons"]["budget_limited"], "Goal budget reached - the turn was stopped.")
        for h in harnesses.HARNESSES.values():
            self.assertTrue({"lead", "interrupted", "error"} <= set(h.stopped_says), h.name)


class ReadOneTest(unittest.TestCase):
    """A stored piece read on its own, with all a reader draws from it -- whichever harness's."""

    def test_an_attachment_a_script_s_calls_and_a_kind_its_neighbours_decided(self):
        [img] = CLAUDE.read_one({"role": "user", "content": [{"type": "image", "source": {}}]})
        self.assertEqual((img.attachment, img.text), ("image", "[image]"))
        [doc] = CLAUDE.read_one({"role": "user", "content": [{"type": "document", "source": {}}]})
        self.assertEqual(doc.attachment, "document")
        [script] = CODEX.read_one({"type": "custom_tool_call", "call_id": "x", "name": "exec",
                                   "input": 'await tools.exec_command({cmd: "ls"}); await tools.view_image(p)'})
        self.assertEqual([(c.name, c.input, c.action) for c in script.tool.calls],
                         [("exec_command", {"cmd": "ls"}, Action.SHELL), ("view_image", None, Action.READ)])
        bare = {"role": "user", "content": [{"type": "text", "text": "Draw it plainly."}]}
        self.assertEqual(CLAUDE.read_one(bare)[0].kind, Kind.USER)                        # alone: the user's words
        [skill] = CLAUDE.read_one(bare, Kind.SKILL)                                       # stored as a skill's
        self.assertEqual((skill.kind, skill.words, skill.detail["instructions"]), (Kind.SKILL, None, "Draw it plainly."))
        self.assertEqual(CODEX.read_one({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "hi"}]},
                                        Kind.SKILL)[0].kind, Kind.USER)                   # a harness whose neighbours decide none


class WordsTest(unittest.TestCase):
    def test_a_message_s_words_whichever_harness_s_wrapper(self):
        self.assertEqual(harnesses.words("<bash-input>ls</bash-input>"), (Kind.USER_COMMAND, "! ls"))


if __name__ == "__main__":
    unittest.main()
