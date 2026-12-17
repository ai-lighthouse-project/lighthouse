"""The group's other sessions in a session's context: the requests the user made to them, their tasks, and how a
session is told when its group changes. Which of them it is shown is read/visibility.py's.

When a channel's group changes (visibility.py's `has_group_changed`), what it is shown follows at once: the parallel
requests are worked out at every read, and the block of requests made before it began is made again. Its sections,
made from the build it uses, are built again at that read, which waits for it as for a join (build/builds.py's
`rebuild_for_new_group`): a `regrouped` build, for a channel with a build of its own, adopted mid-turn and whatever its
size; a `join` again, for one whose context came from a join or that has none. Its parallel mark moves up with it, so
a joined channel's past requests come in the index, not one by one. A short message says what changed, at the
record's place (`make_group_change_notes`).

Each request the user made to another channel since the build in
use (since the start, before one) is a developer message (`parallel_message`)
placed, the first time it is shown, just before this channel's latest user
message -- and kept there after (where the channel's last read had it), so
a later user message does not move it and the context only grows at its end. Requests
before the build's mark are in its index section instead. All three are made items,
remade on every read and never reused as sections.

With no build in use, the requests made before the channel's first row are messages too while
they fit within all_task_tokens + parallel_index_tokens; past that -- a session that started
in a busy group and has not taken up its join -- they are one block, the newest that fit
(`make_earlier_requests_block`), made at the channel's first read without a build and reused after, so
it neither moves nor changes. Those made since the channel's first row are messages, as
after a build's mark."""

from dataclasses import replace
from typing import Callable, Dict, List, Optional, Tuple

from lighthouse.agents.context.interface import event_text, property_column
from lighthouse.agents.context.interface.event_types import ALONE, CHANNEL, GROUP, ROLE
from lighthouse.agents.context.interface.policy import TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.properties import channel_filter, channel_of
from .. import tables
from . import sections
from .messages import GROUP_CHANGE, PARALLEL_BEFORE, PARALLEL_REQUEST, make_message
from .app_messages import AppMessages
from .visibility import get_groups_read


