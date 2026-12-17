"""An app's own messages to its agent (apps protocol 1.16): what the group's other agents are shown of each, and what its
agent keeps of it once the turn it started is over -- as the app's manifest declares its kind, stamped by the platform
onto the record of its delivery (DELIVERED: its sender's `shared`, `kept` and `line`; visibility.py's `get_delivered`).

  shared "line"  a request the user made in the app (a question typed in its panel, a button asking for a draft): the
                 other agents' requests made in parallel, the user's earlier requests and the related tasks show it as
                 its line -- and the words the user typed, whole, where the message carries them (its `words` field:
                 AppMessage's `shown`) -- never the data the message carries (`shown_request`, `other_requests_shown`,
                 `share_turns`)
  shared "none"  the app's own work (sorting new mail, picking the day's papers): never shown to them -- nor the turn it
                 started, in the related tasks
  kept "line"    once its turn is over, the agent's own history keeps its line (and the user's words it carries,
                 whole) and the agent's answer, not the rest of its words and the steps taken on them (`keep_turns` for the sections and the builds, `keep_verbatim` for the
                 running task word for word)

A message of no class -- an app that declares neither, the user's own words an app carries (`by_user`, which takes
neither), another agent's -- is shown as before. One delivered before such records (an app's message from before 1.16
records, or its agent's first message before agents.start took a kind) is told by the opening the app's later messages
of a class share in the same channel (`app_message_before_records`): only before the app's first record there --
after it, every message of the app's has one, so a message without is the user's -- and only by an opening of
OPENING_LEAST characters at least, all the classes it matches agreeing."""

from typing import Dict, FrozenSet, Iterator, List, Optional, Tuple

from lighthouse.agents.context.interface import event_text
from lighthouse.agents.context.interface.event_types import AGENT_MESSAGE, WORDS
from lighthouse.agents.context.interface.policy import TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.properties import channel_of
from .. import tables
from .messages import APP_MESSAGE, make_message
from .visibility import AppMessage, Delivered, Visibility, said

OPENING_LEAST = 8           # the shortest opening of an app's messages that tells its older ones apart
LINE_MOST = 300             # the most of an older message's first line it is shown as
REPLY_MOST = 600            # the most of the agent's answer a kept turn shows


def words_of(row) -> str:
    """A message's words as its harness's rules read them (WORDS: past a paste's or a mid-turn note's wrapper), else
    its text."""
    words = row.properties.get(WORDS) if row.properties else None
    return words if isinstance(words, str) else (event_text(row) or "")


