"""Every text the proactive context manager writes for the agent to read, in one place: the group guide that
opens every context (its own part: the last, what every agent is told of the others, is the agent layer's, through the
interface -- actor_guide.py), the messages it adds during a task (messages from a stream, file-change notices, requests
made in parallel, notes of a change of groups, left-out notes), and the history sections' own words (their overview,
headings and notes, and where the full history is). The config's text fields (config.py) take their defaults from
here, so a group's options can still change them; the rest is used as it is (read/sections.py, read/left_out.py).

What these texts say is what every model call reads: a change to one changes running agents' contexts (and their
prompt caches) once. Some still say "gatherer", the group's name before step 21; they are reworded on their own, not
with a change of the code around them."""

from lighthouse.agents.context.interface.actor_guide import ACTOR_GUIDE


# ---------------------------------------------------------------- the group guide (config.gatherer_guide)

# The group guide: the first item of every context, after the harness's own set-up, on
# every read -- with or without a build -- so the agent knows from its first call what the
# group adds to its context and where the rest is (CONTEXT_GUIDE, this policy's own words), then what every agent
# is told of the other agents (ACTOR_GUIDE: the agent layer's, through the interface, which every policy gives;
# taken as it is, its braces kept from `format`). `{db_path}` is the context database. With
# db_hint, the database's layout follows it (sections.DB_HINT). "" = no guide.
CONTEXT_GUIDE = ("About this context, from the gatherer.\n\n"
    "This session runs inside a gatherer: it puts your context together on every call, and "
    "other sessions of your group may be working with you, in parallel or before you, for the same "
    "user. Besides the conversation itself, your context may hold these messages from the "
    "gatherer:\n\n"
    "- **History sections**: earlier history, of this session or of your group's other "
    "sessions, put together to fit. The first of them says how they are organised and how to "
    "read them.\n"
    "- **Requests made in parallel** (\"The user sent this to another session working in parallel "
    "with you: ...\"): a request the user made to another session, where it arrived -- before "
    "your user message, or after your latest step if it came mid-turn. The other session handles "
    "the quoted request. The same user gave it, on the same material, so a definition, convention, "
    "correction or exclusion stated there applies to your work too.\n"
    "- **File-change notices**: a file you read has been modified by someone else since. What "
    "you read from it is out of date; read it again before relying on it.\n"
    "- **Messages from a stream** (\"Message in <stream> from <author> ...\"): information "
    "from outside the conversation, at the point it arrived.\n"
    "- **Left-out notes** (\"[Agent steps were left out here ...]\"): steps of this session "
    "dropped to keep the context within its limit; they name the rows to read them from.\n\n"
    "Answer the messages the user sends to this session, including any message that follows a gatherer note.")

GROUP_GUIDE = CONTEXT_GUIDE + "\n\n" + ACTOR_GUIDE.replace("{", "{{").replace("}", "}}")


# ---------------------------------------------------------------- messages during a task

# Every file-change notice ends with this: a notice that arrives while the agent works on something
# the change does not touch is otherwise treated as settled by its next answer, and forgotten when a
# later question does depend on the file.
REMEMBER_ONE = (' Remember this for later too: until you have read the file again, any answer or work, in this turn or a later one, that uses its contents must start by re-reading it.')

REMEMBER_MANY = (' Remember this for later too: until you have read them again, any answer or work, in this turn or a later one, that uses their contents must start by re-reading them.')

# The developer message a stream message (a `context_stream` event in the
# verbatim part) is shown as, at its place in the history.
# `{stream}`, `{author}` and `{text}` are the event's; `{timestamp}` is
# the event's, shown as a UTC date and time when it is seconds since the
# epoch.
STREAM_MESSAGE = "Message in {stream} from {author} at {timestamp}: {text}"

