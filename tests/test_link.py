"""The link (lighthouse/core/link/): its frames read however its bytes are split; channels carried both ways over one pipe
(a socketpair here), each to what it names at the far end -- a Unix socket, a port -- with its window, so a channel
whose connection does not read stalls no other; a close carried once what was sent has gone; a channel the far end
cannot connect refused in the words its opener gave; an end that hears nothing, or whose pipe closes, ends with its
channels; and `lighthouse attach --link`, the far end, starting a machine's supervisor and carrying a channel to it;
and (27.3) the way back: a command the far end's side asks for, run at the near end while it is lent."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core.clients import supervisor as sv  # noqa: E402
from lighthouse.core.link import channels  # noqa: E402
from lighthouse.core.link import link as near  # noqa: E402


def until(test, wait=10.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.02)
    return test()


def read_exactly(sock, n, wait=20.0):
    sock.settimeout(wait)
    got = bytearray()
    while len(got) < n:
        chunk = sock.recv(min(65536, n - len(got)))
        if not chunk:
            break
        got += chunk
    return bytes(got)


def read_to_end(sock, wait=20.0):
    sock.settimeout(wait)
    got = bytearray()
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            return bytes(got)
        got += chunk


class Server:
    """A Unix socket server on a thread: each connection answered by `serve(conn)` on a thread of its own."""

    def __init__(self, path, serve):
        self.path, self.serve = path, serve
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(path)
        self.sock.listen(16)
        self.conns = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.conns.append(conn)
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        try:
            self.serve(conn)
        except OSError:
            pass

    def close(self):
        self.sock.close()
        for c in self.conns:
            try:
                c.close()
            except OSError:
                pass


def upper(conn):
    with conn:
        while True:
            data = conn.recv(65536)
            if not data:
                return
            conn.sendall(data.upper())


class FramesTest(unittest.TestCase):
    def test_frames_come_whole_however_their_bytes_are_split(self):
        sent = [({"open": 1, "to": "supervisor"}, b""), ({"data": 1}, b"hello\nworld"), ({"ack": 1, "count": 11}, b""),
                ({"data": 3}, bytes(range(256)) * 3), ({"close": 1, "error": "gone"}, b""), ({"ping": 1.5}, b"")]
        stream = b"".join(channels.frame(h, d) for h, d in sent)
        want = [(dict(h, bytes=len(d)) if d else h, d) for h, d in sent]
        for size in (1, 2, 3, 7, 64, len(stream)):
            frames, got = channels.Frames(), []
            for at in range(0, len(stream), size):
                frames.feed(stream[at:at + size])
                got += frames.take()
            self.assertEqual(got, want, size)

    def test_what_is_no_frame_breaks_it(self):
        for bad in (b"not json\n", b"[1, 2]\n", b'{"data": 1, "bytes": -4}\n'):
            frames = channels.Frames()
            frames.feed(bad)
            with self.assertRaises(channels.Broken):
                frames.take()


class MuxTest(unittest.TestCase):
    """Both ends over a socketpair, the far end's channels to servers in a folder of the test's."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-link-")
        self.pipe_near, self.pipe_far = socket.socketpair()
        self.ends = []
        self.servers = []

    def tearDown(self):
        for end in self.ends:
            end.stop("the test's end")
        for end in self.ends:
            end.ended.wait(5)
        for s in self.servers:
            s.close()
        self.pipe_near.close()
        self.pipe_far.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def server(self, name, serve):
        s = Server(os.path.join(self.tmp, name), serve)
        self.servers.append(s)
        return s.path

    def link(self, ping=channels.PING, dead=channels.DEAD):
        far = channels.Mux(self.pipe_far.fileno(), self.pipe_far.fileno(),
                           opener=lambda to: channels.connect(to, supervisor=os.path.join(self.tmp, "sup.sock")),
                           first=2, ping=ping, dead=dead, name="far").start()
        mine = near.Link(self.pipe_near.fileno(), self.pipe_near.fileno(), ping=ping, dead=dead).start()
        self.ends += [mine, far]
        return mine, far

    def connection(self, mine, to, first=b"", refusal=None):
        here, there = socket.socketpair()
        self.assertTrue(mine.channel(there, to, first, refusal))
        return here

    def test_a_channel_carries_both_ways_to_what_it_names(self):
        self.server("sup.sock", upper)
        path = self.server("other.sock", upper)
        mine, far = self.link()
        a = self.connection(mine, "supervisor", first=b"first ")
        b = self.connection(mine, {"path": path})
        a.sendall(b"one")
        b.sendall(b"two")
        self.assertEqual(read_exactly(a, 9), b"FIRST ONE")
        self.assertEqual(read_exactly(b, 3), b"TWO")
        big = os.urandom(3 * channels.WINDOW).hex().encode()          # many windows, both ways
        threading.Thread(target=a.sendall, args=(big,), daemon=True).start()
        self.assertEqual(read_exactly(a, len(big)), big.upper())
        a.close()
        b.close()

    def test_a_channel_to_a_port(self):
        listener = socket.socket()
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        for port in range(47000, 47100):
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError:
                continue
        else:
            self.skipTest("no free port in 47000-47099")
        listener.listen(1)
        mine, far = self.link()
        a = self.connection(mine, {"port": port})
        conn, _ = listener.accept()
        a.sendall(b"ping")
        self.assertEqual(read_exactly(conn, 4), b"ping")
        conn.sendall(b"pong")
        self.assertEqual(read_exactly(a, 4), b"pong")
        conn.close()
        listener.close()
        self.assertEqual(read_to_end(a), b"")                         # its close carried
        a.close()

    def test_a_channel_that_is_not_read_stalls_no_other(self):
        held = []
        stalled = self.server("stall.sock", lambda conn: (held.append(conn), time.sleep(60)))
        path = self.server("up.sock", upper)
        mine, far = self.link()
        slow = self.connection(mine, {"path": stalled})
        fast = self.connection(mine, {"path": path})
        slow.setblocking(False)
        sent = 0
        end = time.time() + 5
        while time.time() < end:                                     # until nothing more goes: its window full,
            try:                                                     # and the buffers on its way
                sent += slow.send(b"x" * 65536)
            except BlockingIOError:
                time.sleep(0.05)
                try:
                    sent += slow.send(b"x" * 65536)
                except BlockingIOError:
                    break
        self.assertLess(sent, 40 * channels.WINDOW)
        for n in range(20):
            fast.sendall(b"go %d " % n)
            self.assertEqual(read_exactly(fast, len(b"go %d " % n), wait=5), b"GO %d " % n)
        far_channels = list(far.channels.values())
        self.assertTrue(all(len(ch.outbuf) <= channels.WINDOW for ch in far_channels))
        slow.close()
        fast.close()

    def test_a_close_goes_once_what_was_sent_has_gone(self):
        def send_then_close(conn):
            conn.sendall(b"z" * 2_000_000)
            conn.close()
        path = self.server("burst.sock", send_then_close)
        mine, far = self.link()
        a = self.connection(mine, {"path": path})
        self.assertEqual(len(read_to_end(a)), 2_000_000)
        a.close()
        got = []
        path = self.server("hears.sock", lambda conn: got.append(read_to_end(conn)))
        b = self.connection(mine, {"path": path})
        b.sendall(b"last words")
        b.close()
        self.assertTrue(until(lambda: got == [b"last words"]))
        self.assertTrue(until(lambda: not far.channels and not mine.mux.channels))

    def test_a_channel_to_nothing_is_refused_in_its_opener_s_words(self):
        mine, far = self.link()
        a = self.connection(mine, {"path": os.path.join(self.tmp, "none.sock")}, first=b"hello\n",
                            refusal=lambda error: f"refused: {error}\n".encode())
        said = read_to_end(a)
        self.assertTrue(said.startswith(b"refused: "), said)
        a.close()

    def test_an_end_that_hears_nothing_ends_and_its_channels_with_it(self):
        mine = near.Link(self.pipe_near.fileno(), self.pipe_near.fileno(), ping=0.2, dead=0.8).start()
        self.ends.append(mine)
        a = self.connection(mine, "supervisor")
        self.assertTrue(mine.wait(5))
        self.assertIn("nothing heard", mine.why)
        self.assertEqual(read_to_end(a, 5), b"")
        self.assertFalse(mine.channel(socket.socket(), "supervisor"))   # (none opened once it has ended)

    def test_a_closed_pipe_ends_both(self):
        self.server("sup.sock", upper)
        mine, far = self.link()
        a = self.connection(mine, "supervisor")
        a.sendall(b"x")
        self.assertEqual(read_exactly(a, 1), b"X")
        self.pipe_far.shutdown(socket.SHUT_RDWR)
        self.assertTrue(mine.wait(5) and far.ended.wait(5))
        self.assertEqual(read_to_end(a, 5), b"")


