"""An agent message's type (lighthouse/agents/model/message_types.py): the marker it begins with read and taken off its
words wherever they are shown -- knowledge's parts.py, for every harness -- and the type beside them; a malformed
marker, or one not at the start, no marker. What an actor said last (`actors wait`'s reply) its persistent messages,
where it gave any; segmentation's reply of a turn the same. The TypeScript twin, @lighthouse/ui's message-types.ts, is
held to the same messages by its own test."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.policies.toolkit import segmentation, summarize
from lighthouse.agents.context.policies.toolkit.history import Entry, Turn
from lighthouse.agents.knowledge.history.parts import parts
from lighthouse.agents.model.agent import GroupId
from lighthouse.agents.model.message_types import PERSISTENT_MESSAGE, PROGRESS_UPDATE, unmarked
from lighthouse.agents.service import listing
from lighthouse.core import home as platform_home
import test_platform_files as files_test  # noqa: E402 - its group of a test's own, its events

#: (a message, its type, its words as shown) -- the same as message-types.test.ts's
CASES = [
    ("[type=persistent_message]\n\nDone: it works.", PERSISTENT_MESSAGE, "Done: it works."),
    ("  [type = progress_update] Checking the logs", PROGRESS_UPDATE, "Checking the logs"),
    ("[type=progress_update]", PROGRESS_UPDATE, ""),
    ("[type=final] x", None, "[type=final] x"),
    ("Done [type=progress_update]", None, "Done [type=progress_update]"),
    ("No marker.", None, "No marker."),
]


def claude(text):
    return json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})


def codex(text):
    return json.dumps({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})


class UnmarkedTest(unittest.TestCase):
    def test_the_marker_counts_at_the_very_start_alone_and_as_one_of_the_two(self):
        for text, typed, words in CASES:
            self.assertEqual(unmarked(text), (typed, words), text)
        self.assertEqual(unmarked(None), (None, None))


class PartsTest(unittest.TestCase):
    def test_an_agent_text_part_has_its_type_its_marker_off_whatever_its_harness(self):
        for harness, stored in (("claude", claude), ("codex", codex)):
            for text, typed, words in CASES:
                got = parts("agent_message", stored(text), text, harness=harness)
                if not words.strip():
                    self.assertEqual(got, [], (harness, text))        # the marker all it said: nothing to show
                    continue
                want = {"kind": "text", "role": "assistant", "text": words}
                if typed:
                    want["message_type"] = typed
                self.assertEqual(got, [want], (harness, text))

    def test_the_users_words_are_never_read_for_one(self):
        text = "[type=persistent_message] mine"
        stored = json.dumps({"type": "user", "message": {"role": "user", "content": text}})
        self.assertEqual(parts("user_message", stored, text, harness="claude"),
                         [{"kind": "text", "role": "user", "text": text}])


def entry(row, type_, text, is_user=False):
    return Entry(row_id=row, type=type_, text=text, payload=None, tokens=1, is_user=is_user)


class PoliciesTest(unittest.TestCase):
    def turn(self, *said):
        return Turn(index=1, entries=[entry(1, "user_message", "fix it", True),
                                      *(entry(2 + i, "agent_message", t) for i, t in enumerate(said))])

    def test_segmentation_reads_a_turns_persistent_messages_else_its_last(self):
        got = segmentation.render_turn(self.turn("[type=progress_update] Looking.", "[type=persistent_message] Fixed.",
                                                 "[type=progress_update] Tidying up."))
        self.assertIn("AGENT: Fixed.", got)
        self.assertNotIn("[type=", got)
        self.assertIn("AGENT: Two.", segmentation.render_turn(self.turn("One.", "Two.")))

    def test_summarizing_sees_the_words_without_the_marker(self):
        got = summarize.render_turn_full(self.turn("[type=progress_update] Looking.", "[type=persistent_message]"))
        self.assertIn("AGENT: Looking.", got)
        self.assertNotIn("[type=", got)
        self.assertEqual(got.count("AGENT:"), 1)                     # (the marker alone: nothing said)


class LatestTest(unittest.TestCase):
    """What an actor said in its latest turn (`actors show`'s "It said last", `actors wait`'s final reply)."""

    setUp = files_test.FilesTest.setUp
    add = files_test.FilesTest.add

    def latest_said(self, *replies, channel):
        self.add(("model_call", {"kind": "turn", "harness": "claude"}), files_test.asked("fix it"), *map(files_test.said, replies),
                 channel=channel)
        return listing.latest(GroupId("g"), channel, "").said

    def test_its_persistent_messages_where_it_gave_any_else_the_last_it_said(self):
        self.assertEqual(self.latest_said("[type=progress_update] Looking.", "[type=persistent_message] Fixed it.",
                                          "[type=progress_update] Tidying.", "[type=persistent_message] Tests pass.",
                                          "[type=progress_update] Saving a note.", channel="a"),
                         "Fixed it.\n\nTests pass.")
        self.assertEqual(self.latest_said("One.", "[type=final] Two.", channel="b"), "[type=final] Two.")
        self.assertEqual(self.latest_said("[type=progress_update] Looking.", "[type=progress_update] Still looking.",
                                          channel="c"), "Still looking.")
        self.assertTrue(os.path.exists(os.path.join(platform_home.HOME, "log.db")))


if __name__ == "__main__":
    unittest.main()