# The developer message shown, at its place in the history, for the
# environment updates one poll found (`environment_update` events in the
# verbatim part) whose subjects the verbatim rows before them refer to:
# one message per poll. For one update, `notice`: `{what}` and
# `{subject}` are the event's, `{timestamp}` as above. For up to
# `notice_names` of them, `notice_named`, `{subjects}` naming each; for
# more, `notice_counted`, with their `{count}`.
NOTICE = ("{what} at {timestamp}, after you last read it.{repeat} What you read from it before is now "
               "out of date. Before giving any answer, or writing anything, that relies on its contents, read the "
               "file again." + REMEMBER_ONE)

# {repeat} in `notice`: added when the agent was already notified of an earlier change to the same file,
# so a second change is not taken for the first one, already handled.
NOTICE_REPEAT = (" This is a new change that just happened, separate from any earlier notice you received "
                      "about this file: even a read you made after that notice may not include it.")

NOTICE_NAMED = ("These files in your working directory were changed on disk after you last read them: "
                     "{subjects}. What you read from them before is now out of date. Before giving any answer, "
                     "or writing anything, that relies on their contents, read them again." + REMEMBER_MANY)

NOTICE_COUNTED = ("{count} files in your working directory were changed on disk after you last read them. "
                       "What you read from them before is now out of date. Before giving any answer, or writing "
                       "anything, that relies on one of them, read it again." + REMEMBER_MANY)

# The developer message each request the user made to another channel since
# the build in use (all of them, before one) is shown as: right before the
# user message the agent is working on, or, arriving mid-turn, after the
# turn's latest step -- as Claude Code shows a message the user sends
# mid-turn. Its text is the same wherever it goes: it stays there, and a
# changed text would leave out the thinking after it. `{text}` is the
# request; `{channel}` the other channel's id; `{db_path}` and
# `{channel_column}` where its work can be read. With no build, those made
# before the channel began are messages only while they fit within
# all_task_tokens + parallel_index_tokens; past that, one block of the
# newest that fit (read/parallel.py's `make_earlier_requests_block`).
PARALLEL_MESSAGE = ("The user sent this to another session working in parallel with you:\n{text}\n\n"
    "Leave the quoted request above for session {channel} to handle. "
    "Answer the user's messages in your own session, including any message that follows this notice. "
    "Any definition, convention, correction or exclusion in the quoted request applies to your work too. "
    "That session's work is in {db_path}, table events, where "
    "{channel_column} = '{channel}'.")

# The developer message shown, at its place in the history, for a change of groups that changes what this
# session is shown (a `group` record in the verbatim part, read/parallel.py's `make_group_change_notes`): its own move
# (`group_moved`), or a run of other sessions' moves into (`group_joined`) or out of (`group_left`) its group.
# `{group}` and `{was}` name the groups (the record's `name` and `was_name`, else its ids; the group's own
# group is `group_own`); `{channels}` the sessions moved, by id. Its own move to a group of one -- an actor on its
# own, `self:<channel>` -- is `group_alone`, and back from one `group_back`.
GROUP_MOVED = ("Your group changed: from now on you share work with the sessions of {group}, no longer with "
                    "those of {was}. What you were shown of their work before is no longer part of yours.")

GROUP_JOINED = "These sessions are in your group now, and their work is part of yours: {channels}."

GROUP_LEFT = "These sessions left your group, and their work is no longer part of yours: {channels}."

GROUP_ALONE = ("You work on your own now: from now on you share work with no other session, no longer with "
                    "those of {was}. What you were shown of their work before is no longer part of yours.")

GROUP_BACK = ("Your group changed: from now on you share work with the sessions of {group}. Until now you "
                   "worked on your own.")

GROUP_OWN = "this gatherer's own group"

# The same, for a change of the groups a session reads besides its own (a coordinator agent's over several: its
# `role` record's `reads`): groups it is shown from now on (`reads_added`), and those it no longer is
# (`reads_removed`). `{groups}` names them (the record's `names`, else their ids).
READS_ADDED = "From now on you are also shown the work of the sessions of these groups: {groups}."

READS_REMOVED = ("You are no longer shown the work of the sessions of these groups, and what you were shown of "
                      "it before is no longer part of yours: {groups}.")

