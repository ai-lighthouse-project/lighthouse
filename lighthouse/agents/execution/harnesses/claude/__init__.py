"""Claude Code (`claude`): its class, everything of it Lighthouse knows.

    its plugin's parts (DESIGN.md, "Step 20c": harnesses/contract.py), each a module:
    info.py        what it is and can do
    files.py       its tools that edit files, its own folders, the edit guard's paths
    transcript.py  its calls (the Anthropic Messages API), its conversation read into parts, titles, facts derived
    record.py      its own record of a session, followed; its hooks' reports; renaming; saving memory files
    terminal.py    its screen and keys: its box, its menus and permission prompts, answers, headless messages
    launcher.py    one run of it: its API pointed at its hook server, its limit asked of it (/context), its session,
                   its settings
    calls.py       its context-management side, by name: its adaptor (adaptor.py: its messages as the context
                   manager's events, and the context back as messages) and its hook (hook.py: the context manager as
                   its hook, in its hook server; its tokens counted by Anthropic's count_tokens)
    machine.py     its machine tools run by an executor app: started without them (`--tools`), and stand-ins in their
                   names served by the relay (/x/<agent>/mcp), their names, schemas and descriptions captured a version
                   each (machine_tools.json)

Its quirks, each in its place: it refuses `--session-id` for a session it has a record of already, even one closed
before its first call ("Session ID ... is already in use"; record.py's `record_path`, which the runtime asks before it
starts one: lighthouse/agents/execution/runtime/sessions.py's `resumes`); it can show a menu as it starts, before its message box (a
folder's access, an update: terminal.py's MENU_FOOT, `menu_shown`); a session's name (`/rename`) shows in its message
box's top rule, which is still its box (`box`); it compacts by itself at its auto-compact window less its
buffer, which its launch asks it and states in the hook's URL for the context manager to keep under (launcher.py's
`harness_limit`); it turns tool search off and says what each call is only to a first-party host unless told
(launcher.py: ENABLE_TOOL_SEARCH, CLAUDE_CODE_GATEWAY_HINT_HEADERS)."""

from ..base import Harness
from .calls import ClaudeCalls
from .files import ClaudeFiles
from .info import ClaudeInfo
from .launcher import ClaudeLauncher
from .machine import ClaudeMachine
from .record import ClaudeRecord
from .terminal import ClaudeTerminal
from .transcript import ClaudeTranscript


class Claude(ClaudeLauncher, ClaudeTerminal, ClaudeRecord, ClaudeTranscript, ClaudeFiles, ClaudeCalls, ClaudeMachine,
             ClaudeInfo, Harness):
    """Claude Code: its parts together, each of its own module (module doc)."""


ClaudeCode = Claude      # its rules' class's name before step 20c (facts.py's): hook.py's, adaptor.py's
