"""The token counter's encoding, loaded without holding up a count (lighthouse/agents/context/models/tokenizer.py): a
load that hangs -- a download on a network that does not answer -- costs the first counts LOAD_WAIT at most, once, and
they count approximately until it is there; a load that failed is tried again later, by a count that does not wait; and
only the encoding's own regular file is reused from tiktoken's temporary folder, never a link or another file."""

import hashlib
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.dirname(HERE))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.agents.context.models import tokenizer  # noqa: E402


class Encoder:
    def encode(self, text, disallowed_special=()):
        return text.split()


class TokenizerLoadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-tok-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp, ignore_errors=True)
        patches = [mock.patch.object(tokenizer, "_loads", {}), mock.patch.object(tokenizer, "LOAD_WAIT", 0.3),
                   mock.patch.dict(os.environ, {"XDG_CACHE_HOME": os.path.join(self.tmp, "cache")})]
        for name in tokenizer.CACHE_ENV:
            patches.append(mock.patch.dict(os.environ))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for name in tokenizer.CACHE_ENV:
            os.environ.pop(name, None)

    def loading(self, get):
        fake = mock.MagicMock()
        fake.get_encoding = get
        return mock.patch.dict(sys.modules, {"tiktoken": fake})

    def test_a_load_that_hangs_holds_the_first_counts_once_and_briefly(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def hang(_name):
            release.wait(30)
            return Encoder()

        with self.loading(hang):
            counter = tokenizer.Tiktoken("o200k_base")
            began = time.monotonic()
            self.assertEqual(counter.count("x" * 40), 10)               # characters / 4, after LOAD_WAIT at most
            first = time.monotonic() - began
            self.assertLess(first, 2.0)
            began = time.monotonic()
            for _ in range(50):
                self.assertEqual(tokenizer.Tiktoken("o200k_base").count("one two three four"), 4)
            self.assertLess(time.monotonic() - began, 0.2)              # no count waits again
            release.set()
            end = time.monotonic() + 5
            while time.monotonic() < end and counter.count("one two three") != 3:
                time.sleep(0.02)
            self.assertEqual(counter.count("one two three"), 3)         # the encoder's, once it is there

    def test_a_failed_load_is_tried_again_later_without_a_wait(self):
        calls = []

        def get(_name):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("no network")
            return Encoder()

        with self.loading(get), mock.patch.object(tokenizer, "RETRY", 0.2):
            counter = tokenizer.Tiktoken("o200k_base")
            self.assertEqual(counter.count("abcdefgh"), 2)
            self.assertEqual(counter.count("abcdefgh"), 2)
            self.assertEqual(len(calls), 1)                             # not tried at every count
            time.sleep(0.25)
            began = time.monotonic()
            counter.count("abcdefgh")                                   # starts the next try, and does not wait for it
            self.assertLess(time.monotonic() - began, 0.1)
            end = time.monotonic() + 5
            while time.monotonic() < end and counter.count("a b c") != 3:
                time.sleep(0.02)
            self.assertEqual(counter.count("a b c"), 3)

    def test_only_the_encodings_own_regular_file_is_reused(self):
        old = os.path.join(self.tmp, "tmp", "data-gym-cache")
        os.makedirs(old)
        name = hashlib.sha1(tokenizer._SOURCES["o200k_base"].encode()).hexdigest()
        with open(os.path.join(old, "another-file"), "w") as fh:
            fh.write("not an encoding")
        secret = os.path.join(self.tmp, "secret")
        with open(secret, "w") as fh:
            fh.write("private")
        kept = os.path.join(tokenizer.cache_folder(), name)
        with mock.patch.object(tempfile, "gettempdir", lambda: os.path.join(self.tmp, "tmp")):
            os.symlink(secret, os.path.join(old, name))                 # a link where the file would be: not followed
            tokenizer._keep_cache("o200k_base")
            self.assertEqual(os.listdir(tokenizer.cache_folder()), [])
            os.unlink(os.path.join(old, name))
            os.environ.pop("TIKTOKEN_CACHE_DIR")                        # (set by the call above)
            with open(os.path.join(old, name), "w") as fh:
                fh.write("the encoding's data")
            tokenizer._keep_cache("o200k_base")
        self.assertEqual(os.listdir(tokenizer.cache_folder()), [name])  # that file alone
        with open(kept) as fh:
            self.assertEqual(fh.read(), "the encoding's data")
        self.assertEqual(os.environ["TIKTOKEN_CACHE_DIR"], tokenizer.cache_folder())

    def test_a_folder_the_user_chose_is_left_alone(self):
        with mock.patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": "/somewhere/else"}):
            tokenizer._keep_cache("o200k_base")
            self.assertEqual(os.environ["TIKTOKEN_CACHE_DIR"], "/somewhere/else")
        self.assertFalse(os.path.exists(tokenizer.cache_folder()))


if __name__ == "__main__":
    unittest.main()
