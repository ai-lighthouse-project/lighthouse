"""`lighthouse <harness>` and `lighthouse attach`'s detach key (lighthouse/cli/attach.py): Ctrl-\\ in each form a terminal sends
it -- the byte, the kitty keyboard protocol's CSI-u, xterm's modifyOtherKeys -- detaches, split across reads or not,
never inside a bracketed paste; what came before it in the read goes to the agent, nothing after it; every other key
goes on as it came; [start] detach_key = "none" turns it off. And attach() itself, on a pipe for a terminal: what is
typed goes to the agent until the key, the line it says as it attaches."""
import io
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.cli import attach  # noqa: E402
from lighthouse.cli.attach import Keys  # noqa: E402

FORMS = {
    "the byte": b"\x1c",
    "kitty's CSI u": b"\x1b[92;5u",
    "kitty's, pressed": b"\x1b[92;5:1u",
    "kitty's, repeated": b"\x1b[92;5:2u",
    "kitty's, Caps Lock on": b"\x1b[92;69u",
    "kitty's, with its alternate keys": b"\x1b[92:124;5u",
    "xterm's modifyOtherKeys": b"\x1b[27;5;92~",
}


class KeysTest(unittest.TestCase):
    def test_each_form_detaches(self):
        for name, key in FORMS.items():
            with self.subTest(name):
                self.assertEqual(Keys().feed(key), (b"", True))

    def test_what_came_before_it_goes_on_and_nothing_after_it(self):
        for name, key in FORMS.items():
            with self.subTest(name):
                self.assertEqual(Keys().feed(b"ls -l\r" + key + b"rm -rf /tmp/x\r"), (b"ls -l\r", True))

    def test_other_bytes_go_on_as_they_came(self):
        for data in (b"hello\r", b"\x03", b"\x1d", b"\x1b[A", b"\x1bx", b"\x7f", "naïve ✓".encode(), b"\x1b[2J\x1b[H"):
            with self.subTest(data):
                self.assertEqual(Keys().feed(data), (data, False))

    def test_other_csi_u_keys_go_on_as_they_came(self):
        for data in (b"\x1b[97;5u",          # Ctrl-a
                     b"\x1b[92u",            # \ alone
                     b"\x1b[92;2u",          # Shift-\ (|)
                     b"\x1b[92;7u",          # Ctrl-Alt-\
                     b"\x1b[92;5:3u",        # Ctrl-\ let go: its press is the key
                     b"\x1b[93;5u",          # Ctrl-]
                     b"\x1b[27;5;93~",       # Ctrl-] in modifyOtherKeys
                     b"\x1b[27;3;92~",       # Alt-\ in modifyOtherKeys
                     b"\x1b[13;5u"):         # Ctrl-Enter
            with self.subTest(data):
                self.assertEqual(Keys().feed(data), (data, False))

    def test_a_key_split_across_reads(self):
        for name, key in FORMS.items():
            for at in range(1, len(key)):
                with self.subTest(name, at=at):
                    keys = Keys()
                    first = keys.feed(b"ab" + key[:at])
                    self.assertEqual(first, (b"ab", False))
                    self.assertEqual(keys.feed(key[at:] + b"cd"), (b"", True))

    def test_a_sequence_held_for_its_rest_goes_on_whole_when_it_is_another(self):
        keys = Keys()
        self.assertEqual(keys.feed(b"\x1b["), (b"", False))
        self.assertEqual(keys.feed(b"A"), (b"\x1b[A", False))
        self.assertEqual(keys.feed(b"\x1b[92;"), (b"", False))
        self.assertEqual(keys.feed(b"2u"), (b"\x1b[92;2u", False))

    def test_esc_alone_is_given_up_to_the_agent(self):
        keys = Keys()
        self.assertEqual(keys.feed(b"\x1b"), (b"", False))
        self.assertEqual(keys.flush(), b"\x1b")
        self.assertEqual((keys.held, keys.feed(b"x")), (b"", (b"x", False)))

    def test_a_paste_holding_the_key_does_not_detach(self):
        paste = b"\x1b[200~line\x1cwith\x1b[92;5u keys\x1b[27;5;92~\x1b[201~"
        self.assertEqual(Keys().feed(paste), (paste, False))
        keys = Keys()                                                        # over several reads
        got = [keys.feed(part) for part in (b"\x1b[200~a", b"\x1c", b"b\x1b[92;5u", b"c\x1b[20", b"1~")]
        self.assertEqual([pressed for _, pressed in got], [False] * 5)
        self.assertEqual(b"".join(data for data, _ in got), b"\x1b[200~a\x1cb\x1b[92;5uc\x1b[201~")
        self.assertEqual(keys.feed(b"\x1c"), (b"", True))                    # after it, the key again

    def test_after_a_paste_split_at_its_end_the_key_detaches(self):
        keys = Keys()
        self.assertEqual(keys.feed(b"\x1b[200~x\x1b[2"), (b"\x1b[200~x", False))
        self.assertEqual(keys.feed(b"01~y\x1cz"), (b"\x1b[201~y", True))

    def test_off_every_key_goes_to_the_agent(self):
        for name, key in FORMS.items():
            with self.subTest(name):
                self.assertEqual(Keys(on=False).feed(b"a" + key + b"b"), (b"a" + key + b"b", False))


class SettingTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.home, ignore_errors=True))

    def write(self, text):
        with open(os.path.join(self.home, "config.toml"), "w") as fh:
            fh.write(text)

    def key(self):
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home}):
            return attach.detach_key()

    def test_ctrl_backslash_by_default_none_turns_it_off_and_another_is_refused(self):
        from lighthouse.cli import config
        self.assertEqual(self.key(), "ctrl-\\")                             # no file
        self.write('[start]\ngroup = "g"\n')
        self.assertEqual(self.key(), "ctrl-\\")
        self.write('[start]\ndetach_key = "none"\n')
        self.assertEqual(self.key(), "none")
        self.write('[start]\ndetach_key = "ctrl-\\\\"\n')
        self.assertEqual(self.key(), "ctrl-\\")
        for wrong in ('"ctrl-b"', '"Ctrl-\\\\"', "1", "false"):
            self.write(f"[start]\ndetach_key = {wrong}\n")
            with self.subTest(wrong), self.assertRaises(config.ConfigError) as raised:
                self.key()
            self.assertIn('[start] detach_key', str(raised.exception))
            self.assertIn('"ctrl-\\\\" or "none"', str(raised.exception))     # as the file would write them

    def test_the_settings_lighthouse_writes_say_it_and_load_gives_it(self):
        from lighthouse.cli import config
        import tomllib
        commented = tomllib.loads(config.HEADER.replace("# detach_key", "detach_key"))
        self.assertEqual(commented["start"]["detach_key"], "ctrl-\\")       # the default, as written there
        self.write(config.HEADER)
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home}):
            self.assertEqual(config.load()["defaults"]["detach_key"], "ctrl-\\")
        self.write(config.HEADER.replace('group = "default"', 'group = "default"\ndetach_key = "none"'))
        with mock.patch.dict(os.environ, {"LIGHTHOUSE_HOME": self.home}):
            self.assertEqual(config.load()["defaults"]["detach_key"], "none")


class FakeAPI:
    """AgentAPI as attach() asks it: the agent's terminal opened, what is typed into it kept; no output, it runs on."""

    def __init__(self):
        self.typed = []
        self.stop = threading.Event()

    def open_terminal(self, agent, cols, rows):
        return f"terminal of {agent}"

    def type(self, terminal, data):
        assert terminal == "terminal of a1", terminal
        self.typed.append(data)

    def resize(self, terminal, cols, rows):
        pass

    def output_after(self, terminal, since, wait=0.5):
        self.stop.wait(0.05)
        return [b"", since, False, None]


def files_past_select_limit(test):
    """Files held open till `test` ends, so the next file opened is numbered past 1024 -- select()'s limit -- as late in
    a whole run of the suite (raising this process's limit for it, where it may)."""
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft < 1200:
        if hard != resource.RLIM_INFINITY and hard < 1200:
            test.skipTest(f"no more than {hard} files may be open")
        resource.setrlimit(resource.RLIMIT_NOFILE, (1200, hard))
        test.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, (soft, hard))
    held = []
    test.addCleanup(lambda: [os.close(fd) for fd in held])
    while not held or held[-1] < 1030:
        held.append(os.open(os.devnull, os.O_RDONLY))


class AttachTest(unittest.TestCase):
    """attach() on a pipe for its terminal (not a tty: no raw mode), the reads as they come; the pipe closed after the
    last (the terminal gone: detached, whatever came before)."""

    def run_attach(self, reads, detach="ctrl-\\", gap=0.15):
        r, w = os.pipe()
        out_r, out_w = os.pipe()
        api = FakeAPI()
        err = io.StringIO()

        def feed():
            for chunk in reads:
                os.write(w, chunk)
                threading.Event().wait(gap)             # each its own read
            os.close(w)
        stdin, stdout = mock.Mock(), mock.Mock()
        stdin.fileno.return_value, stdout.fileno.return_value = r, out_w
        t = threading.Thread(target=feed)
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(sys, "stderr", err):
            t.start()
            code = attach.attach("a1", detach, api=api)
        t.join()
        api.stop.set()
        for fd in (r, out_r, out_w):
            os.close(fd)
        return code, api.typed, err.getvalue()

    def test_what_is_typed_goes_to_the_agent_till_the_key(self):
        code, typed, said = self.run_attach([b"hello", b"\x1b[A", b"ok\r\x1c", b"never\r"])
        self.assertEqual(code, 0)
        self.assertEqual(b"".join(typed), b"hello\x1b[Aok\r")
        self.assertIn("lighthouse: attached to a1; Ctrl-\\ detaches (the agent goes on running)", said)
        self.assertIn("lighthouse: detached from a1; it goes on running (lighthouse attach a1)", said)

    def test_esc_alone_reaches_the_agent_once_nothing_follows(self):
        code, typed, _ = self.run_attach([b"\x1b", b"x"])
        self.assertEqual((code, typed), (0, [b"\x1b", b"x"]))

    def test_a_key_split_across_reads_detaches(self):
        with mock.patch.object(attach, "HOLD", 5.0):            # (its rest comes long after: held still)
            code, typed, _ = self.run_attach([b"x\x1b[92", b";5u", b"never\r"])
        self.assertEqual((code, b"".join(typed)), (0, b"x"))

    def test_its_terminal_numbered_past_select_s_limit(self):
        """Its input a pipe numbered past 1024 (a whole run's many files): waited on as a selector does, as select()
        refuses it."""
        files_past_select_limit(self)
        code, typed, _ = self.run_attach([b"hello", b"\x1c", b"never"])
        self.assertEqual((code, b"".join(typed)), (0, b"hello"))

    def test_none_every_key_goes_to_the_agent_and_closing_detaches(self):
        code, typed, said = self.run_attach([b"a\x1c", b"\x1b[92;5u", b"b"], detach="none")
        self.assertEqual((code, b"".join(typed)), (0, b"a\x1c\x1b[92;5ub"))
        self.assertIn("lighthouse: attached to a1; closing this terminal detaches (the agent goes on running)", said)


if __name__ == "__main__":
    unittest.main()
