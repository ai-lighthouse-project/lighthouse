"""What an agent asks that an answer from the page answers, and the answer (DESIGN.md, "Step 20c": the domain) -- what
AgentAPI's `answer` takes at its edge (its wire: the ask's id, and a choice as JSON) and the runtime answers with keys
typed into the agent's terminal (lighthouse/agents/execution/runtime/answers.py, runner.py's `answer`). Standard library only.

    Asked     what it asks: its id (what an answer names), its kind -- a question, a plan, a permission, or a DIALOG only
              its terminal's screen shows (a menu as it starts, a permission no hook reported) -- the harness whose
              dialog answers it, when it was asked, its tool call, whether its turn goes on as it asks; a dialog's
              title, question and options as its screen showed them; and its description as the view says it
              (`described`: status.py's `ask_view` or `shown_ask`), which its harness reads its keys from
    Choice    the answer as the page gave it (`given`: a question's answers, a plan's way, a permission's allow -- its
              harness reads the keys from it; answers.py's module doc), and a menu's option (`pick`)
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, cast

from .agent import HarnessName
from .plain import new_dict, new_list

QUESTION, PLAN, PERMISSION = "question", "plan", "permission"
#: A permission dialog shown with none recorded this long: what its screen shows is what it asks (the runtime's `shown`,
#: knowledge's status.py `shown_ask`) -- its hook, where it calls one, records it sooner.
SHOWN_SECONDS = 1.0
DIALOG = "dialog"                # an ask only a terminal's screen shows (status.py's `shown_ask`): one of its options


@dataclass(frozen=True)
class Asked:
    id: Optional[str]
    kind: str
    harness: HarnessName                       # the asking agent's (the store's: never empty)
    at: Optional[float] = None
    call: Optional[str] = None
    goes_on: bool = False                      # its turn goes on as it asks (the view's `async`)
    title: str = ""                            # a dialog's, as its screen showed it
    question: str = ""
    options: List[str] = field(default_factory=new_list)
    described: Dict[str, Any] = field(default_factory=new_dict)

    @classmethod
    def of(cls, said: Mapping[str, Any], harness: HarnessName) -> "Asked":
        """What the view says an agent asks (status.py's `ask_view` or `shown_ask`), typed: of the agent whose harness is
        `harness` (its Agent's)."""
        options: Any = said.get("options")
        return cls(id=said.get("id"), kind=str(said.get("kind") or QUESTION), harness=harness,
                   at=said.get("at"), call=said.get("call"), goes_on=bool(said.get("async")),
                   title=str(said.get("title") or ""), question=str(said.get("said") or ""),
                   options=[str(o) for o in cast(List[Any], options)] if isinstance(options, list) else [],
                   described=dict(said))

    @property
    def names(self) -> Optional[str]:
        """What an answer to it names: its id, else its call."""
        return self.id or self.call

    @property
    def dialog(self) -> bool:
        return self.kind == DIALOG


@dataclass(frozen=True)
class Choice:
    given: Dict[str, Any] = field(default_factory=new_dict)

    @classmethod
    def of(cls, given: Any) -> "Choice":
        """The answer as AgentAPI's `answer` was given it (anything but an object: none)."""
        return cls(dict(cast(Dict[str, Any], given)) if isinstance(given, dict) else {})

    @property
    def pick(self) -> Optional[int]:
        """A menu's option picked: its place, from 0 (None: none given, or not a whole number)."""
        place = self.given.get("pick")
        return place if isinstance(place, int) and not isinstance(place, bool) else None


def recorded(result: Optional[str], expect: List[str]) -> Optional[bool]:
    """Whether the harness's result for the call (None: none yet) holds every expected string -- what an answer typed
    from the page became (the home read's; the runtime's answers.py has its own copy until step 22.5)."""
    if result is None:
        return None
    return all(e in result for e in expect)