# A left-out note (read/left_out.py's `stub_old_steps`): the agent steps it stands for, and where to read them.
LEFT_OUT_NOTE = ("[Agent steps were left out here to keep the context within max_context_tokens: {count} events, "
                 "{tokens} tokens{calls}. Read event rows {first}-{last} from the context database, {db_path}, if you "
                 "need them.]")
LEFT_OUT_CALLS = "; their calls: {calls}"

# (apps protocol 1.16) An app's message of kept "line" and the turn it started, once that turn is over
# (read/app_messages.py's `keep_verbatim`): its line, where it is whole, and the agent's last answer in it.
APP_MESSAGE_KEPT = ("{line}\n[An app's message started a turn here. Now that the turn is over, the message and the "
                    "steps you took on it are left out; event rows {first}-{last} of {db_path} hold them.{reply}]")
APP_MESSAGE_REPLY = " You answered: {reply}"


# ---------------------------------------------------------------- the history sections (read/sections.py)

OVERVIEW_HEADER = "# How this history is organised"

REQUESTS_HEADER = "# Every earlier request"

EARLIER_HEADER = "# Earlier messages"

RELATED_HEADER = "# Related earlier tasks"

PREVIOUS_HEADER = "# Previous task"

SO_FAR_HEADER = "# This task so far"

SO_FAR_NOTE = ("The task you are in the middle of, from its request to your latest step, condensed to "
               "fit. Carry on from where it leaves off; anything after it is verbatim.")

CLIPPED = "\n\n[...the middle of this section is left out to fit its budget...]\n\n"

OPENING = """\
This session has run for longer than fits here, so the history before the current task
has been put together as the sections below, oldest and least detailed first. The
current task follows them as it happened -- or, if it has run long, its earlier steps are
in the last section, This task so far, and the rest follows as it happened."""

# A session that joined a group whose other sessions had already built: it starts from their work.
JOINED_OPENING = """\
This session is new, but the gatherer's other sessions worked before it or alongside it,
for the same user on the same material. What they did has been put together as the
sections below: the requests made in them, and their earlier tasks most related to this
session's work. This session's own history follows them as it happened -- or, if it has
run long, its earlier steps are in the last section, This task so far."""

OVERVIEW = """\
The user's messages in these sections are PRUNED: the boilerplate that wraps a request --
a notice repeated on every message, a standard instruction about how or where to deliver
the answer -- is removed, and the words of the request itself are kept exactly. The exact
original of every message is in the `events` table, under the same `[id N]`; the pruned
text is in the `cleaned_messages` table (`row_id` = that N).

1. **Every earlier request** — every message the user sent in this line of work, in
   order, as written (pruned of boilerplate, as above). Complete: nothing is left out or summarised, but what
   was DONE about each request is not here. It also carries the requests made in the
   session's parallel channels, under their own heading. They are tasks given by the same
   user, on the same material. A definition, convention, correction or exclusion the
   user stated there applies to THIS work, and governs the request you are answering
   now as much as one from this channel.
2. **Earlier messages** — the tasks leading up to recent work, whole: the user and
   assistant messages, no tool calls.
3. **Related earlier tasks** — whole tasks from further back, here or in a parallel
   channel, chosen for their bearing on the current work. Re-chosen as the work moves
   on, which is why section 1 keeps every request regardless.
4. **Previous task** — the task worked on just before the current one, in full,
   including its tool calls and their output.
5. **This task so far** — present only when the current task has run long: its request
   and its steps up to a point, condensed to fit. Everything after that point follows
   as it happened.

A task in 2, 3 or 4 still has its requests in section 1. That is deliberate.

Requests the user made in a parallel channel after these sections were put together are
not in them: each is a separate message, where it arrived -- right before the request you
are answering, or after your latest step if it came while you were working. They have the
same standing as the parallel requests in section 1.

HOW TO READ A TASK. Each opens with its name, one sentence on what it did, and then any
of four labelled lines recording what the user ESTABLISHED in it. Those lines are
standing decisions from earlier in this same session, and apply to the request you are
answering now unless it overrides them.

  handling: <what it governs> — how an object must be treated: read, filtered,
    cleaned, counted, joined, built, run, edited or named. Apply it wherever your
    work touches what it governs, even if the request does not mention it.
  term: <the word> — what that word means in this session. Use this meaning.
  about: <an object> — a fact the user stated about that object. Treat it as true.
  standing: <what it applies to> — a decision the user said to keep using. If what
    it applies to covers this request, follow it.

Where two conflict, the more specific scope wins, and a later turn overrides an earlier
one."""

