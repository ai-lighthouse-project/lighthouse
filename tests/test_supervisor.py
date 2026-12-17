"""The supervisor (lighthouse/core/supervisor/supervisor.py) and its client (lighthouse/core/clients/supervisor.py): processes run
from specs, a terminal's ring read after a number, input, size, signals, exit statuses kept until collected, restart
rules, tokens of their own, fds passed on, the order processes end in, and its own end -- asked, its home removed, its
socket unlinked, its standard input closed -- each test's supervisor ended with it, its process group killed; and step
23's additions: a process's stdin and stdout as a stream (framed: changed only between two messages), `connect`, the
owner acting as a client, `whois`, a given owner's token."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core import home as homes  # noqa: E402
from lighthouse.core.clients import supervisor as sv  # noqa: E402

PY = sys.executable
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}


def until(test, wait=10.0):
    end = time.time() + wait
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(0.02)
    return test()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gx-sv-")            # (short: its socket is in the home)
        self.home = os.path.join(self.tmp, "h")
        os.makedirs(self.home)
        self.proc = sv.start(self.home, watch_stdin=True, env=dict(os.environ))
        self.client = sv.connect(self.home)

    def tearDown(self):
        try:
            self.client.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()                          # it ends everything, then itself
                self.proc.wait(15)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def read_until(self, name, needle, after=0, wait=10.0):
        got, end = b"", time.time() + wait
        while needle not in got and time.time() < end:
            data, start, after, reset, code = self.client.output(name, after, wait=1.0)
            got += data
            if code is not None:
                break
        return got, after


class TerminalTest(Base):
    def test_a_terminal_is_read_from_its_ring_after_a_number(self):
        got = self.client.start({"argv": ["/bin/sh", "-c", "stty size; read x; echo got:$x; sleep 30"], "env": ENV,
                                 "cwd": self.home, "terminal": {"cols": 101, "rows": 31}, "labels": {"session": "s"}})
        out, seq = self.read_until(got["name"], b"31 101")
        self.assertIn(b"31 101", out)                            # sized before it ran
        self.client.input(got["name"], b"hello\r")
        out, seq = self.read_until(got["name"], b"got:hello", after=seq)
        self.assertIn(b"got:hello", out)
        data, start, end, reset, code = self.client.output(got["name"], 0)
        self.assertEqual((start, reset, code), (0, False, None))
        self.assertIn(b"got:hello", data)                        # all of it, from the ring's start
        self.client.resize(got["name"], 90, 20)
        self.assertEqual(self.client.size(got["name"]), (90, 20))
        listed, = [p for p in self.client.list() if p["name"] == got["name"]]
        self.assertEqual((listed["state"], listed["labels"], listed["terminal"]), ("running", {"session": "s"}, True))

    def test_its_exit_is_kept_until_collected_and_its_ring_with_it(self):
        got = self.client.start({"argv": ["/bin/sh", "-c", "echo bye; exit 7"], "env": ENV, "cwd": self.home,
                                 "terminal": {"cols": 80, "rows": 24}})
        self.assertEqual(self.client.wait(got["name"], 10), 7)
        time.sleep(0.3)                                          # (no client read it meanwhile: kept all the same)
        data, start, end, reset, code = self.client.output(got["name"], 0)
        self.assertEqual(code, 7)
        self.assertIn(b"bye", data)
        self.assertEqual(self.client.collect(got["name"]), 7)
        self.assertFalse([p for p in self.client.list() if p["name"] == got["name"]])
        with self.assertRaises(sv.Refused):
            self.client.output(got["name"], 0)

    def test_a_terminal_is_drained_while_no_one_reads_it(self):
        """A harness never blocks on a full terminal: what it prints is read into the ring, the oldest let go."""
        got = self.client.start({"argv": [PY, "-c", "import sys\nfor i in range(20000): print('x' * 99)\nprint('end')"],
                                 "env": ENV, "cwd": self.home, "terminal": {"cols": 200, "rows": 24}, "keep": 4096})
        self.assertEqual(self.client.wait(got["name"], 30), 0)
        data, start, end, reset, code = self.client.output(got["name"], 0)
        self.assertTrue(reset)                                   # what was after 0 is gone: from the ring's start
        self.assertGreater(start, 1_000_000)
        self.assertLessEqual(len(data), 4096)
        self.assertIn(b"end", data)

    def test_signals_go_to_its_group_and_a_stop_ends_it(self):
        got = self.client.start({"argv": ["/bin/sh", "-c", "trap 'echo hup; exit 3' HUP; while :; do sleep 0.05; done"],
                                 "env": ENV, "cwd": self.home, "terminal": {"cols": 80, "rows": 24}})
        time.sleep(0.3)
        self.client.signal(got["name"], "HUP")
        self.assertEqual(self.client.wait(got["name"], 10), 3)
        loop = self.client.start({"argv": [PY, "-c", "import signal, time\nfor s in (signal.SIGTERM, signal.SIGHUP): "
                                                     "signal.signal(s, signal.SIG_IGN)\ntime.sleep(60)"],
                                  "env": ENV, "cwd": self.home, "stop_wait": 0.5})
        time.sleep(0.5)
        t0 = time.time()
        self.client.stop(loop["name"])
        self.assertEqual(self.client.wait(loop["name"], 10), -9)  # (asked to stop, then killed)
        self.assertLess(time.time() - t0, 5)

    def test_descriptors_are_passed_on_and_pipes_have_a_ring(self):
        r, w = os.pipe()
        try:
            got = self.client.start({"argv": [PY, "-c", "import os, sys; print(os.read(5, 100).decode(), flush=True); "
                                                        "print(sys.stdin.readline().strip(), flush=True)"],
                                     "env": ENV, "cwd": self.home, "stdin": "pipe", "output": "ring",
                                     "fds": [{"at": 5}]}, fds=[r])
        finally:
            os.close(r)
        os.write(w, b"through fd 5")
        os.close(w)
        self.client.input(got["name"], b"through stdin\n")
        out, _ = self.read_until(got["name"], b"through stdin")
        self.assertEqual(out.split(), [b"through", b"fd", b"5", b"through", b"stdin"])
        self.assertEqual(self.client.wait(got["name"], 10), 0)


class RulesTest(Base):
    def test_a_process_is_started_again_as_its_rule_says(self):
        log = os.path.join(self.home, "svc.log")
        self.client.start({"name": "svc", "argv": ["/bin/sh", "-c", "echo up; exit 1"], "env": ENV, "cwd": self.home,
                           "restart": "always", "log": log})
        def ran() -> int:
            try:
                with open(log) as fh:
                    return fh.read().count("up")
            except OSError:
                return 0
        self.assertTrue(until(lambda: ran() >= 3, 15))                  # started, then started again twice
        self.assertGreaterEqual(next(p for p in self.client.list() if p["name"] == "svc")["restarts"], 2)
        self.client.stop("svc")
        self.assertTrue(until(lambda: next(p for p in self.client.list() if p["name"] == "svc")["state"] == "exited"))
        once = self.client.start({"argv": ["/bin/sh", "-c", "exit 1"], "env": ENV, "cwd": self.home})
        self.assertEqual(self.client.wait(once["name"], 10), 1)  # "never", by default: kept, not started again
        self.assertEqual(next(p for p in self.client.list() if p["name"] == once["name"])["restarts"], 0)

    def test_a_restart_starts_it_again_with_its_spec_or_another(self):
        out = os.path.join(self.home, "out")
        self.client.start({"name": "web", "argv": ["/bin/sh", "-c", f"echo one >> {out}; sleep 30"], "env": ENV,
                           "cwd": self.home, "restart": "always"})
        until(lambda: os.path.exists(out))
        pid = next(p for p in self.client.list() if p["name"] == "web")["pid"]
        self.client.restart("web", {"argv": ["/bin/sh", "-c", f"echo two >> {out}; sleep 30"], "env": ENV,
                                    "cwd": self.home, "restart": "always"})
        self.assertTrue(until(lambda: "two" in open(out).read()))
        self.assertNotEqual(next(p for p in self.client.list() if p["name"] == "web")["pid"], pid)

    def test_a_name_runs_once(self):
        self.client.start({"name": "one", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home})
        with self.assertRaises(sv.Refused):
            self.client.start({"name": "one", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home})

    def test_each_client_has_a_token_of_its_own(self):
        """A process started with "client" is told a token of its own, and reaches only what it started."""
        self.client.start({"name": "other", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home})
        code = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core.clients import supervisor as sv\n"
                "sock, token = sv.supervised()\nc = sv.Client(sock, token)\n"
                "mine = c.start({'name': 'mine', 'argv': ['sleep', '30'], 'env': {}, 'cwd': '/'})\n"
                "seen = sorted(p['name'] for p in c.list())\n"
                "try:\n    c.stop('other'); stopped = True\nexcept sv.Refused:\n    stopped = False\n"
                "print(json.dumps({'client': c.hello['client'], 'seen': seen, 'stopped_other': stopped}), flush=True)\n"
                "import time; time.sleep(30)")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.client.start({"name": "agents", "argv": [PY, "-c", code, root], "env": ENV, "cwd": self.home,
                           "client": True, "output": "ring"})
        out, _ = self.read_until("agents", b"}")
        said = json.loads(out)
        self.assertEqual(said, {"client": "agents", "seen": ["mine"], "stopped_other": False})
        self.assertEqual(sorted(p["name"] for p in self.client.list()), ["agents", "mine", "other"])   # the owner's
        with self.assertRaises(sv.Refused):
            sv.Client(homes.supervisor_socket(self.home), "not a token")

    def test_a_copied_home_has_the_stub_stand_in_for_every_harness(self):
        self.client.shutdown()
        self.proc.wait(15)
        with open(os.path.join(self.home, homes.COPY_MARK), "w") as fh:
            json.dump({"of": "/somewhere/else"}, fh)
        self.proc = sv.start(self.home, watch_stdin=True, env=dict(os.environ))
        self.client = sv.connect(self.home)
        self.assertTrue(self.client.hello["copy"])
        got = self.client.start({"argv": ["/bin/sh", "-c", "echo stub=$LIGHTHOUSE_STUB_HARNESS"], "env": dict(
            ENV, LIGHTHOUSE_STUB_HARNESS="0"), "cwd": self.home, "output": "ring"})
        out, _ = self.read_until(got["name"], b"stub=")
        self.assertIn(b"stub=1", out)


class EndTest(Base):
    def ended(self, wait=15.0):
        try:
            self.proc.wait(wait)
        except subprocess.TimeoutExpired:
            return False
        return True

    def test_it_ends_once_its_home_is_gone_and_everything_with_it(self):
        got = self.client.start({"argv": ["sleep", "60"], "env": ENV, "cwd": self.tmp})
        shutil.rmtree(self.home)
        self.assertTrue(self.ended())
        with self.assertRaises(ProcessLookupError):
            os.kill(got["pid"], 0)

    def test_it_ends_once_its_socket_is_unlinked(self):
        os.unlink(homes.supervisor_socket(self.home))
        self.assertTrue(self.ended())

    def test_it_ends_once_its_standard_input_closes(self):
        self.proc.stdin.close()
        self.assertTrue(self.ended())
        self.assertIsNone(sv.running(self.home))

    def test_a_process_that_ends_all_ends_everything(self):
        other = self.client.start({"argv": ["sleep", "60"], "env": ENV, "cwd": self.home})
        self.client.start({"name": "web", "argv": ["sleep", "0.3"], "env": ENV, "cwd": self.home, "ends_all": True})
        self.assertTrue(self.ended())
        with self.assertRaises(ProcessLookupError):
            os.kill(other["pid"], 0)

    def test_at_its_end_processes_stop_in_their_order(self):
        log = os.path.join(self.home, "order")
        for name, order, wait in (("first", -1, 0.4), ("then", 0, 0.0)):
            self.client.start({"name": name, "argv": ["/bin/sh", "-c", f"trap 'sleep {wait}; echo {name} >> {log}; "
                                                                        f"exit 0' TERM; while :; do sleep 0.05; done"],
                               "env": ENV, "cwd": self.home, "stop_order": order})
        time.sleep(0.3)
        self.client.shutdown()
        self.assertTrue(self.ended())
        with open(log) as fh:
            self.assertEqual(fh.read().split(), ["first", "then"])   # "then" asked only once "first" had ended

    def test_one_runs_for_a_home(self):
        second = subprocess.run([PY, "-I", "-S", sv.SUPERVISOR, "--home", self.home], capture_output=True, text=True,
                                timeout=30)
        self.assertEqual(second.returncode, 3)
        self.assertIn("runs already", second.stderr)
        self.assertEqual(sv.running(self.home), self.proc.pid)


class LifelineTest(unittest.TestCase):
    def test_a_supervised_process_ends_once_its_supervisor_is_gone(self):
        tmp = tempfile.mkdtemp(prefix="gx-sv-")
        home = os.path.join(tmp, "h")
        os.makedirs(home)
        proc = sv.start(home, watch_stdin=True, env=dict(os.environ))
        try:
            client = sv.connect(home)
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            code = ("import sys, time\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core import lifeline\n"
                    "print(lifeline.watch(), flush=True)\ntime.sleep(60)")
            got = client.start({"argv": [PY, "-c", code, root], "env": ENV, "cwd": home, "output": "ring"})
            time.sleep(0.5)
            client.close()
            os.killpg(proc.pid, signal.SIGKILL)                  # the supervisor killed: its children go on, orphaned
            proc.wait()
            end = time.time() + 10
            while time.time() < end:
                try:
                    os.kill(got["pid"], 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                os.kill(got["pid"], signal.SIGKILL)
                self.fail("the supervised process outlived its supervisor")
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            shutil.rmtree(tmp, ignore_errors=True)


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


def read_line(sock, wait=20.0):
    sock.settimeout(wait)
    got = bytearray()
    while not got.endswith(b"\n"):
        chunk = sock.recv(1)
        if not chunk:
            break
        got += chunk
    return bytes(got)


ECHO = ("import sys\nfor line in sys.stdin.buffer:\n    sys.stdout.buffer.write(b'got:' + line); sys.stdout.flush()\n"
        "    sys.stderr.write('err:' + line.decode()); sys.stderr.flush()\n")


class StreamTest(Base):
    """Output "stream" and `stream` (step 23): a process's stdin and stdout over a connection of their own."""

    def echo(self, name="echo"):
        log = os.path.join(self.home, f"{name}.log")
        self.client.start({"name": name, "argv": [PY, "-u", "-c", ECHO], "env": ENV, "cwd": self.home,
                           "output": "stream", "log": log})
        return log

    def listed(self, name):
        return next(p for p in self.client.list() if p["name"] == name)

    def test_a_stream_carries_its_stdin_and_stdout_and_stderr_goes_to_its_log(self):
        log = self.echo()
        s = self.client.stream("echo")
        try:
            s.sendall(b"one\ntwo\n")
            self.assertEqual(read_exactly(s, 16), b"got:one\ngot:two\n")
        finally:
            s.close()
        def logged():
            with open(log) as fh:
                return fh.read()
        self.assertTrue(until(lambda: "err:two" in logged()))
        self.assertEqual((self.listed("echo")["output"], self.listed("echo")["state"]), ("stream", "running"))

    def test_a_new_stream_replaces_the_one_before_and_a_closed_one_leaves_it_running(self):
        self.echo()
        first = self.client.stream("echo")
        first.sendall(b"a\n")
        self.assertEqual(read_exactly(first, 6), b"got:a\n")
        second = self.client.stream("echo")
        self.assertEqual(read_to_end(first, 10), b"")            # replaced: closed
        first.close()
        second.sendall(b"b\n")
        self.assertEqual(read_exactly(second, 6), b"got:b\n")
        second.close()
        self.assertTrue(until(lambda: not self.listed("echo")["stream"]))
        self.client.input("echo", b"unseen\n")                    # printed with no stream attached: dropped
        time.sleep(0.3)
        third = self.client.stream("echo")
        third.sendall(b"c\n")
        self.assertEqual(read_exactly(third, 6), b"got:c\n")
        self.assertEqual(self.listed("echo")["state"], "running")
        third.close()

    def test_its_end_closes_the_stream_once_its_output_is_drained(self):
        size = 3 * 1024 * 1024                                     # more than a stream's HIGH: read as it is drained
        self.client.start({"name": "big", "argv": [PY, "-c", "import sys\nsys.stdin.readline()\n"
                                                             f"sys.stdout.buffer.write(b'x' * {size})"],
                           "env": ENV, "cwd": self.home, "output": "stream"})
        s = self.client.stream("big")
        try:
            s.sendall(b"go\n")
            time.sleep(0.5)                                          # (it has ended, its output not all read yet)
            got = read_to_end(s)
        finally:
            s.close()
        self.assertEqual(len(got), size)
        self.assertEqual(self.client.wait("big", 10), 0)

    def test_what_a_stream_sends_waits_for_a_process_that_reads_slowly(self):
        import hashlib
        size = 4 * 1024 * 1024
        code = ("import sys, time, hashlib\nh = hashlib.sha256(); n = 0\ntime.sleep(1.0)\n"
                f"while n < {size}:\n    b = sys.stdin.buffer.read(65536)\n    h.update(b); n += len(b)\n"
                "print(n, h.hexdigest(), flush=True)\n")
        self.client.start({"name": "slow", "argv": [PY, "-c", code], "env": ENV, "cwd": self.home,
                           "output": "stream"})
        s = self.client.stream("slow")
        data = os.urandom(size)
        try:
            s.sendall(data)
            said = read_line(s).split()
        finally:
            s.close()
        self.assertEqual(said, [str(size).encode(), hashlib.sha256(data).hexdigest().encode()])

    def test_only_a_stream_process_is_streamed(self):
        self.client.start({"name": "ring", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home, "output": "ring"})
        with self.assertRaises(sv.Refused):
            self.client.stream("ring")
        with self.assertRaises(sv.Refused):
            self.client.stream("nothing such")
        with self.assertRaises(sv.Refused):
            self.client.start({"argv": ["sleep", "1"], "env": ENV, "cwd": self.home, "output": "stream",
                               "terminal": {"cols": 80, "rows": 24}})


