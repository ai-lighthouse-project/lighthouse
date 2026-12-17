"""Which of the group's other sessions a session is shown, and which of their user messages are the user's requests.

Not every channel is shown to the others. A channel shares only with those of its GROUP: the latest `group` record
in it (GROUP: the platform's, from the folder the actor is in) names it, and a channel with none is in the database's
own group, "" -- so where no channel has one, every channel shares with every other, as before groups. One in another
group is seen neither by its requests, as parallel messages or in the index, nor by its tasks, ranked into the
sections, nor counts for a join (`get_hidden_sessions`). One whose latest `role` record (ROLE: the agent layer's, for a
coordinator agent) says `private` is seen by no other channel, though it sees theirs -- coordinator agents' records of
before step 26 said so; the agent layer's say it no more, a coordinator agent's channel its group's -- and one whose record lists
groups it `reads` (a coordinator agent over several groups, in a group of its own) sees theirs too, as its own. Nor is
a message the actors send one another (`lighthouse actors`, typed into the receiver's conversation as its user's), nor a
watch's news: it is the receiver's to act on, not a request of the user's (`is_user_request`) -- known by the record
the agent layer keeps of its delivery (DELIVERED: who it is from, beside what was typed; `get_delivered`), as its group
and role records are read; a message delivered before step 22.4b, which has none, by its envelope's opening
(`unshared_openings`). The config's `unshared_openings` empty shows them all, as before.

When a channel's group changes -- a `group` record moves it, or another channel into or out of its group, since its
last read (`has_group_changed`) -- what it is shown follows at once (read/parallel.py, build/builds.py's
`rebuild_for_new_group`). A record with no channel -- a stream message, an app's -- that names a group (its payload's
`group`) is shown only to that group's channels (`get_visible_events`)."""

import threading
import os
from typing import AbstractSet, Dict, List, Mapping, NamedTuple, Optional, Tuple

from lighthouse.agents.context.interface import Row, event_text
from lighthouse.agents.context.interface.event_types import CHAT_STORED, DELIVERED, GROUP, ROLE, WORDS
from lighthouse.agents.context.interface.policy import TypeIds
from lighthouse.agents.context.policies.toolkit.properties import channel_filter, channel_of

# ROLE: a channel's role, as the agent layer records it: {role, private} (`get_hidden_sessions`); GROUP: a channel's
# group, as it records it: {group, ...} (`get_hidden_sessions`), each record an id of its own, naming its channel: a
# read returns an id once, where it was first stored, whatever its channel (the catalog's; the policy's `reads`)
OPENING_CHARS = 600             # how far into a message its opening is looked for, past a harness's wrapper (`is_user_request`)
#: The DELIVERED records read so far, by the store's file (and the type's ids there): [the newest row read, {channel:
#: the words of each message delivered to it}, {cid: its channel}, {cid: the row it was stored as}, (apps protocol
#: 1.16) {channel: {words: the AppMessage of an app's message of a class}}, {cid: that AppMessage}, {(channel, app):
#: the row of the app's first record there}, {(channel, app, kind, shared, kept): the opening its messages of that
#: class share}] (`get_delivered`); one lock for every group's reads
DELIVERED_KEPT: Dict[Tuple, List] = {}
DELIVERED_LOCK = threading.Lock()
#: (`get_hidden_sessions`) each store's file's latest ROLE and GROUP record of each channel, as read so far -- [newest
#: row read, {channel: private}, {channel: groups read}, {channel: group}] -- so a read reads those stored since alone,
#: not every one of the file (thousands, each read three or four times a read, on rows spread over the whole log)
ROLES_KEPT: Dict[Tuple, List] = {}
ROLES_LOCK = threading.Lock()
SHARED, KEPT = ("line", "none"), ("line",)      # (1.16) the classes an app's message may be of (model/sender.py's)


class AppMessage(NamedTuple):
    """(apps protocol 1.16) An app's own message to its agent, of a class its manifest declares (read/app_messages.py):
    the app, the kind, what the group's other agents are shown of it (`shared`: "line", its `line` alone; "none",
    nothing; "", as before) and what its agent keeps of it once its turn is over (`kept`: "line", its line and its
    answer; "", the whole), with that line (the app's label and its kind's line, as the platform stamped it) and the
    user's own words it carries, if any (its `words` field: a request they typed in the app), which are never cut to
    the line (`shown`)."""
    app: str
    kind: Optional[str]
    shared: str
    kept: str
    line: str
    words: str = ""

    def shown(self) -> str:
        """What it is shown as, where its class makes it a line: its line, and the user's own words it carries whole
        after it unless the line already holds them."""
        if not self.words or " ".join(self.words.split()) in self.line:
            return self.line
        return f"{self.line}\n{self.words}" if self.line else self.words


