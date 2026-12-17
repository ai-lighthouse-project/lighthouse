"""The agent layer's event types (DESIGN.md, "Step 20c": the agent layer owns the event types): the one catalog of every
type of event the agent layer writes to the log or reads from it, and of the properties they carry. The harnesses'
adaptors, the hooks, the runtime, the reducer, the view and the built-in policy name them from here; the policy
interface re-exports it (lighthouse.agents.context.interface.event_types), and pi's and opencode's TypeScript adaptors import a copy
generated from it (`python -m lighthouse.agents.model.event_types --ts`: harnesses/event_types.gen.ts, which
tests/test_event_types.py holds to this). Names only -- what a type's events hold is said beside each; the standard
types' declarations (`EventType`, with the properties a policy keys on) are standard_types.py's. Standard library only.

    CONVERSATION      what an agent and its model say: what a policy builds a context from, and Chat shows as it
    TOLD              what an agent is told from outside its conversation (a context source's), kept in its channel
                      until a model call carries it
    HOOK_RECORDS      what a harness's hook records of each model call besides its conversation
    HARNESS_FACTS     what a harness's own record of a session says happened (harnesses/base.py's Facts)
    RUNTIME_FACTS     what the runtime did to an agent (runtime/facts.py)
    RUNTIME_ACTIONS   what was typed or sent to an agent through Lighthouse (runtime/actions.py)
    COORDINATION      what one agent sent another, an agent's role and its group (coordination/, the store's groups)
    PLATFORM_RECORDS  the list's folders, the application's records kept in the log until step 21's home move
    APP_RECORDS       the app host's records of its instances and their agents (an app's own types: `<app>.<what>`)
    RECORDS           every type but the conversation and what is told, which the agent layer reads for what it says

and the properties: CHANNEL (the agent an event belongs to), CWD (where it worked), POLLER (the context source it came
from), the ones an adaptor sets on each event from its harness's rules (EVENT_PROPERTIES: KIND, WORDS, ACTION,
CALL_ID), a hook's READ_ID and ANSWER_ID, and the app host's APP and INSTANCE.
"""

import json
import sys
from typing import Tuple

# ---------------------------------------------------------------- the conversation

USER_MESSAGE = "user_message"        # a real request from the user: opens a turn
AGENT_MESSAGE = "agent_message"      # the model's answer (its reasoning too, where the agent shows it)
TOOL_CALL = "tool_call"              # a request to run a tool
TOOL_OUTPUT = "tool_output"          # a tool's result
CONTEXT = "context"                  # text the harness or its configurer put in front of the model -- instructions,
                                     # injected context, notices -- carried verbatim, never treated as conversation
AGENT_REASONING = "agent_reasoning"  # the model's own reasoning, opaque (e.g. encrypted): sent back as it was where
                                     # the history is verbatim, never read, rendered or counted
#: The conversation's types, in the order a policy registers them.
CONVERSATION: Tuple[str, ...] = (USER_MESSAGE, AGENT_MESSAGE, TOOL_CALL, TOOL_OUTPUT, CONTEXT, AGENT_REASONING)
#: The types whose readable text is the user's or the model's own words.
WORDS_TYPES: Tuple[str, ...] = (USER_MESSAGE, AGENT_MESSAGE, AGENT_REASONING)

# ---------------------------------------------------------------- told: from outside the conversation

ENVIRONMENT_UPDATE = "environment_update"   # something in the agent's environment changed (a file on disk, a
                                            # service, a build): {subject, what, timestamp, source}
CONTEXT_STREAM = "context_stream"           # a message from a stream the user is part of (a chat channel, a ticket):
                                            # {stream, author, text, timestamp}
TOLD: Tuple[str, ...] = (ENVIRONMENT_UPDATE, CONTEXT_STREAM)

# ---------------------------------------------------------------- a hook's records of each model call

