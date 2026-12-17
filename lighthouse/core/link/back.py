"""Commands run on a link's near end's machine for its far end's (DESIGN.md, "Step 27", 27.3): a home on a server
reaching the machine whose link is onto it (a laptop behind a NAT, say) -- which it cannot reach itself -- back over
that link. Standard library alone (with channels.py).

THE WAY BACK. The far end (attach.py, on the server) listens on its folder's run/back.sock (0600); each connection is a
channel it opens over the link ("back"), which the near end's machines service answers on its own machine with a
Runner -- only while the user lends that machine to it (lighthouse/core/machines/service.py), refused otherwise. So the
server's home lists that machine as one of the "command" kind whose reach is this module's client:

    <python> -m lighthouse.core.link.back <its far end's run/back.sock> python3

and every step 23 does on a machine -- its bundle sent, its supervisor started, an app copied there and run -- comes
back that way, as it goes to another machine over ssh.

THE STREAM, over one such channel: channels.py's frames, a JSON header line, then the bytes it says --

    {"run": "<a command line>"}         the client's first: run by /bin/sh -c in the home folder there, as ssh runs a
                                        command (the transport's words come quoted for that shell: kinds.py)
    {"in": k} + k bytes                 the command's standard input
    {"eof": true}                       its standard input ended
    {"out": k} + k bytes, {"err": k} + k bytes
                                        what it wrote to its standard output, its standard error
    {"exit": code}                      it ended (the runner's last): its code, or 128 + the signal that ended it

The stream closed before its exit -- the client gone, the channel closed, the machine no longer lent -- ends the command
(its process group: SIGTERM, then SIGKILL).

    main(argv)                    `python -m lighthouse.core.link.back SOCKET WORD...`: the client, as `ssh host WORD...`
                                  is -- its words joined by spaces into the line run there; its standard input, output
                                  and error the command's; its exit code the command's (255: the stream ended first)
    Runner(sock, env, on_end)     the near end's: a stream's command run until it ends (`start`), or `stop`ped
"""

import os
import signal
import socket
import subprocess
import sys
import threading

if not __package__:              # run as a script: <root>/lighthouse/core/link/this file
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
from lighthouse.core.link import channels  # noqa: E402 - the frames (standard library only)

CHUNK = 64 * 1024
FIRST_WAIT = 10.0               # seconds a runner waits for its stream's command line
KILL_WAIT = 3.0                 # seconds between the SIGTERM a command is ended with and the SIGKILL after it
ENDED = 255                     # the client's exit code where the stream ended before its command's


def _send(sock, lock, header, data=b""):
    with lock:
        sock.sendall(channels.frame(header, data))