class AppMessages(Visibility):
    """A part of ProactiveContextManager (policy.py): an app's own messages, as their class says."""

    def app_message(self, row, delivered: Dict[str, Delivered]) -> Optional[AppMessage]:
        """The class of a user message of the channel's, an app's message of one (AppMessage) -- by the row its
        delivery was stored as, else its words, else, with no record of it at all, by the opening the app's messages
        of a class share there (`app_message_before_records`) -- or None: shown as before."""
        sent = delivered.get(channel_of(row) or "")
        if not sent:
            return None
        got = sent.apps.get(row.row_id)
        if got is not None:
            return got
        words = said(words_of(row))
        got = sent.app_words.get(words)
        if got is not None:
            return got
        if row.row_id in sent.rows or words in sent.words:
            return None                               # its record says it is of no class
        return self.app_message_before_records(row.row_id, words, sent)

    @staticmethod
    def app_message_before_records(row_id: int, words: str, sent: Delivered) -> Optional[AppMessage]:
        """The class of a message with no record of its delivery, stored before the app's first record in its channel,
        whose words start with what the app's messages of that class there share (an opening of OPENING_LEAST
        characters at least) -- every class it matches the same, else None; its line its words' first. A message
        stored after the app's first record there is never one: every message of the app's has a record since."""
        matched = [o.message for o in sent.openings
                   if row_id < o.first_row and len(o.prefix) >= OPENING_LEAST and words.startswith(o.prefix)]
        if not matched or len({(m.app, m.shared, m.kept) for m in matched}) != 1:
            return None
        line = words.strip().split("\n")[0].strip()
        line = line if len(line) <= LINE_MOST else line[:LINE_MOST - 1] + "…"
        kinds = {m.kind for m in matched}
        return matched[0]._replace(kind=kinds.pop() if len(kinds) == 1 else None, line=line)

    def app_classes(self, rows, types: TypeIds, delivered: Dict[str, Delivered]) -> Dict[int, AppMessage]:
        """{row: its class} of the user messages of `rows` that are an app's messages of one."""
        if not delivered:
            return {}
        user_ids, out = types.of(*self.type_groups.user), {}
        for row in rows:
            if row.type.id in user_ids:
                got = self.app_message(row, delivered)
                if got is not None:
                    out[row.row_id] = got
        return out

    # ---- what the group's other agents are shown (`shared`)

    def shown_request(self, row, delivered: Dict[str, Delivered]) -> Optional[str]:
        """What another channel's user message is shown as among the user's requests: an app's request (shared
        "line") as its line, an app's own work (shared "none") as nothing (None), any other as before -- its text when
        it is the user's (`is_user_request`), else None."""
        app = self.app_message(row, delivered)
        if app is not None and app.shared:
            return app.shown() if app.shared == "line" and app.shown() else None
        return (event_text(row) or "") if self.is_user_request(row, delivered) else None

    def other_requests_shown(self, conn, types: TypeIds, channel_id, hidden, delivered: Dict[str, Delivered],
                             after_row: int = 0) -> Tuple[list, FrozenSet[int]]:
        """(the other channels' requests a channel is shown -- `history.other_requests`, those of a channel it is not
        hidden and `shown_request` keeps -- each an app's request's as its line; the rows shown as their line, which a
        build's cleaned text must not replace)."""
        lines: Dict[int, str] = {}

        def keep(row) -> bool:
            if channel_of(row) in hidden:
                return False
            app = self.app_message(row, delivered)
            if app is not None and app.shared:
                if app.shared == "line" and app.shown():
                    lines[row.row_id] = app.shown()
                    return True
                return False
            return self.is_user_request(row, delivered)
        found = history.other_requests(conn, types, self.type_groups, self.tokenizer, channel_id, after_row, keep=keep)
        for _, entry in found:
            if entry.row_id in lines:
                entry.text = lines[entry.row_id]
                entry.tokens = self.tokenizer.count(entry.text)
        return found, frozenset(lines)

    def other_requests_paged(self, conn, types: TypeIds, channel_id, hidden, delivered: Dict[str, Delivered], *,
                             newest_first: bool = False, before_row: Optional[int] = None,
                             cleaned: bool = True) -> Iterator[Tuple[Optional[str], history.Entry]]:
        """`other_requests_shown`'s requests -- the same ones, worded the same -- below `before_row`, oldest first or
        the newest first, read a page at a time as they are asked for (`history.other_requests_read`): a section that
        stops once its budget is full reads no further. `cleaned`: each shown as its build's cleaned text, where it has
        one (an app's request shown as its line keeps its line), a page at a time."""
        lines: Dict[int, str] = {}

        def keep(row) -> bool:
            if channel_of(row) in hidden:
                return False
            app = self.app_message(row, delivered)
            if app is not None and app.shared:
                if app.shared == "line" and app.shown():
                    lines[row.row_id] = app.shown()
                    return True
                return False
            return self.is_user_request(row, delivered)

        page: List[Tuple[Optional[str], history.Entry]] = []

        def flush():
            if cleaned:
                tables.apply_cleaned_texts(conn, [entry for _, entry in page if not entry.lined])
            yield from page
            page.clear()

        for channel, entry in history.other_requests_read(conn, types, self.type_groups, self.tokenizer, channel_id,
                                                           newest_first=newest_first, before_row=before_row, keep=keep):
            if entry.row_id in lines:
                entry.text = lines[entry.row_id]
                entry.tokens = self.tokenizer.count(entry.text)
                entry.lined = True                       # (shown as its line: no cleaned text replaces it)
            page.append((channel, entry))
            if len(page) >= history.PAGE:
                yield from flush()
        yield from flush()

    def cleaned_as_read(self, conn, entries):
        """`entries` -- (channel, entry), read as they are asked for -- each shown as its build's cleaned text where it
        has one (one an app's request shown as its line keeps its line), a page at a time as they are read."""
        page = []
        for item in entries:
            page.append(item)
            if len(page) >= history.PAGE:
                tables.apply_cleaned_texts(conn, [e for _, e in page if not e.lined])
                yield from page
                page = []
        tables.apply_cleaned_texts(conn, [e for _, e in page if not e.lined])
        yield from page

    def share_turns(self, turns: List[history.Turn], classes: Dict[int, AppMessage]) -> List[history.Turn]:
        """Another channel's turns as the channel is shown them, in the related tasks: one an app's own work started
        (shared "none") left out, one an app's request started (shared "line") opened by its line."""
        out = []
        for turn in turns:
            app = classes.get(turn.first_row)
            if app is not None and app.shared == "none":
                continue
            if app is not None and app.shared == "line" and app.shown():
                first = turn.entries[0]
                first.text = app.shown()
                first.tokens = self.tokenizer.count(first.text)
            out.append(turn)
        return out

    # ---- what its own agent keeps (`kept`)

    def keep_turns(self, turns: List[history.Turn], classes: Dict[int, AppMessage]) -> List[history.Turn]:
        """The channel's own turns as its sections and builds read them: each an app's message of kept "line" started,
        but the latest, its line and the agent's last answer in it alone."""
        for turn in turns[:-1]:
            app = classes.get(turn.first_row)
            if app is None or app.kept != "line":
                continue
            first = turn.entries[0]
            first.text = app.shown() or first.text.strip().split("\n")[0]
            first.tokens = self.tokenizer.count(first.text)
            answers = [entry for entry in turn.entries[1:] if entry.is_message and not entry.is_user and entry.text.strip()]
            turn.entries = [first] + answers[-1:]
        return turns

    def keep_verbatim(self, conn, types: TypeIds, rows, verbatim_rows, channel_id) -> Tuple[list, List[tuple]]:
        """(the verbatim part's rows, the messages standing in for those left out): each turn of it an app's message of
        kept "line" started, but the latest, left out -- the message and every step of it but the pinned rows -- for
        one message (APP_MESSAGE) at its place: its line, where its rows are, and the agent's last answer in it."""
        delivered = self.get_delivered(conn, types)
        user_ids = types.of(*self.type_groups.user)
        opened = [row.row_id for row in rows if row.type.id in user_ids]
        if len(opened) < 2 or not delivered:
            return verbatim_rows, []
        latest = opened[-1]
        classes = {row_id: app for row_id, app in self.app_classes(
            [row for row in verbatim_rows if row.row_id != latest], types, delivered).items() if app.kept == "line"}
        if not classes:
            return verbatim_rows, []
        pinned_ids = types.of(*self.type_groups.pinned)
        out, left_out, current = [], [], None
        for row in verbatim_rows:
            if row.type.id in user_ids:
                current = None
                if row.row_id in classes:
                    current = [classes[row.row_id], [row]]
                    left_out.append(current)
                    continue
            if current is not None and row.type.id not in pinned_ids:
                current[1].append(row)
                continue
            out.append(row)
        messages = []
        for app, turn_rows in left_out:
            first, last = turn_rows[0].row_id, turn_rows[-1].row_id
            answers = [event_text(row) or "" for row in turn_rows if row.type.name == AGENT_MESSAGE]
            answer = " ".join((answers[-1] if answers else "").split())
            answer = answer if len(answer) <= REPLY_MOST else answer[:REPLY_MOST - 1] + "…"
            line = app.shown() or (event_text(turn_rows[0]) or "").strip().split("\n")[0]
            text = self.config.app_message_kept.format(
                line=line, first=first, last=last, db_path=conn.path,
                reply=self.config.app_message_reply.format(reply=answer) if answer else "")
            made_id, item, tokens = make_message(conn, self.format, self.tokenizer, channel_id, text, APP_MESSAGE,
                                                 f"rows {first}-{last}")
            messages.append(("made", first, item, (made_id, tokens)))
        return out, messages