MODEL_CALL = "model_call"            # every call the hook sees: its kind (CallKind), the harness, its version, run
REPLY_PART = "reply_part"            # one complete part of an answer, as the conversation event it will be
REPLY_END = "reply_end"              # the answer whole: why it stopped, when it began to come back
CALL_FAILED = "call_failed"          # a call failed: its endpoint's status, why
RECAP = "recap"                      # a recap of the session the harness made, in its words
NAME = "name"                        # a name for the session, as `by` gave it (also a harness fact: Facts.NAMED)
SESSION_FILE = "session_file"        # the harness's own record of the session, followed: the harness, the file
FILE_TOUCHED = "file_touched"        # what a tool call did to a file: an app's records since step 20, the executor's
HARNESS = "harness"                  # the harness a session from before `model_call` ran on (migrate.py's)
HOOK_RECORDS: Tuple[str, ...] = (MODEL_CALL, REPLY_PART, REPLY_END, CALL_FAILED, RECAP, NAME, SESSION_FILE,
                                 FILE_TOUCHED, HARNESS)

# ---------------------------------------------------------------- what a harness's record says happened

MESSAGE_QUEUED = "message_queued"    # the harness's own queue: a message it holds for its turn's end
MESSAGE_SENT = "message_sent"
MESSAGE_WITHDRAWN = "message_withdrawn"
ASKED = "asked"
ASK_SETTLED = "ask_settled"
TURN_STOPPED = "turn_stopped"
BROWSER_NOTIFICATION = "browser.pending_notification"
TASK_STARTED = "task_started"        # a background task it went on without
TASK_ENDED = "task_ended"
TASK_ACTIVITY = "task_activity"
#: (step 30) a change of the agent's own list of what it plans to do -- its harness's task tools' (Claude Code's
#: TaskCreate, TaskUpdate, TodoWrite; Codex's update_plan): {op: "set" (items, the whole list), "add" (item; and
#: done_cleared_after, seconds, where the harness clears a list all completed itself: the item then starts a new list),
#: "update" (id, and what changed: status, text, active_form; status "deleted": gone)}, each item {id, text, active_form,
#: status: "pending", "in_progress", "completed"} -- not its background tasks (TASK_STARTED's)
TODOS = "todos"
#: The executor app's record of a command run, in the channel of the agent that ran it (step 23): its `call`, the agent's
#: tool call that started it -- a background command's end, where a stand-in started it, as Claude Code's notice of its
#: own would be (knowledge/state/step.py).
EXECUTOR_RAN = "executor.ran"
HARNESS_FACTS: Tuple[str, ...] = (MESSAGE_QUEUED, MESSAGE_SENT, MESSAGE_WITHDRAWN, ASKED, ASK_SETTLED, TURN_STOPPED,
                                  TASK_STARTED, TASK_ENDED, TASK_ACTIVITY, NAME, TODOS)

# ---------------------------------------------------------------- the runtime's

SESSION_MADE = "session_made"        # an agent the runtime runs, made (or one started elsewhere, adopted)
SESSION_STATE = "session_state"      # its runtime row as it is now: its run phase, turns, error, kept, ended
SESSION_DISCARDED = "session_discarded"   # an agent that never started, forgotten
RUNTIME_FACTS: Tuple[str, ...] = (SESSION_MADE, SESSION_STATE, SESSION_DISCARDED)
CHAT_SENT = "chat_sent"              # a message sent from Chat (a sent message: the runtime's queue keeps it until the
                                     # turn's end, where the agent is at work)
ANSWER_GIVEN = "answer_given"        # an answer to what the agent asks, given through Lighthouse
NOTICE_DISMISSED = "notice_dismissed"    # a particular question or model error dismissed by the reader
TERMINAL_INPUT = "terminal_input"    # keys typed into the agent's terminal
DELIVERED = "delivered"              # a message delivered from another agent (`lighthouse actors send`, `new`) or a
                                     # watch's news, in the receiver's channel: what was typed, and who it is from (its
                                     # `sender`: model/sender.py) -- what readers know the message by, never its envelope;
                                     # also a prompt the agent scheduled for itself, as it fired (its harness's record
                                     # says so: Facts.DELIVERED, a sender of `from` "schedule")