class Opening(NamedTuple):
    """(1.16) What an app's messages of one class to a channel start with, learned from their records (`get_delivered`):
    how its messages there from before such records are told (app_messages.py's `app_message_before_records`) -- the
    app, the row of its first record in the channel, the opening (spaces as one), the class."""
    app: str
    first_row: int
    prefix: str
    message: AppMessage


class Delivered(NamedTuple):
    """What was delivered to one channel from other agents (`get_delivered`): each message's words (`said`), the rows
    they were stored as, where the call that stored one said so (CHAT_STORED: its delivery's `cid` and the row), and
    each delivery's `cid` -- an app's note sent at last as a message names the note it was kept as by it (the
    platform's note_follow.ts: the note then left out, external_events.py's `make_stream_messages`). (1.16) Of an app's
    messages of a class (AppMessage), the rows (`apps`) and the words (`app_words`) known as each, and the openings
    learned of each class (`openings`)."""
    words: AbstractSet[str]
    rows: AbstractSet[int]
    cids: AbstractSet[str] = frozenset()
    apps: Mapping[int, AppMessage] = {}
    app_words: Mapping[str, AppMessage] = {}
    openings: Tuple[Opening, ...] = ()


def get_groups_read(payload: dict) -> frozenset:
    """The groups a `role` record says its channel reads (`reads`: a coordinator agent's over several groups)."""
    listed = payload.get("reads") if isinstance(payload, dict) else None
    return frozenset(str(group) for group in listed if group) if isinstance(listed, list) else frozenset()


class HiddenSessions:
    """The channels one channel is not shown (`in`): the private ones (`private`, a set), and those of another group
    than its own (`own`) and those it `reads` (a set of groups, its role record's): a channel's group is `groups'` for
    it, "" (the database's own group) when it has none."""

    def __init__(self, private: set, groups: Dict[str, str], own: str, reads: frozenset = frozenset()):
        self.private, self.groups, self.own, self.reads = private, groups, own, frozenset(reads)

    def is_shown_group(self, group) -> bool:
        """Whether the channels of `group` are shown: its own group, or one it reads."""
        return group == self.own or group in self.reads

    def is_in_shown_group(self, channel_id) -> bool:
        """Whether `channel_id` is in a group shown, private or not."""
        return self.is_shown_group(self.groups.get(channel_id, ""))

    def __contains__(self, channel_id) -> bool:
        return channel_id in self.private or not self.is_in_shown_group(channel_id)


