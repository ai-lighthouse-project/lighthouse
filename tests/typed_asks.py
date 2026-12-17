"""What the view says an agent asks and the page's choice, written as the tests write them (dicts: status.py's
`ask_view` / `shown_ask`, a choice as AgentAPI's `answer` takes it), typed as the runtime takes them -- the model's Asked
and Choice, as AgentAPI's edge types them -- for answers.py's calls and the registry's `answer`. An ask's harness is its
agent's, which AgentAPI's edge gives it: here the one the test's dict names, Claude Code where it names none."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lighthouse.agents.model.agent import DEFAULT_HARNESS, HarnessName  # noqa: E402
from lighthouse.agents.model.ask import Asked, Choice  # noqa: E402
from lighthouse.agents.execution.runtime import answers as typed  # noqa: E402


def asked(ask):
    """The ask the view describes as `ask`, typed as AgentAPI's edge types it: its agent's harness the one it names."""
    return Asked.of(ask, HarnessName(ask.get("harness") or DEFAULT_HARNESS))


def keys(ask, choice, shown=None):
    return typed.keys(asked(ask), Choice.of(choice), shown)


def expected(ask, choice):
    return typed.expected(asked(ask), Choice.of(choice))


def summary(ask, choice):
    return typed.summary(asked(ask), Choice.of(choice))


def answer(sessions, session_id, ask, choice):
    """The registry's `answer` (sessions.py's Sessions) of what the view says it asks, with the page's choice."""
    return sessions.answer(session_id, asked(ask), Choice.of(choice))
