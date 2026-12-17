"""An agent run's token (DESIGN.md, "Step 32", 32.2b): the secret the agent service makes for each run of an agent it
launches, which every call made for that run carries -- its hello to the agent service, its MCP server's and `lighthouse
apps`' calls of the platform, its edit guard's -- so a service tells which agent calls by what it holds, not by what it
says. The agent layer mints and checks tokens (execution/runtime/run_tokens.py, service/callers.py), the platform asks it
whose one is (shared/run_tokens.ts); this is what they and the callers share. Standard library only: the CLI, the edit
guard and the relay import it (agapps, copied into an agent's Python, keeps its own copy of VAR and QUERY).

    VAR                  the variable a run is given its token in (LIGHTHOUSE_RUN_TOKEN): its harness's environment, and so
                         every command it runs, and its executor's commands (the Machine's `env`)
    QUERY, HEADER        where a request carries it: `Authorization: Bearer <token>` (HEADER) where its sender can set a
                         header, else the URL's query `?run_token=<token>` (QUERY)
    mint()               a new token: 32 random bytes, URL-safe text
    hashed(token)        what is kept of it: its SHA-256, hex -- never the token itself
    bearer(token)        the header's value; `of_header(value)`, the token in one (None: none, or not a bearer's)
    with_token(url, t)   `url` with the token in its query (QUERY): for a harness whose MCP config takes no header
    redacted(text)       `text` with every token it carries put out of sight -- in a URL's query, a bearer header, an
                         environment assignment -- for a line that is logged

A token is never logged: whatever writes a URL, a request line or a command line that may carry one writes
`redacted(...)` of it.
"""

import hashlib
import re
import secrets
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

VAR = "LIGHTHOUSE_RUN_TOKEN"
QUERY = "run_token"
HEADER = "Authorization"
SCHEME = "Bearer"
HIDDEN = "<run token>"
BYTES = 32

#: What carries a token in text: a query's `run_token=...` (to its next separator), a bearer header's value, and the
#: variable assigned (`LIGHTHOUSE_RUN_TOKEN=...`, as an environment is written out) -- not a reference to the variable
#: (`${LIGHTHOUSE_RUN_TOKEN}`, what a harness's MCP config names), which is no secret.
_CARRIED = re.compile(rf"(?P<lead>(?:[?&;]|\b){QUERY}=|\b{SCHEME}\s+|\b{VAR}=)(?!\$\{{)(?P<token>[^\s&#\"',;}}]+)",
                      re.IGNORECASE)


def mint() -> str:
    """A new token: BYTES random bytes, as URL-safe text (secrets.token_urlsafe)."""
    return secrets.token_urlsafe(BYTES)


def hashed(token: str) -> str:
    """What is kept of `token`: its SHA-256, hex. A token is random enough that no salt is needed."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bearer(token: str) -> str:
    """The Authorization header's value carrying `token`."""
    return f"{SCHEME} {token}"


def of_header(value: Optional[str]) -> Optional[str]:
    """The token an Authorization header's `value` carries (a bearer's); None: none."""
    if not value:
        return None
    scheme, _, rest = value.strip().partition(" ")
    rest = rest.strip()
    return rest if scheme.lower() == SCHEME.lower() and rest else None


def with_token(url: str, token: str) -> str:
    """`url` with `token` in its query (QUERY), any it had there before replaced."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != QUERY] + [(QUERY, token)]
    return urlunsplit(parts._replace(query=urlencode(query)))


def redacted(text: str) -> str:
    """`text` with each token it carries (in a query, a bearer header, an environment assignment) out of sight."""
    return _CARRIED.sub(lambda m: m.group("lead") + HIDDEN, text) if text else text


__all__ = ["HEADER", "HIDDEN", "QUERY", "VAR", "bearer", "hashed", "mint", "of_header", "redacted", "with_token"]