class AttachTest(unittest.TestCase):
    def test_lighthouse_attach_link_serves_a_link_on_its_stdio(self):
        tmp = tempfile.mkdtemp(prefix="gx-at-")
        there = os.path.join(tmp, "m")
        far = subprocess.Popen([sys.executable, "-m", "lighthouse.cli", "attach", "--link", "--home", there],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               env=dict(os.environ, PYTHONPATH=ROOT))
        mine = None
        try:
            hello = json.loads(far.stdout.readline())["hello"]
            self.assertTrue(hello["started"])
            self.assertEqual(hello["pid"], sv.running(there))
            mine = near.Link(far.stdout.fileno(), far.stdin.fileno()).start()
            here, theirs = socket.socketpair()
            mine.channel(theirs, "supervisor")
            here.sendall(json.dumps({"id": 1, "op": "hello", "token": hello["token"]}).encode() + b"\n")
            here.settimeout(20)
            answer = json.loads(here.makefile("rb").readline())
            self.assertEqual((answer["client"], os.path.realpath(answer["home"])),
                             ("owner", os.path.realpath(there)))
            here.close()
            mine.stop()
            self.assertTrue(mine.wait(5))
            far.stdin.close()                                  # its pipe's end: it ends, the supervisor runs on
            self.assertEqual(far.wait(20), 0)
            self.assertEqual(sv.running(there), hello["pid"])
        finally:
            if mine is not None:
                mine.stop()
            if far.poll() is None:
                far.kill()
                far.wait()
            if sv.running(there):
                sv.connect(there).shutdown()
                until(lambda: sv.running(there) is None, 15)
            shutil.rmtree(tmp, ignore_errors=True)


