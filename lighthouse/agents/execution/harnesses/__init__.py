r"""The harnesses Lighthouse runs its agents on (DESIGN.md, "Step 20c": the harness, defined): one plugin each, its info
and six parts (contract.py), in one folder per harness -- what it is (how it shapes its model calls, which of the text
it sends is its own, what its tools do, what its own records of a session hold), its adaptor and hook, and how it is
started. What reads harnesses (the agent layer, ag's hook servers and policies) reads them through this package and its
registry (registry.py: one plugin a harness, a process, built from settings), naming none of them.

    harnesses.get("claude")          a harness's class (Claude, Codex, ...): its parts' members together -- its rules,
                                     `call`, `items`, `read`; a session's name given in the harness's own store
                                     (`rename`, `rename_command`); how a person tells it apart and how its terminal
                                     behaves (`mark`, `fullscreen`, ...); its settings, adaptor, hook and `launch`
    registry.get("claude")           its plugin: `info` (the model's HarnessInfo) and its parts, None where it has none
    harnesses.HARNESSES              every built-in harness, by name, in the order a reader is offered them
    harnesses.runnable()             the names of those a session can be started on in a terminal (`command`)
    harnesses.DEFAULT                the harness of a session that names none (the model's DEFAULT_HARNESS)

Each harness's folder (its name's, but Antigravity's: agy/; the harness is "antigravity" in every record) -- a module
a part (step 20c moved them there from its facts.py, its old launch module and its class's settings):

    __init__.py    its class: its parts' classes together
    info.py        what it is and can do: its name, label, flags, how its terminal words a stop and its asks
    files.py       its tools that edit files, its own folders, the edit guard's paths
    transcript.py  its calls, pieces, tools: its conversation read into parts, titles, recaps, facts derived
    record.py      its own record of a session, followed; its hooks' reports; renaming; saving
    terminal.py    its screen and keys
    launcher.py    how one run of it is started, what its class's `launch` does; its settings
    calls.py       its adaptor and hook by name
    adaptor.py   its calls as the context manager's events (to_events), and the context back as its calls (to_messages)
    hook.py      the context manager as its hook, in ag's hook server (its context_manager; counting, its tokens as its
                 provider counts them)
    mark.svg     its mark
    tests/       its recordings: runs (chat_runs/), runs with Esc (esc_runs/), screens its terminal drew as it started
                 (menus/) -- tests/test_harness_conformance.py replays every harness's
    pi/, opencode/  their TypeScript plugin -- adaptor.ts, to_events.ts, to_messages.ts, context_manager.ts and the
                 setup.ts the harness loads -- in place of adaptor.py and hook.py: they run the context manager inside
                 themselves, no hook server

Beside them:

    base.py      each part's base (LauncherBase, TerminalBase, ...) and the Harness class, all of them; and what
                 reading gives: Call, Part (of a Kind), ToolCall, ToolResult; and what reading its own record of a
                 session gives: a Follower's Facts (`follow`)
    contract.py  the plugin's contract: HarnessPlugin, and each part's Protocol (VERSION)
    registry.py  one plugin a harness, a process: the built-ins by name, the user's own by its settings' `class`
    launching.py the one launch path: Run, Launch, `launch` -- for the runtime's agents and `ag <harness>` alike
    stub/        the stub harness: in every harness's place where LIGHTHOUSE_STUB_HARNESS is set (tests, test homes, a dry
                 run on a copied home), its launch a stand-in's -- nothing real is started or resumed

and from lighthouse/agents/execution/model_calls/ (step 22.5a): the relays the launches start, one per harness kind and
upstream (relays.py), the base of each hook (hook.py, turn.py), the adaptor contract (adaptor.py, .ts) and the
plugins' calls (call.ts, recording.ts, measured.ts, reach.ts); and from lighthouse/utils/ (libraries of no layer): files/shell.py, what a shell command reads and writes, read from its
words; processes/, whether a process runs, on every OS (`running`); terminal/screen.py, a terminal's screen read back
from what was printed to it (Screen): what each harness's `box` reads to tell whether its message box, empty, has the
keys.
 A new harness is a folder here with its class, and its line in HARNESSES (or a class of the user's own, named by its
section of config.toml, `class = "file.py:Class"`: the registry's, in every process). Each class's `own_folders` are
what the agent layer leaves out of a session's work (lighthouse/agents/knowledge/history/calls.py's HARNESS_FOLDERS).

| harness | type | what the launch does | group | channel | the context model's own messages arrive as | turned off | token counts |
|---|---|---|---|---|---|---|---|
| Pi | hook | Loads the extension with `-e`, unless Pi already has the package installed. | `--ag-gatherer NAME` | the session | a hidden custom message | Pi's compaction | ag's, and each call's own |
| OpenCode | hook | Adds the plugin through `OPENCODE_CONFIG_CONTENT`. | the plugin's `gatherer` option | the session | a synthetic user message | auto-compaction and tool-output pruning | ag's, and each call's own |
| Claude Code | proxy | Starts a hook server if none is running for the upstream, and points `ANTHROPIC_BASE_URL` at it. | URL path `/h/<gatherer>/` | the session | system messages, or user-turn reminders (`system_messages`) | nothing | Anthropic's `count_tokens` |
| Codex | proxy | Starts a hook server if none is running for the upstream, and points the active provider's `base_url` at it (`-c`). | URL path `/h/<gatherer>/` | the thread | developer messages (`LIGHTHOUSE_CODEX_ROLE=user`: user messages) | nothing | OpenAI's `input_tokens` |
| Antigravity | proxy | Starts a hook server if none is running for the upstream, points `GOOGLE_GEMINI_BASE_URL` at it, and has agy call the Gemini API itself (`--settings`). | URL path `/h/<gatherer>/` | the conversation | user messages in agy's `<SYSTEM_MESSAGE>` wrapper | nothing (its compaction is answered by a build) | Gemini's `countTokens` |

Token counts: the provider's own count of each call's events, set in place of ag's tokenizer's (see "Counting tokens"
in ag/integrations); "ag's, and each call's own" -- ag's tokenizer, scaled by how far each call's reported input
tokens ran over it.
"""