FRAMED_ECHO = ("import json, sys\nr, w = sys.stdin.buffer, sys.stdout.buffer\nwhile True:\n    line = r.readline()\n"
               "    if not line:\n        break\n    h = json.loads(line)\n"
               "    data = r.read(h['bytes']) if h.get('bytes') else b''\n"
               "    w.write(json.dumps({'got': h.get('n'), 'len': len(data)}).encode() + b'\\n'); w.flush()\n")


def message(n, payload=b""):
    return json.dumps({"n": n, **({"bytes": len(payload)} if payload else {})}).encode() + b"\n" + payload


class FramedStreamTest(Base):
    """framing "messages" (step 23): a stream changes only between two messages, both ways."""

    def test_a_stream_s_message_not_whole_when_it_closes_is_never_given(self):
        self.client.start({"name": "echo", "argv": [PY, "-c", FRAMED_ECHO], "env": ENV, "cwd": self.home,
                           "output": "stream", "framing": "messages"})
        first = self.client.stream("echo")
        first.sendall(message(1, b"0123456789")[:5])
        first.sendall(message(1, b"0123456789")[5:])            # (whole, sent in two pieces)
        self.assertEqual(json.loads(read_line(first)), {"got": 1, "len": 10})
        cut = message(2, b"abcdefghij")
        first.sendall(cut[:-5])                                  # its header and half its payload, then gone
        time.sleep(0.2)
        first.close()
        second = self.client.stream("echo")
        second.sendall(message(3, b"0123456789") + message(4))
        self.assertEqual(json.loads(read_line(second)), {"got": 3, "len": 10})
        self.assertEqual(json.loads(read_line(second)), {"got": 4, "len": 0})
        second.close()

    def test_a_stream_is_given_its_output_from_a_message_s_start(self):
        half, go = os.path.join(self.tmp, "half"), os.path.join(self.tmp, "go")
        code = ("import json, os, sys, time\nw = sys.stdout.buffer\n"
                "def wait(path):\n    while not os.path.exists(path):\n        time.sleep(0.02)\n"
                "w.write(json.dumps({'n': 0, 'bytes': 8}).encode() + b'\\n' + b'AAAA'); w.flush()\n"
                f"open({half!r}, 'w').close()\nwait({go!r})\n"
                "w.write(b'AAAA' + json.dumps({'n': 1, 'bytes': 8}).encode() + b'\\n' + b'BBBBBBBB'); w.flush()\n"
                "time.sleep(30)\n")
        self.client.start({"name": "talks", "argv": [PY, "-c", code], "env": ENV, "cwd": self.home,
                           "output": "stream", "framing": "messages"})
        first = self.client.stream("talks")
        self.assertTrue(until(lambda: os.path.exists(half)))
        head = read_line(first)
        self.assertEqual(json.loads(head)["n"], 0)
        self.assertEqual(read_exactly(first, 4), b"AAAA")        # a message under way ...
        second = self.client.stream("talks")                     # ... when another stream takes its place
        open(go, "w").close()
        self.assertEqual(json.loads(read_line(second)), {"n": 1, "bytes": 8})     # the next message, from its start
        self.assertEqual(read_exactly(second, 8), b"BBBBBBBB")
        first.close()
        second.close()

    def test_a_framed_process_s_input_is_whole_messages(self):
        self.client.start({"name": "echo", "argv": [PY, "-c", FRAMED_ECHO], "env": ENV, "cwd": self.home,
                           "output": "stream", "framing": "messages"})
        with self.assertRaises(sv.Refused):
            self.client.input("echo", message(1, b"abc")[:-1])
        self.client.input("echo", message(1, b"abc"))
        with self.assertRaises(sv.Refused):
            self.client.start({"argv": ["sleep", "1"], "env": ENV, "cwd": self.home, "output": "ring",
                               "framing": "messages"})


