"""A harness's description (DESIGN.md, "Step 20c": the harness one plugin, its `info`): what it is and can do, as data
-- its name and label, its mark, whether it runs in a terminal or headless, how its terminal words a stop and its asks,
whether Esc takes a message back, where it keeps memory, what History can save for it -- so that whoever reads a harness
goes by these, never by probing its methods. Its plugin hands it out (lighthouse/agents/execution/harnesses/registry.py); the view
hands it on (its `harness_info`). Standard library only."""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .plain import new_dict


@dataclass(frozen=True)
class HarnessInfo:
    name: str                                  # what the agent layer and the platform name it
    label: str                                 # what a person calls it
    mark: Optional[str] = None                 # its mark, an SVG (its folder's mark.svg); None: none
    terminal: bool = True                      # a session can be started on it here, in a terminal (it has a command)
    headless: Optional[str] = None             # its programmatic mode: "session" (one process), "turn"; None: none
    fullscreen: bool = True                    # its full screen in a terminal; else its classic one
    mcp: bool = False                          # a run of it can be given an MCP server's tools
    picks_session_id: bool = False             # it picks its session's id at its first call (codex's thread)
    esc_takes_back: bool = False               # stopped before its answer came, the message is back in its box
    queue_ends_with_process: bool = False      # what it holds for its turn's end goes with its process
    record_ends_turns: bool = False            # its own record says when a turn is over
    switch_targets: tuple[str, ...] = ()   # harnesses that can take over this one's channel
    asks_shown_again: bool = True              # a terminal opened after it asked still asks it
    messages_answer_asks: bool = False         # a message answers what it asks (no keys for it)
    asks_recorded: bool = False                # its calls record what it asks
    stopped_says: Dict[str, Any] = field(default_factory=new_dict)   # how its terminal says a turn stopped short
    ask_says: Dict[str, Any] = field(default_factory=new_dict)       # how a reader answers what it asks
    reply_block: Optional[Dict[str, str]] = None                # a block its model writes that its terminal draws apart
    memory_folder: Optional[str] = None        # where it keeps its memory of a directory (a pattern of the path)
    saves: Dict[str, Any] = field(default_factory=new_dict)          # what History can save where it reads it, by kind