CHAT_SENDING = "chat_sending"        # a message sent through Lighthouse, recorded before the runtime types it or queues it:
                                     # {cid (its send's id), text, at} -- or, its delivery failed, {cid, failed: true}
CHAT_STORED = "chat_stored"          # that message stored as the user's message of row `row`, or stored again (Esc took
                                     # it back, and it was sent again): {cid, row} -- written by the call storing it
                                     # (the context service's `stored`), so a reader knows the message by its send's id
RUNTIME_ACTIONS: Tuple[str, ...] = (CHAT_SENT, ANSWER_GIVEN, NOTICE_DISMISSED, TERMINAL_INPUT, DELIVERED,
                                    CHAT_SENDING, CHAT_STORED)

# ---------------------------------------------------------------- coordination, roles, groups

ACTOR_MESSAGE = "actor_message"      # what one agent sent another (`lighthouse actors send`)
ROLE = "role"                        # an agent's role, as the store keeps it: {role, reads, names}; {role: null}, no
                                     # longer one (`set_role`)
GROUP = "group"                      # an agent's group: the one record of a group's members
STARTED_BY = "started_by"            # who started an agent, in its channel as it starts (`lighthouse actors new`): {by
                                     # (the starter's id), subagent}
COORDINATION: Tuple[str, ...] = (ACTOR_MESSAGE, ROLE, GROUP, STARTED_BY)

# ---------------------------------------------------------------- the platform's, in the log

FOLDER, FILED = "folder", "filed"    # the list's folders and what is filed in them, until step 21's home move
#: (step 33.2) A lighthouse_exec program's records, the platform's, in its agent's channel (its agents/exec.ts): each call
#: it made {run, n, tool, kind, short, input, ok, output, took}, and the run once it ended {run, code_sha256, ok, exit,
#: took, calls} -- written before the program's answer goes back, so its result is never read before it
#: (knowledge/history/programs.py pairs them).
EXEC_STARTED, EXEC_CALL, EXEC_ENDED = "exec_started", "exec_call", "exec_ended"
EXEC_RECORDS: Tuple[str, ...] = (EXEC_STARTED, EXEC_CALL, EXEC_ENDED)
PLATFORM_RECORDS: Tuple[str, ...] = (FOLDER, FILED) + EXEC_RECORDS
#: The app host's records of its instances and their agents: an instance opened, closed, named or moved to another
#: group, an agent attached or detached, told of what it may use, a tool call passed to an app, a notification sent and
#: settled (the application's lighthouse_app names the same, its HOST_RECORDS). Each app's own types are `<app>.<what>`.
APP_OPENED, APP_CLOSED, APP_ATTACHED, APP_DETACHED = "app_opened", "app_closed", "app_attached", "app_detached"
APP_CALL, APP_NOTIFIED, APP_NOTICE_SETTLED = "app_call", "app_notified", "app_notice_settled"
APP_NAMED, APP_REGROUPED, APP_ACCESS = "app_named", "app_regrouped", "app_access"
APP_MACHINE = "app_machine"          # (step 23) an instance run on another machine from then on
APP_RECORDS: Tuple[str, ...] = (APP_OPENED, APP_CLOSED, APP_ATTACHED, APP_DETACHED, APP_CALL, APP_NOTIFIED,
                                APP_NOTICE_SETTLED, APP_NAMED, APP_REGROUPED, APP_ACCESS, APP_MACHINE)