class ParallelSessions(AppMessages):
    """A part of ProactiveContextManager (policy.py): the other sessions' work, shown."""

    def make_group_change_notes(self, conn, types: TypeIds, channel_id, verbatim_start: int) -> List[tuple]:
        """("made", row_id, item, (made_id, tokens)) for each change of groups in the verbatim part that changed what
        the channel is shown (`has_group_changed`): its own move (`group_moved`), or a run of other channels' moves into or out
        of its group -- records stored one after another, as a folder's move writes them -- as one message
        (`group_joined`, `group_left`), at its first record's place."""
        group_type_ids, role_ids = types.of(GROUP), types.of(ROLE)
        rows = conn.rows(after_row=max(verbatim_start - 1, 0), type_ids=group_type_ids | role_ids) if group_type_ids else []
        group_moves = [(row, row.payload) for row in rows if isinstance(row.payload, dict) and (
            (row.type.id in role_ids and channel_of(row) == channel_id and "reads" in row.payload)
            or (row.type.id not in role_ids and "was" in row.payload
                and str(row.payload.get("group") or "") != str(row.payload.get("was") or "")))]
        if not group_moves:
            return []
        config = self.config
        hidden = self.get_hidden_sessions(conn, types, channel_id)
        reads_before: Optional[frozenset] = None             # what it read before each role record: the note says the change

        def named(name, group_id: str) -> str:
            return str(name) if name else (f"group {group_id}" if group_id else config.group_own)

        notes, current_run, last_row = [], None, None                 # notes: [row_id, kind, text or [channels]]
        for row, payload in group_moves:
            if row.type.id in role_ids:                        # the groups it reads, changed
                groups_now = get_groups_read(payload)
                if reads_before is None:
                    reads_before = self.get_groups_read_before(conn, types, channel_id, row.row_id)
                added, removed = sorted(groups_now - reads_before), sorted(reads_before - groups_now)
                reads_before = groups_now
                names = payload.get("names") if isinstance(payload.get("names"), dict) else {}
                notes += [[row.row_id, "moved", text.format(groups=", ".join(str(names.get(group) or group) for group in which))]
                         for text, which in ((config.reads_added, added), (config.reads_removed, removed)) if which]
                current_run = None
                last_row = row.row_id
                continue
            group, was, moved = str(payload.get("group") or ""), str(payload.get("was") or ""), channel_of(row)
            if moved == channel_id:
                new_name, old_name = named(payload.get("name"), group), named(payload.get("was_name"), was)
                notes.append([row.row_id, "moved", config.group_alone.format(was=old_name) if group.startswith(ALONE)
                             else config.group_back.format(group=new_name) if was.startswith(ALONE)
                             else config.group_moved.format(group=new_name, was=old_name)])
                current_run = None
            elif hidden.is_shown_group(group) != hidden.is_shown_group(was):
                kind = "joined" if hidden.is_shown_group(group) else "left"
                if current_run is not None and current_run[1] == kind and row.row_id == last_row + 1:
                    current_run[2].append(moved)
                else:
                    current_run = [row.row_id, kind, [moved]]
                    notes.append(current_run)
            else:
                current_run = None
            last_row = row.row_id
        out = []
        for row_id, kind, what in notes:
            text = what if kind == "moved" else (config.group_joined if kind == "joined" else config.group_left).format(
                channels=", ".join(what))
            made_id, item, tokens = make_message(conn, self.format, self.tokenizer, channel_id, text, GROUP_CHANGE, f"group {row_id}")
            out.append(("made", row_id, item, (made_id, tokens)))
        return out

    def get_other_sessions_tasks(self, conn, types: TypeIds, channel_id,
                    stopped: Callable[[], bool] = lambda: False, *, messages_only: bool = False) -> Tuple[List, Dict]:
        """The visible channels' tasks and their turns. Adoption renders the related tasks as messages only.
        Keep all turn openings: `history.locate` compares their row IDs with each stored task's span and
        counts its message tokens. Stop between channels when the harness has given up (`Read.stopped`)."""
        groups = self.type_groups
        read_groups = replace(groups, tools=(), pinned=(), verbatim=()) if messages_only else groups
        tasks_found, turns_by_channel, hidden = [], {}, self.get_hidden_sessions(conn, types, channel_id)
        delivered = self.get_delivered(conn, types)
        for other in tables.get_channels_with_tasks(conn):
            if stopped():
                break
            if other == channel_id or other is None or other in hidden:
                continue
            rows = history.rows(conn, types, read_groups, other)
            _, turns = history.split(rows, types, groups, self.tokenizer)
            tables.apply_cleaned_texts(conn, [turn.entries[0] for turn in turns])
            turns = self.share_turns(turns, self.app_classes(rows, types, delivered))   # (1.16) an app's: as shared
            turns_by_channel[other] = turns
            tasks_found += history.locate(tables.get_own_tasks(conn, other), turns)
        return tasks_found, turns_by_channel

    # ---- the user's requests to the other sessions

    def get_parallel_request_text(self, conn, channel_id, text: str) -> str:
        """A request of channel `channel_id`'s, worded as the config's `parallel_message`."""
        return self.config.parallel_message.format(text=text, channel=channel_id, db_path=conn.path,
                                                   channel_column=property_column(CHANNEL))

    def make_parallel_requests(self, conn, types: TypeIds, channel_id, after_row: int) -> List[tuple]:
        """(made_id, item, tokens, its row id) for each user message stored in
        another channel after `after_row`, oldest first."""
        out, hidden, delivered = [], None, None
        for row in conn.rows(after_row, types.of(*self.type_groups.user), differ=channel_filter(channel_id)):
            other = channel_of(row)
            if other is None or other == channel_id:
                continue
            if hidden is None:
                hidden = self.get_hidden_sessions(conn, types, channel_id)
            if other in hidden:
                continue
            if delivered is None:                     # (read at the first request it may be)
                delivered = self.get_delivered(conn, types)
            shown = self.shown_request(row, delivered)   # (1.16) an app's request as its line, its own work not at all
            if shown is None:
                continue
            made_id, item, tokens = make_message(conn, self.format, self.tokenizer, channel_id, self.get_parallel_request_text(conn, other, shown),
                                              PARALLEL_REQUEST, f"request {row.row_id}")
            out.append((made_id, item, tokens, row.row_id))
        return out

    def get_request_positions(self, conn, refs: list, verbatim_from: int, rows, types: TypeIds, channel_id,
                        parallel_requests: List[tuple], last_read: Optional[dict]) -> List[int]:
        """Where in the context each of `parallel_requests` goes, before any is inserted: where it was in the
        channel's last read (`get_last_read_positions`) -- before the row it came before, or, shown last, before
        the first row after the one it came after -- or, that row condensed away, before the first
        row of the verbatim part (`refs[verbatim_from:]`) after it. A request not shown before goes
        before this channel's latest user message, the call being at it; mid-turn (a step of the
        agent's own after that message), or with none, at the end. Not before the turn's steps: a
        thinking block counts, and the model reads it, only after the history it was written in, so
        a request put before them would leave out all the turn's thinking so far."""
        own_rows = [row for row in rows if channel_of(row) == channel_id]
        user_message_rows = [row.row_id for row in own_rows if history.opens_turn(row, types, self.type_groups)]
        latest_request_row = user_message_rows[-1] if user_message_rows else None
        steps = types.of(*self.type_groups.messages, *self.type_groups.tools, *self.type_groups.verbatim)
        if latest_request_row is not None and any(row.row_id > latest_request_row and row.type.id in steps for row in own_rows):
            latest_request_row = None                                # mid-turn: a new one goes at the end
        came_before, came_after = self.get_last_read_positions(conn, last_read)
        places = []
        for _, _, _, row in parallel_requests:
            if row in came_after:                             # shown last: right after the row it followed
                anchor = came_after[row] + 1
            else:
                anchor = came_before.get(row, latest_request_row)
            position = len(refs) if anchor is None else next(
                (i for i in range(verbatim_from, len(refs)) if refs[i].row_id is not None and refs[i].row_id >= anchor),
                len(refs))
            places.append(position)
        return places

    def get_last_read_positions(self, conn, last_read: Optional[dict]) -> Tuple[Dict[int, int], Dict[int, int]]:
        """({request row: the row it came before}, {request row: the row it came after}) for each other
        channel's request the channel's last read showed (its made item's source names the request):
        the second for one shown last, with no row after it (shown mid-turn, at the end). Every request
        since the build's mark is shown on every read, so the last read has each one shown before, in
        its place."""
        refs = last_read["refs"] if last_read else []
        made_ids = [ref.made_id for ref in refs if ref.made_id is not None]
        if not made_ids:
            return {}, {}
        sources = dict(conn.execute(f"SELECT made_id, source FROM _made_items WHERE name = ? AND made_id IN "
                                    f"({','.join('?' * len(made_ids))})", [PARALLEL_REQUEST, *made_ids]).fetchall())
        out, waiting, previous = {}, [], None
        for ref in refs:
            if ref.made_id in sources and str(sources[ref.made_id]).startswith("request "):
                waiting.append(int(str(sources[ref.made_id]).split()[1]))
            elif ref.row_id is not None:
                out.update((request, ref.row_id) for request in waiting)
                waiting, previous = [], ref.row_id
        return out, ({request: previous for request in waiting} if previous is not None else {})

    def make_earlier_requests_block(self, conn, types: TypeIds, rows, channel_id, last_read: Optional[dict]) -> Tuple[List[tuple], int]:
        """With no build in use: ([(made_id, item, tokens)] of one block of the other channels'
        requests made before the channel's first row, or [] when they fit as messages), and the row
        after which `make_parallel_requests` shows them one by one -- 0, all, without a block.

        As messages they would be at most all_task_tokens + parallel_index_tokens, the budget a
        session that joined gets for them; past it, the block holds the newest that fit it
        (`sections.requests_before`). Made at the first read without a build that needs it and reused
        after (the channel's last read, made without a build, has it), so later reads extend the
        same context."""
        config = self.config
        start = next((row.row_id for row in rows if channel_of(row) == channel_id), None)
        if start is None:
            return [], 0
        if last_read and tables.get_basis(last_read) is None:
            made_ids = [ref.made_id for ref in last_read["refs"] if ref.made_id is not None]
            kept = [(made_id, item, tokens) for made_id, (name, item, tokens) in conn.made_items(made_ids).items()
                    if name == PARALLEL_BEFORE]
            if kept and not self.has_group_changed(conn, types, channel_id, last_read.get("row_id") or 0):
                return kept[:1], start
        if start <= 1:  # Other requests come from rows strictly between 0 and start.
            return [], 0
        hidden, delivered = self.get_hidden_sessions(conn, types, channel_id), self.get_delivered(conn, types)
        budget, used = config.all_task_tokens + config.parallel_index_tokens, 0
        # (the newest first, a page at a time, read only as far as asked: whether they fit as messages, each worded
        # as `get_parallel_request_text` words it, then the block of the newest that fit -- never the group's whole
        # history of them, 15,000 on a full client: 12 s from disk; each shown in the block as its cleaned text)
        newest = history.Lazy(self.other_requests_paged(conn, types, channel_id, hidden, delivered, newest_first=True,
                                                        before_row=start, cleaned=False))
        for other_channel, entry in newest:
            used += self.tokenizer.count(self.get_parallel_request_text(conn, other_channel, entry.text or ""))
            if used > budget:
                break
        else:
            return [], 0                                  # they fit: each a message, as always
        block = sections.requests_before(self.cleaned_as_read(conn, newest), budget, self.tokenizer)
        made_id, item, tokens = make_message(conn, self.format, self.tokenizer, channel_id, block,
                                             PARALLEL_BEFORE, f"requests before {start}")
        return [(made_id, item, tokens)], start