def free_port():
    for port in range(47000, 47100):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise unittest.SkipTest("no free port in 47000-47099")


class EchoServer:
    """A TCP (or Unix socket) server answering what it is sent upper-cased, on a thread of its own."""

    def __init__(self, path=None):
        if path:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.bind(path)
            self.where = path
        else:
            self.sock = socket.socket()
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.where = free_port()
            self.sock.bind(("127.0.0.1", self.where))
        self.sock.listen(8)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self.echo, args=(conn,), daemon=True).start()

    @staticmethod
    def echo(conn):
        with conn:
            while True:
                try:
                    data = conn.recv(65536)
                except OSError:
                    return
                if not data:
                    return
                conn.sendall(data.upper())

    def close(self):
        self.sock.close()


CLIENT_CODE = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core.clients import supervisor as sv\n"
               "sock, token = sv.supervised()\nc = sv.Client(sock, token)\nsaid = {}\n"
               "try:\n    s = c.connect(port=int(sys.argv[2])); s.sendall(b'hi'); said['echo'] = s.recv(10).decode()\n"
               "except sv.Refused as exc:\n    said['refused'] = str(exc)\n"
               "try:\n    c.start({'name': 'child', 'argv': ['sleep', '30'], 'env': {}, 'cwd': '/', 'connect': True})\n"
               "    said['child'] = True\nexcept sv.Refused:\n    said['child'] = False\n"
               "print(json.dumps(said), flush=True)\nimport time; time.sleep(30)\n")