DB_HINT = """

Items in the history sections are labelled `[id N]`. The full history of every session in
this gatherer -- including everything the sections leave out -- is in the SQLite database

    {db_path}

table `events`, one row per event, `ORDER BY row_id` for order: `row_id` (the N of
`[id N]`), `{channel_column}` (NULL = shared by every channel), `event_type_id` (a row of
`event_types`: its `name` -- user_message / agent_message / tool_call /
tool_output / context / agent_reasoning, your own reasoning, encrypted), `text` (what the
event says: a message's words, a call's name and arguments, an output; NULL for one with
nothing to read) and `payload_json` (the event itself, in full). Anything you cannot find
here is worth looking for there before concluding it did not happen:

    sqlite3 {db_path} "SELECT e.row_id, t.name, coalesce(e.text, e.payload_json) FROM events e JOIN event_types t USING (event_type_id) WHERE e.row_id BETWEEN A AND B ORDER BY e.row_id;\""""

# A database every group's sessions share (the home's one): how to keep to one's own. A query, not a
# view: a view naming a column the events table does not have yet breaks a later ALTER TABLE ... RENAME.
DB_GROUP_HINT = """

That database holds the sessions of every group, not only yours: keep to your group's, `{group}`, by
putting this before a query

    WITH mine AS (SELECT {channel_column} AS ch, json_extract(payload_json, '$.group') AS grp, max(row_id)
                  FROM events JOIN event_types USING (event_type_id) WHERE name = 'group' GROUP BY {channel_column})

and `AND (e.{channel_column} IS NULL OR e.{channel_column} IN (SELECT ch FROM mine WHERE grp = '{group}'))` in its WHERE:
a session's group is the one its latest `group` event names."""

# The same, for a session shown several groups (a coordinator agent's over a folder of groups, or everything).
DB_GROUPS_HINT = """

That database holds the sessions of every group: you are shown those of the groups {groups}, besides your
own. Keep to them by putting this before a query

    WITH mine AS (SELECT {channel_column} AS ch, json_extract(payload_json, '$.group') AS grp, max(row_id)
                  FROM events JOIN event_types USING (event_type_id) WHERE name = 'group' GROUP BY {channel_column})

and `AND (e.{channel_column} IS NULL OR e.{channel_column} IN (SELECT ch FROM mine WHERE grp IN ({listed})))` in its
WHERE: a session's group is the one its latest `group` event names."""

INDEX_HEADER = "## Requests made in parallel sessions"

BEFORE_HEADER = "# Requests made in parallel sessions before this one"

BEFORE_NOTE = ("The requests the user made in the gatherer's other sessions before this session started, in order, "
               "as they wrote them: the newest that fit here. They are not addressed to you: do not answer them or "
               "take them up. But the same user gave them, on the same material: a definition, convention, "
               "correction or exclusion stated in one applies to your work too.")

REQUESTS_INTRO = "Every request the user made in this line of work, in order, as they wrote them."
REQUESTS_OMITTED = "[{count} later requests omitted: ids {first}-{last} — read them from the `events` table]"
INDEX_OMITTED = "[later requests omitted: ids from {first} — read them from the `events` table]"
BEFORE_OMITTED = "[earlier requests left out: ids up to {last} — read them from the `events` table]"
FROM_PARALLEL = " — from parallel channel {channel}"
