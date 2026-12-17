"""A supervised process's lifeline: what the supervisor starts is told its pid (LIGHTHOUSE_SUPERVISOR_PID), and a process
that must not outlive it -- the agent service, the web server, the context server, a hook server -- ends once its
parent is no longer that process (the supervisor gone: killed, or crashed), as a SIGTERM ends it. Standard library only.

    watch()    the lifeline watched, on a thread of its own, where this process is the supervisor's child (an inherited
               variable of another's is ignored); whether it is
"""

import os
import signal
import threading
import time

VARIABLE = "LIGHTHOUSE_SUPERVISOR_PID"
EVERY = 1.0                 # how often it looks
GRACE = 15.0                # once told to end: how long before it is made to


def watch() -> bool:
    try:
        parent = int(os.environ.get(VARIABLE) or 0)
    except ValueError:
        return False
    if not parent or os.getppid() != parent:
        return False

    def look() -> None:
        while os.getppid() == parent:
            time.sleep(EVERY)
        try:                                          # (its output may be a pipe of the supervisor's, gone with it)
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid {os.getpid()}: its supervisor ({parent}) is gone: "
                  f"ending", flush=True)
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(GRACE)
        os._exit(1)
    threading.Thread(target=look, name="supervisor-lifeline", daemon=True).start()
    return True
