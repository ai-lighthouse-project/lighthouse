"""What a machine's failed link says, made plain (DESIGN.md, "Step 25", 1, "Trouble"): the words its reach wrote during
a try (`said`: the lines the machines service shows -- the reach's own, never its environment's), and, where they name
a cause seen before, that cause in the user's words and what to do (`hint`). Standard library alone.

    said(text)          -> the lines worth showing, at most SAID_LINES, SAID_CHARS in all ('' for none)
    hint(text, why)     -> the cause in plain words, or None where none is known -- matched on the try's words whole,
                           not on what `said` kept of them; gcloud's causes only where the words are gcloud's
    HERE                this machine in a sentence ("this Mac" on a Mac, else "this machine"): jobs.py's too
"""

import re
import sys
from typing import Optional, Sequence, Tuple

SAID_LINES = 8                       # the lines of a try's words kept
SAID_CHARS = 600                     # and their characters in all
LINE_CHARS = 300                     # a line longer than this cut, as gcloud's crash lines are
READ_BYTES = 64 * 1024               # of a try's words, its last this many read (a link that held for hours says a lot)

#: a line that says what went wrong: the first such starts what is kept
TROUBLE = re.compile(r"error|denied|fail|refused|timed out|not found|could not|couldn't|unable|no such|not running"
                     r"|cannot|can't", re.I)
#: a long run of a token's or a key's characters: cut out of what is kept where it looks like one (_secret)
RUN = re.compile(r"[A-Za-z0-9+/=_.-]{40,}")


def _secret(run: "re.Match[str]") -> str:
    """A run that looks like a secret -- a token, a key's body: upper and lower case and digits, hardly a path's
    slashes or a name's dots -- cut to '…'; a path or a host's name (gcloud's URLs) kept."""
    s = run.group(0)
    looks = (any(c.isupper() for c in s) and any(c.islower() for c in s) and any(c.isdigit() for c in s)
             and s.count("/") <= 2 and s.count(".") <= 2)
    return "…" if looks else s

#: this machine in a sentence, where Lighthouse runs and the link starts from: "this Mac" on a Mac, else "this machine"
HERE = "this Mac" if sys.platform == "darwin" else "this machine"
_HERE = HERE[0].upper() + HERE[1:]   # (at a sentence's start)
#: what says the words came from gcloud: a gcloud cause is named only then (another machine's "was not found" or a
#: stopped container is no gcloud VM)
GCLOUD = re.compile(r"gcloud|googleapis", re.I)

#: (pattern, its cause in plain words, whether gcloud's alone) -- the first that matches the try's words or its `why`
#: is the hint. Order matters: gcloud's name lookup failing also says "a problem refreshing your current auth tokens",
#: a login's lapse too, so the lookup comes first.
CAUSES: Tuple[Tuple["re.Pattern[str]", str, bool], ...] = tuple(
    (re.compile(p, re.I), words, ours) for p, words, ours in (
    (r"NameResolutionError|Failed to resolve '[^']*googleapis",
     f"{_HERE} could not reach gcloud's servers: its network or DNS is down. Check {HERE}'s connection, then Try "
     "again.", True),
    (r"Could not resolve hostname|nodename nor servname|Name or service not known"
     r"|Temporary failure in name resolution",
     f"{_HERE} could not look up the host's address: its name may be wrong, or {HERE}'s network or DNS is down.",
     False),
    (r"Reauthentication failed|gcloud auth login|You do not currently have an active account",
     f"gcloud's login on {HERE} has expired. Run `gcloud auth login` in a terminal here, then Try again.", True),
    (r"No such file or directory: '([^']*gcloud[^']*)'|gcloud: command not found",
     "gcloud is not installed here, or not on the PATH Lighthouse's services run with.", True),
    (r"Permission denied \(publickey",
     f"The remote machine refused {HERE}'s SSH key: the key it is reached with is not one it accepts.", False),
    (r"Host key verification failed|REMOTE HOST IDENTIFICATION HAS CHANGED",
     f"The remote machine's SSH host key changed, or {HERE} does not know it yet.", False),
    (r"Container \S+ is not running|container is not running",
     "The container is stopped: start it (`docker start`), then Try again.", False),
    (r"was not found|could not fetch resource.*not found",
     "gcloud cannot find that VM: it may have been deleted or renamed, or the project or zone is wrong.", True),
    (r"is not running|status: TERMINATED|instance is stopped",
     "The VM is stopped: start it (in the cloud console, or `gcloud compute instances start`), then Try again.", True),
    (r"Connection refused",
     "The machine refused the connection: its SSH server may not be running.", False),
    (r"No route to host|Network is unreachable",
     f"There is no network route to the remote machine: check {HERE}'s network or VPN.", False),
    (r"timed out",
     "The machine did not answer in time: it may be off, asleep, or behind a firewall.", False),
    (r"Cannot connect to the Docker daemon|Is the docker daemon running",
     "Docker is not running where the container is.", False),
    (r"No such container",
     "The container is gone: it was removed or never started.", False),
    (r"python3: (command )?not found|No such file or directory: 'python3'"
     r"|exec: \"?python3\"?: executable file not found",
     "There is no `python3` on the machine: Lighthouse needs Python 3 there.", False),
))


def said(text: str) -> str:
    """The lines of a try's words worth showing: from the first that says what went wrong (else the last few), at most
    SAID_LINES and SAID_CHARS, each cut at LINE_CHARS, what looks like a secret cut out -- '' where it said nothing."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    start = next((i for i, ln in enumerate(lines) if TROUBLE.search(ln)), max(0, len(lines) - SAID_LINES))
    kept = [RUN.sub(_secret, ln if len(ln) <= LINE_CHARS else ln[:LINE_CHARS] + "…")
            for ln in lines[start:start + SAID_LINES]]
    out = "\n".join(kept)
    return out if len(out) <= SAID_CHARS else out[:SAID_CHARS].rstrip() + "…"


def hint(words: str, why: Optional[str] = None) -> Optional[str]:
    """The cause of a failed try in plain words, where its words (or how it ended, `why`) name one known (CAUSES)."""
    seen: Sequence[str] = [w for w in (words, why or "") if w]
    for pattern, cause, ours in CAUSES:
        if any(pattern.search(w) and (not ours or GCLOUD.search(w)) for w in seen):
            return cause
    return None