class Runner:
    """A stream's command, run on this machine (module doc). `env`: its environment (None: this process's).
    `on_end(runner)`: told once it has ended, from its thread."""

    def __init__(self, sock, env=None, on_end=None):
        self.sock, self.env, self.on_end = sock, env, on_end
        self.lock = threading.Lock()
        self.proc = None
        self.ended = threading.Event()
        self._stopping = False

    def start(self):
        threading.Thread(target=self._run, name="back-run", daemon=True).start()
        return self

    def stop(self):
        """Its stream closed now -- its client told nothing more: the way back ended for it (255) -- and its command
        ended."""
        self._stopping = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._kill()

    def _run(self):
        frames = channels.Frames()
        try:
            line, early = self._first(frames)
            if line is None:
                return
            try:
                proc = self.proc = subprocess.Popen(["/bin/sh", "-c", line], stdin=subprocess.PIPE,
                                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                                    cwd=os.path.expanduser("~"), env=self.env, start_new_session=True)
            except OSError as exc:
                self._said_end(f"it could not run here: {exc}\n", 127)
                return
            if self._stopping:
                self._kill()
            pumps = [threading.Thread(target=self._pump, args=(f, kind), daemon=True)
                     for f, kind in ((proc.stdout, "out"), (proc.stderr, "err"))]
            for p in pumps:
                p.start()
            threading.Thread(target=self._feed, args=(proc, frames, early), name="back-in", daemon=True).start()
            for p in pumps:
                p.join()
            code = proc.wait()
            self._said_end("", 128 - code if code < 0 else code)
        finally:
            self.ended.set()
            try:
                self.sock.close()
            except OSError:
                pass
            if self.on_end is not None:
                try:
                    self.on_end(self)
                except Exception:  # noqa: BLE001 - a callback's own trouble
                    pass

    def _first(self, frames):
        """(the stream's command line, the messages that came with it); (None, []): none came, said."""
        self.sock.settimeout(FIRST_WAIT)
        try:
            while True:
                taken = frames.take()
                if taken:
                    header = taken[0][0]
                    if isinstance(header.get("run"), str) and header["run"].strip():
                        self.sock.settimeout(None)
                        return header["run"], taken[1:]
                    self._said_end("the stream's first message is not a command\n", ENDED)
                    return None, []
                got = self.sock.recv(CHUNK)
                if not got:
                    return None, []
                frames.feed(got)
        except (OSError, channels.Broken):
            return None, []

    def _feed(self, proc, frames, early):
        """The stream's standard input written to the command's; the stream's end ends the command."""
        stdin = proc.stdin
        taken = list(early)
        try:
            while True:
                for header, data in taken:
                    if "in" in header and stdin is not None and data:
                        try:
                            stdin.write(data)
                            stdin.flush()
                        except OSError:
                            pass                        # (it closed its input: what comes for it is dropped)
                    elif header.get("eof") and stdin is not None:
                        try:
                            stdin.close()
                        except OSError:
                            pass
                        stdin = None
                got = self.sock.recv(CHUNK)
                if not got:
                    break
                frames.feed(got)
                taken = frames.take()
        except (OSError, channels.Broken):
            pass
        if proc.poll() is None:                         # the stream gone before the command
            self._kill()

    def _pump(self, f, kind):
        try:
            while True:
                data = os.read(f.fileno(), CHUNK)
                if not data:
                    return
                _send(self.sock, self.lock, {kind: True}, data)
        except OSError:
            return

    def _said_end(self, text, code):
        try:
            if text:
                _send(self.sock, self.lock, {"err": True}, text.encode())
            _send(self.sock, self.lock, {"exit": code})
        except OSError:
            pass

    def _kill(self):
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            return
        try:
            proc.wait(KILL_WAIT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass


def _write_all(fd, data):
    while data:
        data = data[os.write(fd, data):]


def main(argv=None):
    """The client (module doc) -> its exit code."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        sys.stderr.write("usage: python -m lighthouse.core.link.back SOCKET WORD...\n")
        return 2
    path, words = argv[0], argv[1:]
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.connect(path)
    except OSError as exc:
        sys.stderr.write(f"the way back is not open ({path}): {exc.strerror or exc}\n")
        return ENDED
    lock = threading.Lock()
    _send(sock, lock, {"run": " ".join(words)})

    def feed():
        try:
            while True:
                data = os.read(0, CHUNK)
                if not data:
                    break
                _send(sock, lock, {"in": True}, data)
            _send(sock, lock, {"eof": True})
        except OSError:
            pass

    threading.Thread(target=feed, name="back-stdin", daemon=True).start()
    frames = channels.Frames()
    try:
        while True:
            got = sock.recv(CHUNK)
            if not got:
                break
            frames.feed(got)
            for header, data in frames.take():
                if "out" in header:
                    _write_all(1, data)
                elif "err" in header:
                    _write_all(2, data)
                elif "exit" in header:
                    code = header["exit"]
                    return code if isinstance(code, int) and 0 <= code < 256 else ENDED
    except (OSError, channels.Broken) as exc:
        sys.stderr.write(f"the way back ended: {exc}\n")
        return ENDED
    sys.stderr.write("the way back ended before its command\n")
    return ENDED


if __name__ == "__main__":
    sys.stdout.flush()
    os._exit(main())  # (its stdin's reader may still be blocked in a read)
