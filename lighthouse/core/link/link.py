"""The link's near end, on the home (DESIGN.md, "Step 23", 5): the loop over the pipe to a machine's far end
(channels.py's Mux, its channels odd), and the Unix sockets in the home's run/machines/<name>/ whose connections it
carries there, each a channel. Standard library alone (with channels.py).

    Link(rfd, wfd, leftover, ...)   the near end over a pipe whose far end has said hello (machines' start reads that):
                                    `start` it, `channel(sock, to, first, refusal)` a connection carried, `stop(why)`;
                                    `ended`, `why`; `opener`: how a channel the far end opens is answered (step 27.3)
    Listener(path, admit)           a Unix socket (0600, in a folder its caller made 0700) taking connections, each handed to
                                    `admit(sock)` on a thread of its own -- which opens a channel for it on the link up,
                                    or answers it and closes it -- until `close`
    read_line(sock, wait)           a connection's first line (its hello), and what came after it
"""

import os
import socket
import threading
import time

from . import channels

ACCEPT_TICK = 0.5               # how often a listener looks whether it is to close


class Link:
    """The near end of one link (module doc)."""

    def __init__(self, rfd, wfd, leftover=b"", ping=channels.PING, dead=channels.DEAD, on_end=None, name="link",
                 opener=None):
        # `opener(to)` -> (socket, connecting): how a channel the far end opens is answered (step 27.3's way back:
        # lighthouse/core/machines/service.py); None: refused, as before
        self.mux = channels.Mux(rfd, wfd, opener=opener, leftover=leftover, ping=ping, dead=dead, first=1,
                                on_end=on_end, name=name)

    def start(self):
        self.mux.start()
        return self

    def channel(self, sock, to="supervisor", first=b"", refusal=None):
        return self.mux.channel(sock, to, first, refusal)

    def stop(self, why="stopped"):
        self.mux.stop(why)

    @property
    def ended(self):
        return self.mux.ended

    @property
    def why(self):
        return self.mux.why

    def wait(self, timeout=None):
        return self.mux.ended.wait(timeout)


class Listener:
    """A Unix socket whose connections are handed to `admit` (module doc)."""

    def __init__(self, path, admit, name="link"):
        self.path, self.admit, self.name = path, admit, name     # (its folder its caller's to make, 0700)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        before = os.umask(0o177)
        try:
            self.sock.bind(path)
        finally:
            os.umask(before)
        os.chmod(path, 0o600)
        self.sock.listen(64)
        self.sock.settimeout(ACCEPT_TICK)
        self.inode = os.stat(path).st_ino
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._serve, name=f"{name}-listen", daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.closed.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.closed.is_set():
                    break
                time.sleep(0.05)
                continue
            conn.settimeout(None)
            threading.Thread(target=self._admit, args=(conn,), name=f"{self.name}-admit", daemon=True).start()

    def _admit(self, conn):
        try:
            self.admit(conn)
        except Exception:  # noqa: BLE001 - one connection's trouble closes it alone
            try:
                conn.close()
            except OSError:
                pass

    def close(self):
        self.closed.set()
        try:
            self.sock.close()
        except OSError:
            pass
        try:
            if os.stat(self.path).st_ino == self.inode:
                os.unlink(self.path)
        except OSError:
            pass
        self.thread.join(ACCEPT_TICK * 4)


def read_line(sock, wait=10.0, most=1 << 20):
    """(the first line `sock` sends, without its newline; what came after it). EOFError: it closed first, or sent
    nothing whole in `wait` s, or more than `most` bytes of it."""
    sock.settimeout(wait)
    buf = bytearray()
    try:
        while b"\n" not in buf:
            got = sock.recv(65536)
            if not got:
                raise EOFError("it closed before its first line")
            buf += got
            if len(buf) > most and b"\n" not in buf:
                raise EOFError("its first line is longer than any")
    except socket.timeout:
        raise EOFError(f"no first line in {wait:g} s") from None
    finally:
        try:
            sock.settimeout(None)
        except OSError:
            pass
    at = buf.index(b"\n")
    return bytes(buf[:at]), bytes(buf[at + 1:])