#: (32.3d2) A client that may connect -- as the agent service may -- starting a process of its own the way it starts
#: its agents' (a client, its spec saying nothing of `connect`): that one's `connect` is refused.
PARENT_CODE = ("import json, os, sys\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core.clients import supervisor as sv\n"
               "sock, token = sv.supervised()\nc = sv.Client(sock, token)\n"
               "c.start({'name': 'its-agent', 'argv': [sys.executable, '-c', sys.argv[3], sys.argv[1], sys.argv[2]], "
               "'env': {'PYTHONPATH': sys.argv[1]}, 'cwd': '/', 'client': True, 'output': 'ring'})\n"
               "print('started', flush=True)\nimport time; time.sleep(30)\n")
CHILD_CODE = ("import json, sys\nsys.path.insert(0, sys.argv[1])\nfrom lighthouse.core.clients import supervisor as sv\n"
              "sock, token = sv.supervised()\nc = sv.Client(sock, token)\nsaid = {}\n"
              "try:\n    c.connect(port=int(sys.argv[2])); said['connected'] = True\n"
              "except sv.Refused as exc:\n    said['refused'] = str(exc)\n"
              "print(json.dumps(said), flush=True)\nimport time; time.sleep(30)\n")


class ConnectTest(Base):
    """`connect` (step 23): a connection turned into a stream to a port or a Unix socket on the supervisor's machine."""

    def test_what_a_client_that_may_connect_starts_may_not(self):
        """(32.3d2) The agent service may connect (its spec's `connect`); the processes it starts -- its agents', their
        relays', its context sources' -- are given no `connect` by their specs, so a connect from one is refused."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        server = EchoServer()
        try:
            self.client.start({"name": "agent-service", "argv": [PY, "-c", PARENT_CODE, root, str(server.where),
                                                                 CHILD_CODE],
                               "env": ENV, "cwd": self.home, "client": True, "output": "ring", "connect": True})
            self.read_until("agent-service", b"started")
            out, _ = self.read_until("its-agent", b"}")
            said = json.loads(out)
            self.assertNotIn("connected", said)
            self.assertIn("may not connect", said["refused"])
        finally:
            server.close()

    def test_the_owner_connects_to_a_port_and_a_unix_socket(self):
        tcp, unix = EchoServer(), EchoServer(os.path.join(self.tmp, "e.sock"))
        try:
            for s in (self.client.connect(port=tcp.where), self.client.connect(path=unix.where)):
                with s:
                    s.sendall(b"hello")
                    self.assertEqual(read_exactly(s, 5), b"HELLO")
                    big = os.urandom(1536 * 1024).hex().encode()           # 3 MiB: more than HIGH, both ways
                    sender = threading.Thread(target=s.sendall, args=(big,))
                    sender.start()
                    self.assertEqual(read_exactly(s, len(big)), big.upper())
                    sender.join()
        finally:
            tcp.close()
            unix.close()

    def test_a_peer_s_close_closes_the_stream_once_it_has_all_it_was_sent(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        path = os.path.join(self.tmp, "once.sock")
        server.bind(path)
        server.listen(1)
        try:
            s = self.client.connect(path=path)
            conn, _ = server.accept()
            conn.sendall(b"y" * 500_000)
            conn.close()
            self.assertEqual(len(read_to_end(s)), 500_000)
            s.close()
        finally:
            server.close()

    def test_nothing_there_is_refused(self):
        with self.assertRaises(sv.Refused):
            self.client.connect(port=free_port())
        with self.assertRaises(sv.Refused):
            self.client.connect(path=os.path.join(self.tmp, "none.sock"))
        self.assertEqual(self.client.call("ping")["pid"], self.proc.pid)     # (its own connection goes on)

    def test_a_client_connects_only_where_its_spec_says(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        server = EchoServer()
        try:
            for name, allowed in (("plain", False), ("connects", True)):
                self.client.start({"name": name, "argv": [PY, "-c", CLIENT_CODE, root, str(server.where)],
                                   "env": ENV, "cwd": self.home, "client": True, "output": "ring", "connect": allowed})
                out, _ = self.read_until(name, b"}")
                said = json.loads(out)
                if allowed:
                    self.assertEqual(said, {"echo": "HI", "child": True})
                else:
                    self.assertIn("may not connect", said["refused"])
                    self.assertFalse(said["child"])                  # nor gives what it has not
        finally:
            server.close()


class ActingTest(Base):
    """hello's `as` and `whois` (step 23): the owner acting as a client, reaching only that client's."""

    def owner_token(self):
        with open(homes.supervisor_token(self.home)) as fh:
            return fh.read().strip()

    def test_the_owner_acting_as_a_client_reaches_only_its_processes(self):
        sock, token = homes.supervisor_socket(self.home), self.owner_token()
        web = sv.Client(sock, token, acting="web")
        other = sv.Client(sock, token, acting="other")
        try:
            self.assertEqual(web.hello["client"], "web")
            web.start({"name": "w1", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home})
            self.client.start({"name": "mine", "argv": ["sleep", "30"], "env": ENV, "cwd": self.home})
            self.assertEqual([p["name"] for p in web.list()], ["w1"])
            self.assertEqual(other.list(), [])
            for refused in (lambda: other.stop("w1"), lambda: web.stop("mine"), web.shutdown,
                            lambda: web.whois(token), lambda: web.connect(port=free_port()),
                            lambda: sv.Client(sock, token, acting="owner")):
                with self.assertRaises(sv.Refused):
                    refused()
            self.assertEqual({p["name"]: p["owner"] for p in self.client.list()}, {"w1": "web", "mine": "owner"})
        finally:
            web.close()
            other.close()

    def test_whois_says_whose_a_token_is(self):
        code = "import os, time\nprint(os.environ['LIGHTHOUSE_SUPERVISOR_TOKEN'], flush=True)\ntime.sleep(30)"
        for name, connect in (("a", False), ("b", True)):
            self.client.start({"name": name, "argv": [PY, "-c", code], "env": ENV, "cwd": self.home,
                               "client": True, "output": "ring", "connect": connect})
        tokens = {}
        for name in ("a", "b"):
            out, _ = self.read_until(name, b"\n")
            tokens[name] = out.strip().decode()
        self.assertEqual(self.client.whois(self.owner_token()), {"client": "owner", "connect": True})
        self.assertEqual(self.client.whois(tokens["a"]), {"client": "a", "connect": False})
        self.assertEqual(self.client.whois(tokens["b"]), {"client": "b", "connect": True})
        self.assertEqual(self.client.whois("nothing"), {"client": None, "connect": False})
        with self.assertRaises(sv.Refused):                       # only the owner says hello as another
            sv.Client(homes.supervisor_socket(self.home), tokens["a"], acting="web")
        acting = sv.Client(homes.supervisor_socket(self.home), self.owner_token(), acting="b", may_connect=True)
        try:
            self.assertEqual(acting.list(), [])                    # b's own: none started by b
        finally:
            acting.close()


class OwnerTokenTest(unittest.TestCase):
    def test_it_starts_with_the_owner_s_token_given(self):
        tmp = tempfile.mkdtemp(prefix="gx-sv-")
        home = os.path.join(tmp, "h")
        os.makedirs(home)
        given = os.path.join(tmp, "token")
        with open(given, "w") as fh:
            fh.write("a-given-token-0123456789abcdef\n")
        proc = sv.start(home, watch_stdin=True, env=dict(os.environ), owner_token_file=given)
        try:
            with open(homes.supervisor_token(home)) as fh:
                self.assertEqual(fh.read(), "a-given-token-0123456789abcdef")
            client = sv.Client(homes.supervisor_socket(home), "a-given-token-0123456789abcdef")
            self.assertEqual((client.hello["client"], client.hello["protocol"]), ("owner", 2))
            client.close()
            proc.stdin.close()
            proc.wait(15)
            with open(given, "w") as fh:
                fh.write("short")
            bad = subprocess.run([PY, "-I", "-S", sv.SUPERVISOR, "--home", home, "--owner-token-file", given],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("no token", bad.stderr)
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            shutil.rmtree(tmp, ignore_errors=True)


class ClientTest(unittest.TestCase):
    def test_its_socket_is_where_the_home_s_rule_puts_it(self):
        """The client stands alone (step 23): its socket's path the supervisor's rule, core's home.py's, for a home of a
        short path and of one too long for a socket."""
        tmp = tempfile.mkdtemp(prefix="gx-sv-")
        try:
            for home in (os.path.join(tmp, "h"), os.path.join(tmp, "x" * 90, "h")):
                os.makedirs(home)
                self.assertEqual(sv.socket_path(home), homes.supervisor_socket(home))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_supervisor_is_gone_at_once(self):
        tmp = tempfile.mkdtemp(prefix="gx-sv-")
        try:
            t0 = time.time()
            with self.assertRaises(sv.Gone):
                sv.connect(tmp)
            self.assertIsNone(sv.running(tmp))
            self.assertLess(time.time() - t0, 5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