class Visibility:
    """A part of ProactiveContextManager (policy.py): who a session is shown."""

    def get_hidden_sessions(self, conn, types: TypeIds, channel_id) -> HiddenSessions:
        """The channels `channel_id` is not shown (`in`): those whose latest ROLE record says `private`, and those of
        another group than its own -- a channel's group the latest GROUP record in it names, "" without one."""
        role_ids, ids = types.of(ROLE), types.of(ROLE, GROUP)
        key = (getattr(conn, "path", None), tuple(sorted(ids)))
        top = conn.high_water()
        with ROLES_LOCK:
            kept = ROLES_KEPT.get(key) if key[0] is not None else None
            if kept is None or kept[0] > top:            # (a file made again: read whole)
                kept = [0, {}, {}, {}]
                if key[0] is not None:
                    ROLES_KEPT[key] = kept
            private, reads, group = kept[1], kept[2], kept[3]
            for row in conn.rows(kept[0], ids):
                kept[0] = max(kept[0], row.row_id)
                row_channel = channel_of(row)
                if row_channel is None or not isinstance(row.payload, dict):
                    continue
                if row.type.id in role_ids:
                    private[row_channel] = bool(row.payload.get("private"))
                    reads[row_channel] = get_groups_read(row.payload)
                else:
                    group[row_channel] = str(row.payload.get("group") or "")
            return HiddenSessions({session for session, is_private in private.items() if is_private}, dict(group),
                                  group.get(channel_id, ""), reads.get(channel_id, frozenset()))

    def has_group_changed(self, conn, types: TypeIds, channel_id, since_row: int) -> bool:
        """Whether what the channel is shown changed groups after `since_row`: a GROUP record stored since moved a
        channel from one group to another (its `was` given, and not its `group`) -- this one, or another into or out
        of this one's group. A first record (no `was`: an actor starting) changes nothing of the others': its
        requests come to them as any new session's do."""
        group_moves, role_ids = [], types.of(ROLE)
        for row in conn.rows(since_row, types.of(GROUP, ROLE)):
            payload = row.payload if isinstance(row.payload, dict) else {}
            if row.type.id in role_ids:
                if channel_of(row) == channel_id and "reads" in payload:
                    return True                       # the groups it reads changed (the platform writes them so)
            elif "was" in payload and str(payload.get("group") or "") != str(payload.get("was") or ""):
                group_moves.append((channel_of(row), str(payload.get("group") or ""), str(payload.get("was") or "")))
        if not group_moves:
            return False
        hidden = self.get_hidden_sessions(conn, types, channel_id)
        return any(moved == channel_id or hidden.is_shown_group(group) or hidden.is_shown_group(was) for moved, group, was in group_moves)

    def get_groups_read_before(self, conn, types: TypeIds, channel_id, row_id: int) -> frozenset:
        """The groups the channel read before the row `row_id`: its latest `role` record before it's."""
        groups_read = frozenset()
        for row in conn.rows(0, types.of(ROLE)):
            if row.row_id >= row_id:
                break
            if channel_of(row) == channel_id and isinstance(row.payload, dict):
                groups_read = get_groups_read(row.payload)
        return groups_read

    def get_delivered(self, conn, types: TypeIds) -> Mapping[str, Delivered]:
        """{channel: what was delivered to it from another agent, or as a watch's news (Delivered)} -- the agent
        layer's DELIVERED records (each the text typed, who it is from, and its send's `cid`), each message's words as
        `said` says them, and the row each was stored as: the CHAT_STORED record of its `cid` (the context service's,
        as it stores it), which knows a message whatever its harness made of its words. Kept between reads, by the
        store's file (DELIVERED_KEPT): a read reads those stored since the last one's alone (a few hundred in a home a
        month old: 15 ms a read, read whole each time); one made again, read again whole."""
        ids = types.of(DELIVERED)
        if not ids:
            return {}
        stored_ids = types.of(CHAT_STORED)
        key = (getattr(conn, "path", None), tuple(sorted(ids | stored_ids)))
        top = conn.high_water()
        with DELIVERED_LOCK:
            kept = DELIVERED_KEPT.get(key)
            if kept is None or kept[0] > top:
                # newest row; channel -> words; cid -> channel; cid -> row; (1.16) channel -> {words: AppMessage};
                # cid -> AppMessage; (channel, app) -> its first record's row; (channel, app, class) -> its opening
                kept = DELIVERED_KEPT[key] = [0, {}, {}, {}, {}, {}, {}, {}]
            for row in conn.rows(kept[0], ids | stored_ids):
                kept[0] = max(kept[0], row.row_id)
                payload = row.payload if isinstance(row.payload, dict) else {}
                cid = payload.get("cid")
                if row.type.id in stored_ids:
                    if isinstance(cid, str) and isinstance(payload.get("row"), int):
                        kept[3][cid] = payload["row"]
                    continue
                row_channel = channel_of(row)
                sender = payload.get("sender")
                app = sender.get("id") if isinstance(sender, dict) and sender.get("from") == "app" else None
                if row_channel is not None and isinstance(app, str) and app:
                    first = kept[6].get((row_channel, app))
                    kept[6][(row_channel, app)] = row.row_id if first is None else min(first, row.row_id)
                if isinstance(sender, dict) and sender.get("by_user") is True:
                    continue                    # (an app carrying the user's own words: their request still)
                if row_channel is not None and isinstance(payload.get("text"), str) and isinstance(sender, dict):
                    words = said(payload["text"])
                    kept[1].setdefault(row_channel, set()).add(words)
                    if isinstance(cid, str) and cid:
                        kept[2][cid] = row_channel
                    message = app_message_of(sender) if app else None
                    if message is not None:
                        kept[4].setdefault(row_channel, {})[words] = message
                        if isinstance(cid, str) and cid:
                            kept[5][cid] = message
                        opening = (row_channel, app, message.kind, message.shared, message.kept)
                        start = words[:OPENING_CHARS]
                        kept[7][opening] = os.path.commonprefix([kept[7][opening], start]) if opening in kept[7] else start
            rows: Dict[str, set] = {}
            cids: Dict[str, set] = {}
            apps: Dict[str, Dict[int, AppMessage]] = {}
            for cid, channel in kept[2].items():
                cids.setdefault(channel, set()).add(cid)
                if cid in kept[3]:
                    rows.setdefault(channel, set()).add(kept[3][cid])
                    if cid in kept[5]:
                        apps.setdefault(channel, {})[kept[3][cid]] = kept[5][cid]
            openings: Dict[str, List[Opening]] = {}
            for (channel, app, kind, shared, kept_as), prefix in kept[7].items():
                openings.setdefault(channel, []).append(Opening(app, kept[6].get((channel, app), 0), prefix,
                                                                AppMessage(app, kind, shared, kept_as, "")))
            return {channel: Delivered(frozenset(words), frozenset(rows.get(channel, ())),
                                       frozenset(cids.get(channel, ())), apps.get(channel, {}),
                                       dict(kept[4].get(channel, {})), tuple(openings.get(channel, ())))
                    for channel, words in kept[1].items()} if kept[1] else {}

    def is_user_request(self, row: Row, delivered: Mapping[str, Delivered] = {}) -> bool:
        """Whether another channel's user message is shown to this one as its user's request: not a message another
        agent sent it, nor a watch's news -- one its delivery's record names (`delivered`: `get_delivered`'s), by the
        row it was stored as, else its words the same; or, events before step 22.4b (no record of who a message was from), one that opens a line with
        one of `unshared_openings` -- at its start, or past the wrapper its harness put round it (a mid-turn note, a
        paste's tags). The config's `unshared_openings` empty: every one shown."""
        openings = self.config.unshared_openings
        if not openings:
            return True
        sent = delivered.get(channel_of(row) or "")
        if sent:
            if row.row_id in sent.rows:
                return False
            words = row.properties.get(WORDS)          # (its words as its harness's rules read them; else its text)
            if said(words if isinstance(words, str) else event_text(row) or "") in sent.words:
                return False
        head = (event_text(row) or "")[:OPENING_CHARS]
        return not any(line.lstrip().startswith(openings) for line in head.split("\n"))

    def get_visible_events(self, conn, types: TypeIds, channel_id, verbatim_start: int, name: str) -> list:
        """The events of type `name` the channel can see from `verbatim_start` on -- the
        verbatim part of the context; those a build has condensed past are
        not looked at -- in row order."""
        rows = conn.rows(after_row=max(verbatim_start - 1, 0), match=channel_filter(channel_id), type_ids=types.of(name))
        if not any(channel_of(row) is None and isinstance(row.payload, dict) and "group" in row.payload for row in rows):
            return rows
        hidden = self.get_hidden_sessions(conn, types, channel_id)        # a record with no channel, for one group: its channels'
        return [row for row in rows if channel_of(row) is not None or not isinstance(row.payload, dict)
                or hidden.is_shown_group(str(row.payload.get("group", hidden.own) or ""))]


def said(text: str) -> str:
    """A message's words, to match a delivered one with what its harness stored: its spaces as one."""
    return " ".join(text.split())


def app_message_of(sender: dict) -> Optional[AppMessage]:
    """(1.16) An app's message's class, as the record of its delivery says it (its sender's `shared`, `kept` and
    `line`, the platform's stamp of its manifest's): None for one of neither -- shown as before."""
    shared = sender.get("shared") if sender.get("shared") in SHARED else ""
    kept = sender.get("kept") if sender.get("kept") in KEPT else ""
    if not shared and not kept:
        return None
    line = sender.get("line") if isinstance(sender.get("line"), str) else ""
    kind = sender.get("kind") if isinstance(sender.get("kind"), str) else None
    fields = sender.get("fields") if isinstance(sender.get("fields"), dict) else {}
    words = fields.get("words") if isinstance(fields.get("words"), str) else ""
    return AppMessage(str(sender.get("id")), kind, shared, kept, " ".join(line.split()), words.strip())
