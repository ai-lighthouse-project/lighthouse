"""The build a read uses (`choose_build`): the one the channel's last read was made from, or a newer ready one, laid out
as history sections when it is taken up (`adopt_build`) -- at a user message, when the context is over
max_context_tokens, or at a later call of the turn a new task's build was made for (`is_build_for_this_turn`) -- and
refused when its sections are no smaller than the history they replace (`get_not_smaller_reason`). Adopted, it cuts
the running task after its last event when the context would not otherwise fit (`get_verbatim_start`): the running
task, condensed, is "This task so far", and only what comes after it is verbatim."""

from typing import List, Optional, Tuple

from lighthouse.agents.context.interface.event_types import CONTEXT_STREAM, ENVIRONMENT_UPDATE
from lighthouse.agents.context.interface.policy import Read, TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.properties import channel_filter, channel_of
from .. import tables
from ..build.builds import CURRENT_REQUEST
from . import sections
from .messages import APP_MESSAGE, GROUP_CHANGE, GUIDE, LEFT_OUT, PARALLEL_BEFORE, PARALLEL_REQUEST

# The made items a read makes again every time -- the messages, notices, parallel requests, notes and the guide: of
# the last read's made items, only the sections are reused (`choose_build`).
REMADE_EVERY_READ = (CONTEXT_STREAM, ENVIRONMENT_UPDATE, PARALLEL_REQUEST, PARALLEL_BEFORE, LEFT_OUT, GUIDE, GROUP_CHANGE,
                     APP_MESSAGE)


