"""What an agent made for the user to look at, as the agent layer reads it in its messages
(lighthouse/agents/knowledge/history/artifacts.py): each source a finder -- claude.ai's artifacts, by the answers of the
artifacts MCP server's tools, of the built-in tool before it and of the docs server, whatever the harness or the MCP
prefix; a ```html block an agent's reply draws live, and only one that draws -- and `_read` putting them on the parts
that say them, as `artifacts`. The html blocks' cases are the ones Chat's markdown is held to
(frontend/packages/ui/src/html-artifacts.cases.json)."""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.knowledge.history import artifacts  # noqa: E402
from lighthouse.agents.knowledge.history import events  # noqa: E402
from lighthouse.agents.execution import harnesses  # noqa: E402

#: Claude Code's rules: what its own Artifact tool published is its harness's to read (its class's `published`).
CLAUDE = harnesses.get("claude")

CASES = os.path.join(ROOT, "frontend", "packages", "ui", "src", "html-artifacts.cases.json")
URL = "https://claude.ai/artifact/PY6pvhQbA3y95JFVp1rkod"
SLUG = "b680b2ae-c090-4ded-9645-846f6e2db4a4"
#: The artifacts MCP server's answer to a publish, as stored: its JSON, then a note to the agent.
PUBLISHED = json.dumps({"contract": "0.0.0", "history": ["1796328478-a79d"], "icon": "MapPin", "read": "owner", "seq": 1,
                        "slug": SLUG, "title": "Platform file map", "url": URL, "version": "1796328478-a79d"}) \
    + "\nOnce this session's watch on this artifact connects, ..."


def result(text, error=False):
    return {"kind": "result", "id": "t1", "text": text, **({"error": True} if error else {})}


def reply(text):
    return {"kind": "text", "role": "assistant", "text": text}


class PublishedTest(unittest.TestCase):
    """claude.ai's artifacts, by what each tool's answer says."""

    def test_the_mcp_server_s_publish_made_then_changed_by_its_slug(self):
        made = artifacts.found(result(PUBLISHED), {"name": "mcp__claude-artifacts__publish_files",
                                                   "input": {"title": "Platform file map", "files": []}})
        self.assertEqual(made, [{"kind": "page", "key": SLUG, "title": "Platform file map", "action": "made",
                                 "version": "1796328478-a79d", "show": {"url": URL}}])
        again = artifacts.found(result(PUBLISHED), {"name": "mcp__claude-artifacts__publish_files",
                                                    "input": {"slug": SLUG, "base_version": "1"}})
        edited = artifacts.found(result(PUBLISHED), {"name": "claude-artifacts.edit_version", "input": {"slug": SLUG}})
        self.assertEqual([a["action"] for a in again + edited], ["changed", "changed"])
        self.assertEqual({a["key"] for a in made + again + edited}, {SLUG})

    def test_an_mcp_answer_kept_whole_and_its_json_text(self):
        wrapped = json.dumps({"content": [{"type": "text", "text": PUBLISHED}]})
        got = artifacts.found(result(wrapped), {"name": "mcp__claude-artifacts__publish_version", "input": "{}"})
        self.assertEqual([(a["key"], a["show"]) for a in got], [(SLUG, {"url": URL})])

    def test_deleted_by_its_slug(self):
        got = artifacts.found(result(json.dumps({"deleted": True})),
                              {"name": "mcp__claude-artifacts__delete_artifact", "input": {"slug": SLUG}})
        self.assertEqual(got, [{"kind": "page", "key": SLUG, "title": "", "action": "deleted", "version": None,
                                "show": {"url": None}}])

    def test_the_built_in_tool_s_words(self):
        file = "/tmp/s/page/index.html"
        made = artifacts.found(result(f"Published {file} at {URL} (Version 1, version id 1792879065-1746) No icon"),
                               {"name": "Artifact", "input": {"action": "publish", "file_path": file}}, CLAUDE)
        titled = artifacts.found(result(f"Published {file} at {URL} (Version 1, version id 1-a)"),
                                 {"name": "Artifact", "input": {"file_path": file, "title": "The audit"}}, CLAUDE)
        changed = artifacts.found(result(f"Updated the Artifact at {URL} (Version 2, version id 1794088862-c4bd) with "
                                         f"/tmp/s/project/canvas.json (served at ...)"),
                                  {"name": "Artifact", "input": {"url": URL}}, CLAUDE)
        typed = artifacts.found(result(f"Created a new Artifact at {URL} (version 1794088584-5a07) from the Artifact "
                                       f"type https://claude.ai/artifact/QKN21svewxgyPb6SYRqWnd (release 1-b)."),
                                {"name": "Artifact", "input": {"type_url": "x", "title": "Task rail"}}, CLAUDE)
        gone = artifacts.found(result(f"Artifact deleted: {URL}. Its link no longer works"),
                               {"name": "Artifact", "input": {"action": "delete", "url": URL}}, CLAUDE)
        self.assertEqual([(a["key"], a["title"], a["action"], a["version"])
                          for a in made + titled + changed + typed + gone], [
            (URL, "index.html", "made", "1792879065-1746"), (URL, "The audit", "made", "1-a"),
            (URL, "canvas.json", "changed", "1794088862-c4bd"), (URL, "Task rail", "made", "1794088584-5a07"),
            (URL, "", "deleted", None)])
        # another harness's rules, or none: its words are no other harness's tool's
        self.assertEqual(artifacts.found(result(f"Artifact deleted: {URL}."), {"name": "Artifact", "input": {}},
                                         harnesses.get("codex")), [])
        self.assertEqual(artifacts.found(result(f"Artifact deleted: {URL}."), {"name": "Artifact", "input": {}}), [])

    def test_a_doc_made_by_the_docs_server(self):
        answer = json.dumps({"verdict": "allow", "acks": [], "created": {"minted": "d8010176"},
                             "frame": {"slug": "d8010176-d3fd", "url": "https://claude.ai/artifact/Tg3G9mE1eivRCMnz1ohgmD"}})
        call = {"name": "mcp__claude_ai_Claude_Docs__batch",
                "input": {"container": {"kind": "project", "create": {"name": "Harnesses as events: design"}}}}
        self.assertEqual(artifacts.found(result(answer), call), [
            {"kind": "doc", "key": "d8010176-d3fd", "title": "Harnesses as events: design", "action": "made",
             "version": None, "show": {"url": "https://claude.ai/artifact/Tg3G9mE1eivRCMnz1ohgmD"}}])

    def test_none_from_a_failed_call_another_tool_or_an_answer_that_only_names_a_link(self):
        publish = {"name": "mcp__claude-artifacts__publish_files", "input": {}}
        self.assertEqual(artifacts.found(result(PUBLISHED, error=True), publish), [])
        self.assertEqual(artifacts.found(result(PUBLISHED), {"name": "mcp__claude-artifacts__get_artifact",
                                                             "input": {"slug": SLUG}}), [])
        self.assertEqual(artifacts.found(result(f"Opened the Artifact at {URL} for the user."),
                                         {"name": "Artifact", "input": {"action": "open"}}, CLAUDE), [])
        self.assertEqual(artifacts.found(result("not json"), publish), [])
        self.assertEqual(artifacts.found(result(PUBLISHED), None), [])