#: Every type the agent layer reads for what it says, never as the conversation: the hooks', the harness's record's,
#: the runtime's, coordination's and the platform's (in this order, as the store's SQL names them).
RECORDS: Tuple[str, ...] = (MODEL_CALL, REPLY_PART, REPLY_END, CALL_FAILED, RECAP, NAME, HARNESS, SESSION_FILE, ASKED,
                            ASK_SETTLED, TURN_STOPPED, TASK_STARTED, TASK_ENDED, TASK_ACTIVITY, MESSAGE_QUEUED,
                            MESSAGE_SENT, MESSAGE_WITHDRAWN, FILE_TOUCHED, CHAT_SENT, ANSWER_GIVEN, TERMINAL_INPUT,
                            ACTOR_MESSAGE, ROLE, GROUP, FOLDER, FILED, SESSION_MADE, SESSION_STATE, SESSION_DISCARDED,
                            DELIVERED, CHAT_SENDING, CHAT_STORED, STARTED_BY, TODOS, *EXEC_RECORDS, NOTICE_DISMISSED)

# ---------------------------------------------------------------- properties

CHANNEL = "channel"      # the agent an event belongs to: its id (a harness's thread, session or conversation). The
                         # log stores it and filters by it; an event with none belongs to every agent of its group,
                         # another agent's events are parallel work. Declared optional, identifying.
CWD = "cwd"              # where the agent works, as a model call's working directory says (set on every event and
                         # read from the request); what a file notice is matched against
POLLER = "poller"        # the context source an event came from (its name): `environment_update`, `context_stream`
#: What an adaptor built on a harness's rules sets on each event of its own: its Kind, the user's words as they typed
#: them, what a tool call does (ACTION: harnesses/base.py's Action -- "edit" for a call that changes files), the tool
#: call it is or answers. Optional, no part of an event's identity: ag declares them on the event's type as it first
#: sees them.
KIND, WORDS, ACTION, CALL_ID = "kind", "words", "action", "call_id"
ACTION_EDIT = "edit"     # ACTION's value for a call that changes or writes files (Action.EDIT): what a policy that
                         # tells an agent's own changes from others' keys on
EVENT_PROPERTIES: Tuple[str, ...] = (KIND, WORDS, ACTION, CALL_ID)
READ_ID, ANSWER_ID = "read_id", "answer_id"      # a hook's record: the context read a call came from; the answer's id
APP, INSTANCE = "app", "instance"                # the app host's records: the app, its instance
PROPERTIES: Tuple[str, ...] = (CHANNEL, CWD, POLLER) + EVENT_PROPERTIES + (READ_ID, ANSWER_ID, APP, INSTANCE)


def is_record(type_name: str) -> bool:
    """Whether events of `type_name` are records -- read for what they say, never as the conversation: the catalog's,
    the app host's, an app's own (`<app>.<what>`)."""
    return type_name in _RECORDS or "." in type_name


_RECORDS = frozenset(RECORDS + APP_RECORDS)


# ---------------------------------------------------------------- the TypeScript copy

TS_NAMES = ("USER_MESSAGE", "AGENT_MESSAGE", "TOOL_CALL", "TOOL_OUTPUT", "CONTEXT", "AGENT_REASONING", "CHANNEL", "CWD",
            "KIND", "WORDS", "ACTION", "ACTION_EDIT", "CALL_ID")


def typescript() -> str:
    """The TypeScript copy pi's and opencode's adaptors import (harnesses/event_types.gen.ts): the names they use."""
    lines = ["// GENERATED from lighthouse/agents/model/event_types.py (`python -m lighthouse.agents.model.event_types --ts`):",
             "// the agent layer's event types and properties that pi's and opencode's adaptors name. Do not edit.", ""]
    here = sys.modules[__name__]
    lines += [f"export const {n} = {json.dumps(getattr(here, n))};" for n in TS_NAMES]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if sys.argv[1:] == ["--ts"]:
        sys.stdout.write(typescript())
    else:
        sys.exit("usage: python -m lighthouse.agents.model.event_types --ts")