class Adoption:
    """A part of ProactiveContextManager (policy.py): which build a read's sections come from."""

    def choose_build(self, conn, types: TypeIds, rows, latest_build, last_read, may_switch_build: bool,
               read: Read) -> Tuple[Optional[dict], List[int]]:
        """(the build in use, its section items' made_ids in order), or
        (None, []). A ready build newer than the last read's is switched to
        when `may_switch_build` -- at a user message, when the context is over
        max_context_tokens, or at a later call of the turn a new task's build was
        made for (`is_build_for_this_turn`) -- and laid out then (`adopt_build`)."""
        if may_switch_build and tables.is_waiting(latest_build, last_read):
            made_ids = self.adopt_build(conn, types, rows, latest_build, read)
            if made_ids is not None:
                return tables.get_build(conn, latest_build["build_id"]), made_ids          # its cut as adoption set it
        used = tables.get_basis(last_read)
        if used is None:
            return None, []
        made_ids = [ref.made_id for ref in last_read["refs"] if ref.made_id is not None]
        names = conn.made_items(made_ids)
        return tables.get_build(conn, used), [made_id for made_id in made_ids if names[made_id][0] not in REMADE_EVERY_READ]

    def is_build_for_this_turn(self, build: Optional[dict], rows, types: TypeIds) -> bool:
        """Whether `build` is a new task's build made at this turn's own user message: its check found
        the new task there, and the read at it went on without it (the build took longer than the read
        waited). It is taken up at the turn's next call, not at the next user message: the sections
        replace only what came before the turn, and the turn itself stays verbatim, as it was."""
        if not build or build.get("reason") != tables.BOUNDARY or build["status"] != "ready":
            return False
        opening = next((row.row_id for row in reversed(rows) if history.opens_turn(row, types, self.type_groups)), None)
        return opening is not None and build["through_row"] == opening

    def adopt_build(self, conn, types: TypeIds, rows, build: dict, read: Read) -> Optional[List[int]]:
        """Lay `build` out as sections and store them as made
        items; None (and the build settled `nothing`) if they would not be
        smaller than the history they replace."""
        config, tokenizer, groups, channel_id = self.config, self.tokenizer, self.type_groups, channel_of(read)
        _, turns = history.split(rows, types, groups, tokenizer)
        tables.apply_cleaned_texts(conn, [turn.entries[0] for turn in turns])
        delivered = self.get_delivered(conn, types)
        turns = self.keep_turns(turns, self.app_classes(rows, types, delivered))      # (1.16) an app's, kept "line"
        joining = tables.is_join(build)
        if joining:                                  # its own history, all of it, is the running task
            tasks = [self.get_join_task(turns, channel_id)] if turns else []
        else:
            tasks = history.locate(tables.get_tasks(conn, channel_id), turns)
        if not tasks:
            tables.settle_build(conn, build["build_id"], "nothing", error="no tasks at adoption")
            return None
        foreign, turns_by_channel = self.get_other_sessions_tasks(conn, types, channel_id, read.stopped, messages_only=True)
        if read.stopped():                           # the harness hung up meanwhile (Esc): laid out at the next read
            return None
        turns_by_channel[channel_id] = turns
        earlier_tasks = tasks[:-2]
        earlier = sections.earlier_messages(earlier_tasks, turns, config, tokenizer)
        in_earlier_messages = {id(earlier_tasks[i]) for i in earlier[1]}
        by_key = {(tables.get_channel_key(task.channel_id), task.task_index): task for task in earlier_tasks + foreign}
        ranked = [by_key[tuple(ranking_key)] for ranking_key in build["ranking"] if tuple(ranking_key) in by_key]
        ranked = [task for task in ranked if id(task) not in in_earlier_messages]
        parallel_mark = build["parallel_mark"]
        hidden = self.get_hidden_sessions(conn, types, channel_id)
        # (the oldest first, a page at a time, read only as far as the index's budget takes them -- never the group's
        # whole history of them; read once, gone through again if the sections are laid out again)
        others = history.Lazy(self.other_requests_paged(conn, types, channel_id, hidden, delivered,
                                                        before_row=parallel_mark + 1))
        laid_out = sections.build_sections(turns, tasks, ranked, earlier, others, turns_by_channel, channel_id, config, tokenizer,
                                         conn.path, build["through_row"], parallel_mark, joined=joining)
        verbatim_start = self.get_verbatim_start(rows, types, tasks[-1], laid_out, conn.path, read.fixed_tokens, joining)
        if verbatim_start != laid_out.open_from_row:
            laid_out = sections.build_sections(turns, tasks, ranked, earlier, others, turns_by_channel, channel_id, config, tokenizer,
                                             conn.path, build["through_row"], parallel_mark, cut_row=verbatim_start, joined=joining)
        if not joining and len(tasks) < 2 and laid_out.open_from_row == tasks[-1].first_row:
            tables.settle_build(conn, build["build_id"], "nothing", error="fewer than two tasks, and no cut inside the one")
            return None
        if laid_out.open_from_row != build["open_from_row"]:
            tables.set_cut(conn, build["build_id"], laid_out.open_from_row)
        # compacted: not sent whole again; joined: the sections replace nothing of its own, they add the others' work;
        # regrouped: they replace sections made from another group's work
        if config.require_smaller and build.get("reason") not in (tables.COMPACTION, tables.JOIN, tables.REGROUPED):
            why = self.get_not_smaller_reason(laid_out, rows, turns, types)
            if why:
                tables.settle_build(conn, build["build_id"], "nothing", error=why)
                self.log(f"build {build['build_id']} not adopted: {why}")
                return None
        source = f"build {build['build_id']}"
        section_ids = [conn.make_item(self.format.make_section(text, name), tokenizer, properties=channel_filter(channel_id), name=name,
                               source=source)
                for name, text in laid_out.sections]
        return section_ids

    @staticmethod
    def get_join_task(turns, channel_id) -> history.Task:
        """The one task of a channel that joined: all its turns, running."""
        first, last_turn = turns[0], turns[-1]
        task = history.Task(CURRENT_REQUEST, first.user_text.strip()[:200], first.first_row, last_turn.last_row,
                            first.index, last_turn.index)
        task.channel_id = channel_id
        return task

    def get_not_smaller_reason(self, laid_out, rows, turns, types: TypeIds) -> Optional[str]:
        """Why the sections `laid_out` are not worth adopting -- they are no smaller than the history they replace
        (require_smaller) -- or None."""
        pinned_type_ids = types.of(*self.type_groups.pinned)
        replaced = sum(row.tokens for row in rows
                       if turns[0].first_row <= row.row_id < laid_out.open_from_row and row.type.id not in pinned_type_ids)
        size = sum(self.tokenizer.count(text) for _, text in laid_out.sections)
        if size >= replaced:
            return f"sections ({size} tokens) not smaller than the history they replace ({replaced})"
        return None

    def get_verbatim_start(self, rows, types: TypeIds, running, laid_out, db_path, fixed_tokens: int = 0,
                joining: bool = False) -> int:
        """Where the verbatim part should start: the running task's start -- or, when the sections, the
        pinned rows and the running task from there, with what the model gets besides them (the
        history's preamble, the harness's `fixed_tokens`), would be over max_context_tokens as the provider
        counts them (`get_provider_count`), after the last event: the running task is then all in "This task so
        far", and only what comes after it is verbatim."""
        config, tokenizer = self.config, self.tokenizer
        preamble, body = history.arrange(rows, types, self.type_groups)
        task_rows = [row for row in body if row.row_id >= running.first_row]
        if not task_rows:
            return running.first_row
        overview = tokenizer.count(sections.overview(config, joining))
        held = sum(tokenizer.count(text) for _, text in laid_out.sections) - overview
        pinned_type_ids = types.of(*self.type_groups.pinned)
        pinned = self.get_newest_rows([row for row in body if row.row_id < running.first_row and row.type.id in pinned_type_ids],
                                    config.keep_pinned_tokens)
        whole = held + sum(row.tokens for row in pinned) + sum(row.tokens for row in task_rows) \
            + sum(row.tokens for row in preamble) + overview + tokenizer.count(sections.guide(config, db_path)) + fixed_tokens
        return running.first_row if self.get_provider_count(whole) <= config.max_context_tokens else task_rows[-1].row_id + 1