class HtmlPagesTest(unittest.TestCase):
    """A ```html block an agent's reply draws live, by the cases Chat's markdown is held to, and only one that draws."""

    def test_the_cases_chat_holds_to(self):
        with open(CASES, encoding="utf-8") as fh:
            cases = json.load(fh)["cases"]
        for c in cases:
            with self.subTest(c["name"]):
                self.assertEqual(artifacts.live_blocks(c["text"]), c["live"])
                got = artifacts.found(reply(c["text"]))
                self.assertEqual([(a["show"]["index"], a["title"]) for a in got],
                                 [(v["index"], v["title"]) for v in c["visualizations"]])
                self.assertTrue(all(a["kind"] == "html" and a["action"] == "made" for a in got))

    def test_the_same_page_the_same_key_another_page_another(self):
        page = "```html\n<svg><rect/></svg>\n```"
        one, two = artifacts.found(reply(page)), artifacts.found(reply("Again:\n\n" + page))
        other = artifacts.found(reply("```html\n<svg><circle/></svg>\n```"))
        self.assertEqual(one[0]["key"], two[0]["key"])
        self.assertNotEqual(one[0]["key"], other[0]["key"])

    def test_only_an_agent_s_reply(self):
        page = "```html\n<svg><rect/></svg>\n```"
        for part in ({"kind": "text", "role": "user", "text": page}, {"kind": "thinking", "text": page},
                     {"kind": "note", "name": "x", "text": page}, result(page)):
            self.assertEqual(artifacts.found(part, {"name": "Bash", "input": {}}), [], part["kind"])


class _Kept:
    """events.py's _Calls as `_read` asks it: the calls it was given, found by their ids."""

    def __init__(self):
        self.kept = {}

    def waited(self, _rules, _call, _row):
        return None                                  # (no call here waits on another's work)

    def take(self, part, _row):
        self.kept[part["id"]] = {"id": part["id"], "name": part.get("name") or "", "input": part.get("input"),
                                 "view": {}}

    def find(self, cid, row):
        return self.kept.get(cid)


class ReadTest(unittest.TestCase):
    """`_read` puts each part's artifacts on it, and none where none."""

    def test_on_the_result_and_the_reply_that_say_them(self):
        parts = [reply("Published it, and here is the plot:\n\n```html\n<svg><title>Plot</title></svg>\n```"),
                 {"kind": "call", "id": "t1", "name": "mcp__claude-artifacts__publish_files", "input": {"title": "T"}},
                 dict(result(PUBLISHED)),
                 {"kind": "call", "id": "t2", "name": "Bash", "input": {"command": "ls"}},
                 {"kind": "result", "id": "t2", "text": "a.txt"},
                 {"kind": "thinking", "text": "```html\n<svg/>\n```"}]
        events._read("agent_message", parts, {}, None, "claude", _Kept(), 10)
        self.assertEqual([[a["kind"] for a in p.get("artifacts", [])] for p in parts],
                         [["html"], [], ["page"], [], [], []])
        self.assertNotIn("artifacts", parts[4])


if __name__ == "__main__":
    unittest.main()