class WayBackTest(unittest.TestCase):
    """(step 27.3) The way back: the far end's run/back.sock (attach.py), each connection a channel the far end opens,
    run by the near end's opener (back.py's Runner) while it is lent -- the client run as the server's home runs it."""

    def setUp(self):
        from lighthouse.core.link import attach, back
        self.back = back
        self.tmp = tempfile.mkdtemp(prefix="gx-back-")
        self.lent = True
        self.runners = []
        self.heres = []
        pipe_near, pipe_far = socket.socketpair()
        self.pipes = (pipe_near, pipe_far)
        self.far = channels.Mux(pipe_far.fileno(), pipe_far.fileno(), first=2, name="far").start()
        self.listener = attach._back(self.tmp, self.far)
        self.sock = os.path.join(self.tmp, "run", "back.sock")
        self.mine = near.Link(pipe_near.fileno(), pipe_near.fileno(), opener=self.opener).start()

    def opener(self, to):
        if to != "back" or not self.lent:
            raise OSError(1, "not lent to it")
        here, there = socket.socketpair()                    # (both blocking, as socketpair makes them)
        self.heres.append(here)
        self.runners.append(self.back.Runner(there).start())
        return here, False

    def tearDown(self):
        for r in self.runners:
            r.stop()
        self.listener.close()
        for end in (self.mine, self.far):
            end.stop("the test's end")
            end.ended.wait(5)
        for p in self.pipes:
            p.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def client(self, *words, stdin=subprocess.PIPE):
        return subprocess.Popen([sys.executable, "-m", "lighthouse.core.link.back", self.sock, *words], stdin=stdin,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=ROOT,
                                env=dict(os.environ, PYTHONPATH=ROOT))

    def test_its_socket_is_its_user_s_alone(self):
        self.assertEqual(os.stat(self.sock).st_mode & 0o777, 0o600)

    def test_a_command_runs_at_the_near_end_its_input_output_and_code_carried(self):
        p = self.client("cat;", "echo", "done", ">&2;", "exit", "3")
        out, err = p.communicate(b"hello\n" * 1000, timeout=30)
        self.assertEqual((out, err, p.returncode), (b"hello\n" * 1000, b"done\n", 3))

    def test_its_words_are_one_line_for_the_shell_there_as_ssh_s_are(self):
        p = self.client("printf", "'%s|'", "'a b'", "c", stdin=subprocess.DEVNULL)
        out, _ = p.communicate(timeout=30)
        self.assertEqual((out, p.returncode), (b"a b|c|", 0))

    def test_much_crosses_whole_both_ways(self):
        data = os.urandom(3 * 1024 * 1024)
        p = self.client("cat")
        out, _ = p.communicate(data, timeout=60)
        self.assertEqual((len(out), out == data, p.returncode), (len(data), True, 0))

    def test_the_loop_makes_its_channel_s_socket_non_blocking_whatever_the_opener_gave(self):
        # (a blocking one stalled the loop on its first full send -- the whole link, until the far end gave up hearing
        # nothing: on Linux, where a Unix socket's buffer fills sooner, nearly every 3 MB copy ended early)
        p = self.client("sleep", "30", stdin=subprocess.DEVNULL)
        self.assertTrue(until(lambda: self.runners and self.runners[0].proc is not None))
        self.assertEqual(len(self.heres), 1)
        self.assertFalse(self.heres[0].getblocking())       # (the channel still open: its socket the loop's)
        p.kill()
        p.wait()

    def test_not_lent_it_is_refused_in_the_near_end_s_words(self):
        self.lent = False
        p = self.client("echo", "never", stdin=subprocess.DEVNULL)
        out, err = p.communicate(timeout=30)
        self.assertEqual((out, p.returncode), (b"", 255))
        self.assertIn(b"refused: not lent to it", err)

    def test_taken_back_its_command_ends_at_once(self):
        p = self.client("sleep", "30;", "echo", "late", stdin=subprocess.DEVNULL)
        self.assertTrue(until(lambda: self.runners and self.runners[0].proc is not None))
        began = time.time()
        self.runners[0].stop()
        out, _ = p.communicate(timeout=20)
        self.assertLess(time.time() - began, 10)
        self.assertEqual((out, p.returncode), (b"", 255))
        self.assertIsNotNone(self.runners[0].proc.poll())

    def test_its_client_gone_its_command_ends(self):
        p = self.client("sleep", "30", stdin=subprocess.DEVNULL)
        self.assertTrue(until(lambda: self.runners and self.runners[0].proc is not None))
        p.kill()
        p.wait()
        self.assertTrue(self.runners[0].ended.wait(15))
        self.assertIsNotNone(self.runners[0].proc.poll())


if __name__ == "__main__":
    unittest.main()