from typing import Dict, List, Optional, Tuple

from .base import (MODELS, USERS, Action, AnswerError, Box, Call, CallKind, Fact, Facts, Follower,  # noqa: F401 - the
                   Harness, InstructionsError, Kind, Named, Part, RenameError, SaveError, Shape, ToolCall, TrustError,
                   ToolResult, follow)  # package's API
from lighthouse.agents.model.agent import DEFAULT_HARNESS, HarnessName

from .agy import Agy
from .claude import Claude
from .codex import Codex
from .opencode import Opencode
from .pi import Pi

HARNESSES: Dict[str, Harness] = {h.name: h for h in (Claude(), Codex(), Agy(), Pi(), Opencode())}
#: The harness of an agent nothing recorded one for, and of a start that names none: the model's (agent.py's
#: DEFAULT_HARNESS, given by the store and by StartSpec).
DEFAULT = DEFAULT_HARNESS



def runnable() -> List[str]:
    """The names of the harnesses a session can be started on in a terminal (`Harness.runs_in_terminal`), in order."""
    from .registry import load
    return [n for n, h in load().items() if h.runs_in_terminal]


def get(name: Optional[HarnessName]) -> Optional[Harness]:
    """The harness named `name` ("claude", "codex", "antigravity", or one of the user's own its settings name: the
    registry's, registry.py); None for none."""
    from .registry import harness
    return harness(name)


def words(text: str, harness: Optional[str] = None) -> Tuple[str, str]:
    """(the Kind, the user's words as they typed them) of a message's text in the user's name, its harness's wrappers
    taken off (Harness.words): `harness`'s, else whichever harness's wrapper it is in (they do not overlap)."""
    h = get(harness)
    if h is not None:
        return h.words(text)
    for h in (HARNESSES["codex"], HARNESSES["claude"], HARNESSES["antigravity"]):
        got = h.words(text)
        if got != (Kind.USER, text):
            return got
    return Kind.USER, text
