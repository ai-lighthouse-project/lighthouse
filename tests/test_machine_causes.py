"""What a machine's failed link says, made plain (lighthouse/core/machines/causes.py; DESIGN.md, "Step 25", 1,
"Trouble"): the lines of a try's words kept, from the first that says what went wrong, capped, what looks like a secret
cut out and a path kept; the cause named in plain words -- gcloud's lapsed login, and its failed name lookup, which also
says "a problem refreshing your current auth tokens", told apart."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core.machines import causes  # noqa: E402

LAPSED = """attach 4112: starting
ERROR: (gcloud.compute.ssh) There was a problem refreshing your current auth tokens: Reauthentication failed. cannot prompt during non-interactive execution.
Please run:

  $ gcloud auth login

to obtain new credentials.

If you have already logged in with a different account, run:

  $ gcloud config set account ACCOUNT

to select an already authenticated account to use.
"""

NO_DNS = ("ERROR: (gcloud.compute.ssh) There was a problem refreshing your current auth tokens: "
          "HTTPSConnectionPool(host='oauth2.googleapis.com', port=443): Max retries exceeded with url: /token "
          "(Caused by NameResolutionError(\"HTTPSConnection(host='oauth2.googleapis.com', port=443): Failed to resolve "
          "'oauth2.googleapis.com' ([Errno 8] nodename nor servname provided, or not known)\"))\n")


class SaidTest(unittest.TestCase):
    def test_from_the_first_line_that_says_what_went_wrong(self):
        said = causes.said(LAPSED)
        self.assertTrue(said.startswith("ERROR: (gcloud.compute.ssh)"), said)
        self.assertNotIn("attach 4112", said)
        self.assertLessEqual(len(said.splitlines()), causes.SAID_LINES)
        self.assertNotIn("\n\n", said)                                   # (blank lines dropped)

    def test_capped(self):
        said = causes.said("error: " + "x " * 2000 + "\n" + "\n".join(f"line {i}" for i in range(50)))
        self.assertLessEqual(len(said), causes.SAID_CHARS + 1)
        self.assertLessEqual(len(said.splitlines()), causes.SAID_LINES)

    def test_with_no_line_of_trouble_its_last_lines(self):
        said = causes.said("\n".join(f"line {i}" for i in range(20)))
        self.assertEqual(said.splitlines()[-1], "line 19")
        self.assertEqual(len(said.splitlines()), causes.SAID_LINES)

    def test_nothing_said(self):
        self.assertEqual(causes.said(""), "")
        self.assertEqual(causes.said("\n  \n"), "")

    def test_a_token_cut_out_a_path_kept(self):
        token = "ya29.a0AfB_byC3x9Q2kLmN8pR4sT6vW1yZ0aB2cD4eF6gH8iJ0kL2mN4oP6"
        said = causes.said(f"ERROR: bad token {token}\nurl: /compute/v1/projects/llm-txt-db/zones/us-central1-f/"
                           "instances/instance-20260409-175156?alt=json\n")
        self.assertNotIn(token, said)
        self.assertIn("…", said)
        self.assertIn("/compute/v1/projects/llm-txt-db/zones/us-central1-f/instances/instance-20260409-175156", said)


class HintTest(unittest.TestCase):
    def test_gcloud_s_login_lapsed(self):
        self.assertIn("gcloud auth login", causes.hint(LAPSED))

    def test_a_failed_name_lookup_is_not_a_lapsed_login(self):
        hint = causes.hint(NO_DNS)
        self.assertIn("gcloud's servers: its network or DNS is down", hint)
        self.assertNotIn("gcloud auth login", hint)

    def test_a_machine_s_name_not_found(self):
        hint = causes.hint("ssh: Could not resolve hostname nosuchhost.invalid: nodename nor servname provided")
        self.assertIn("its name may be wrong", hint)

    def test_others_known(self):
        for words, part in (("Permission denied (publickey).", "SSH key"),
                            ("Host key verification failed.", "host key"),
                            ("ssh: connect to host 10.0.0.9 port 22: Connection refused", "SSH server"),
                            ("Read from remote host 34.134.129.53: Operation timed out", "did not answer"),
                            ("bash: python3: command not found", "python3"),
                            ("Error response from daemon: No such container: sbx-7", "container is gone")):
            self.assertIn(part, causes.hint(words) or "", words)

    def test_gcloud_s_causes_only_for_gcloud_s_words(self):
        # (a container's or an SSH server's trouble is no gcloud VM's: its words name neither gcloud nor its servers)
        stopped = "Error response from daemon: Container 3f2a9c is not running"
        self.assertIn("container is stopped", causes.hint(stopped) or "")
        self.assertNotIn("VM", causes.hint(stopped) or "")
        self.assertIsNone(causes.hint("bash: line 1: /home/u/.lighthouse-node/bin/start: was not found"))
        self.assertIsNone(causes.hint("urllib3.exceptions.NameResolutionError: Failed to resolve 'example.org'"))
        self.assertIn("cannot find that VM", causes.hint(
            "ERROR: (gcloud.compute.ssh) Could not fetch resource:\n - The resource "
            "'projects/p/zones/z/instances/vm' was not found") or "")

    def test_this_machine_said_as_where_lighthouse_runs(self):
        here = "this Mac" if sys.platform == "darwin" else "this machine"
        self.assertEqual(causes.HERE, here)
        self.assertIn(f"refused {here}'s SSH key", causes.hint("Permission denied (publickey).") or "")
        self.assertTrue((causes.hint(NO_DNS) or "").startswith(here[0].upper() + here[1:]))

    def test_by_how_it_ended_too(self):
        self.assertIn("gcloud is not installed",
                      causes.hint("", "its reach did not start: [Errno 2] No such file or directory: 'gcloud'"))

    def test_none_known(self):
        self.assertIsNone(causes.hint("something odd happened", "the pipe closed"))
        self.assertIsNone(causes.hint(""))


if __name__ == "__main__":
    unittest.main()
