"""One read: the context the agent's next model call gets (`read_context`, Policy.read's), laid out
(`assemble_context`) in this order -- the harness's own set-up, the group guide, the history sections of the build in
use (adoption.py's `choose_build`; a ready one is laid out as sections at its adoption, `adopt_build`) or, with none,
the requests made before the session began, the pinned rows, and the running task word for word, with the group's
messages among it.

The group's messages: what the policy adds to an agent's context besides the conversation's own rows -- the group
guide, the history sections, the requests made in parallel, file-change notices, messages from a stream, notes of a
change of groups and left-out notes. Each is a made item, named by its kind (messages.py) and stored so the read log
shows what was sent (messages.py's `make_message`); its words come from prompts.py. A read makes every one again but the
history sections, which are laid out once per build and reused (adoption.py's `REMADE_EVERY_READ`), and places each at
its own row among the conversation's (`interleave_messages`).

All the model gets with a call -- the sections, the pinned rows, the running
task with the group's messages among it, the history's preamble, the sections'
overview, and what the harness sends besides the context (its system prompt
and tools, `Read.fixed_tokens`) -- is kept at or under max_context_tokens,
and is what min_context_tokens is checked against. Above it, on any read
(not only at a user message), a build is started -- or the running one
awaited -- and the read waits for it; adopted, it cuts the running task
after its last event when the context would not otherwise fit (adoption.py's `get_verbatim_start`):
the running task, condensed, is "This task so far", and only what comes
after it is verbatim. The budgets add up under the limit (the config
refuses them otherwise), every section keeps to its own, and the pinned rows
to keep_pinned_tokens, the newest kept. What still does not fit -- a step
larger than the room the build leaves -- is left out with a note naming its
rows (left_out.py's `stub_old_steps`)."""

import json
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from lighthouse.agents.context.interface import Ref, property_column
from lighthouse.agents.context.interface.event_types import CALL_ID, CHANNEL, GROUP, TOOL_CALL, TOOL_OUTPUT
from lighthouse.agents.context.interface.policy import Context, Read, TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.properties import channel_filter, channel_of
from .. import tables
from ..build.builds import Builds
from . import sections
from .adoption import Adoption
from .external_events import ExternalEvents
from .left_out import LeftOut
from .messages import GUIDE


class Draft(NamedTuple):
    """A read's context as laid out from one choice of build (`choose_build`): the build in use and its sections'
    made_ids, and what `assemble_context` made of them -- `total_tokens`, all the model gets; `policy_tokens`, the
    part the policy arranges."""
    build: Optional[dict]
    section_ids: List[int]
    items: list
    refs: list
    total_tokens: int
    policy_tokens: int


class Assembly(Builds, ExternalEvents, Adoption, LeftOut):
    """The read's part, which takes in every other part of the policy."""

    def read_context(self, conn, read: Read) -> Context:
        """The context for the channel's next model call: the sectioned
        context, with the stream messages of the verbatim part shown where
        they arrived, and a notice for every environment update the
        verbatim part refers to. Within the harness's own limit, when the
        call states one (`use_limit`). Policy.read's (policy.py)."""
        with self.use_limit(read.limit):
            config, channel_id = self.config, channel_of(read)
            types = TypeIds.load(conn)
            rows = history.rows(conn, types, self.type_groups, channel_id)
            if not rows:
                return Context()
            is_new_user_message = history.opens_turn(rows[-1], types, self.type_groups)
            latest_build = tables.get_latest_build(conn, channel_id)
            last_read = conn.last_read(channel_filter(channel_id))
            self.drift = self.get_provider_drift(last_read)
            may_switch_build = is_new_user_message or self.is_build_for_this_turn(latest_build, rows, types)
            draft = self.draft_context(conn, types, rows, latest_build, last_read, may_switch_build, read)
            if last_read and self.has_group_changed(conn, types, channel_id, last_read.get("row_id") or 0) \
                    and self.rebuild_for_new_group(conn, types, read, rows, latest_build, draft.build):
                latest_build = tables.get_latest_build(conn, channel_id)
                draft = self.draft_context(conn, types, rows, latest_build, last_read, True, read)
            over_limit = self.is_over_limit(draft.total_tokens, last_read, draft.build, channel_id)
            if over_limit and not is_new_user_message and tables.is_waiting(latest_build, last_read):        # a ready build: taken now, not at the user
                draft = self.draft_context(conn, types, rows, latest_build, last_read, True, read)
                over_limit = self.is_over_limit(draft.total_tokens, last_read, draft.build, channel_id)
            if is_new_user_message or over_limit:
                latest_build = tables.get_latest_build(conn, channel_id)
                started_work = self.start_due_work(conn, types, read, rows, latest_build, draft.build, draft.total_tokens, over_limit)
                if started_work == "join" and not over_limit:
                    # The draft already fits. Start the agent now and take up the ranked history
                    # at a user-message boundary once the worker has finished.
                    ready = tables.is_waiting(tables.get_own_latest_build(conn, channel_id), last_read)
                else:
                    wait_seconds = (config.build_timeout if over_limit and started_work in ("build", "join")
                                    else config.sync_seconds)
                    ready = started_work and wait_seconds > 0 and self.wait_for_build(
                        conn, channel_id, rows[-1].row_id, started_work, wait_seconds, read.stopped)
                if ready:
                    latest_build = tables.get_latest_build(conn, channel_id)
                    draft = self.draft_context(conn, types, rows, latest_build, last_read, True, read)
            if self.get_provider_count(draft.total_tokens) > config.max_context_tokens:   # still over: the steps that do not fit, left out
                draft = Draft(draft.build, draft.section_ids, *self.assemble_context(conn, rows, draft.build, draft.section_ids, types, read, last_read, stub=True))
            if self.get_provider_count(draft.total_tokens) > config.max_context_tokens:
                self.log(f"[{channel_id}] context {draft.total_tokens} tokens ({self.get_provider_count(draft.total_tokens)} as the provider counts), "
                         f"over max_context_tokens={config.max_context_tokens}")
            self.last_tokens = draft.policy_tokens                    # the part of it the policy arranges
            return Context(draft.items, draft.refs, str(draft.build["build_id"]) if draft.build else None, tokens=draft.policy_tokens,
                           budget=config.max_context_tokens)

    def draft_context(self, conn, types: TypeIds, rows, latest_build, last_read, may_switch_build: bool, read: Read) -> Draft:
        """The context laid out from the build `choose_build` picks -- switching to `latest_build`, a newer ready
        one, when `may_switch_build` -- by `assemble_context`."""
        build, section_ids = self.choose_build(conn, types, rows, latest_build, last_read, may_switch_build, read)
        return Draft(build, section_ids, *self.assemble_context(conn, rows, build, section_ids, types, read, last_read))

    def assemble_context(self, conn, rows, build: Optional[dict], section_ids: List[int], types: TypeIds,
                 read: Read, last_read: Optional[dict], stub: bool = False) -> Tuple[list, list, int, int]:
        """(items, refs, tokens, own): the sectioned context -- preamble, the
        group guide (`make_guide_message`), the section items, the pinned rows of the condensed span (the newest that
        fit keep_pinned_tokens), the running task verbatim (or the whole
        history before a build; after a build that cut the running task,
        only what came after it) -- with every stream message of the
        verbatim part shown in that last, verbatim run, at its row's place,
        and a notice at the place of each environment update of the verbatim
        part whose subject the agent's tool calls before it opened (`make_file_change_notices`). Messages and notices
        are made items; the events are never returned. Then the requests made
        to the other channels (`make_parallel_requests`): each where it was first
        shown, a new one before this channel's latest user message -- or,
        mid-turn, at the end (`get_request_positions`).

        `tokens` is all the model gets with the context, what min_ and
        max_context_tokens are checked against: the context, and what the
        harness sends besides it (`read.fixed_tokens`, its system prompt and
        tools). `own` is the part the policy arranges, logged as the read's
        size: all of it but the harness's, the history's preamble, the guide and the
        sections' fixed overview. With `stub`, over the limit, agent steps of
        the verbatim part are replaced by notes naming their rows (`stub_old_steps`):
        the read's last resort, once it has built what it could."""
        config = self.config
        preamble, body = history.arrange(rows, types, self.type_groups)
        if build is None:
            verbatim_start = 0
            pinned, verbatim_rows = [], body
            made_items = {}
        else:
            verbatim_start = build["open_from_row"]
            pinned_type_ids = types.of(*self.type_groups.pinned)
            pinned = self.get_newest_rows([row for row in body if row.row_id < verbatim_start and row.type.id in pinned_type_ids],
                                        config.keep_pinned_tokens)
            verbatim_rows = [row for row in body if row.row_id >= verbatim_start]
            made_items = conn.made_items(section_ids)
        verbatim_rows, kept_messages = self.keep_verbatim(conn, types, rows, verbatim_rows, channel_of(read))   # (1.16)
        guide = self.make_guide_message(conn, channel_of(read), types)
        earlier_block, requests_after_row = self.make_earlier_requests_block(conn, types, rows, channel_of(read), last_read) if build is None else ([], 0)
        items = ([row.payload for row in preamble] + [guide_item[1] for guide_item in guide] + [block_item[1] for block_item in earlier_block]
                 + [made_items[made_id][1] for made_id in section_ids] + [row.payload for row in pinned])
        refs = ([Ref(row_id=row.row_id) for row in preamble] + [Ref(made_id=guide_item[0]) for guide_item in guide]
                + [Ref(made_id=block_item[0]) for block_item in earlier_block]
                + [Ref(made_id=made_id) for made_id in section_ids] + [Ref(row_id=row.row_id) for row in pinned])
        overview_tokens = self.tokenizer.count(sections.overview(config, tables.is_join(build))) if section_ids else 0
        tokens = (sum(row.tokens for row in pinned) + sum(made_items[made_id][2] for made_id in section_ids) - overview_tokens
                  + sum(block_item[2] for block_item in earlier_block))
        group_messages = (self.make_stream_messages(conn, types, channel_of(read), verbatim_start)
                     + self.make_file_change_notices(conn, types, channel_of(read), verbatim_start, preamble + pinned + verbatim_rows, read.properties)
                     + self.make_group_change_notes(conn, types, channel_of(read), verbatim_start)
                     + kept_messages)
        verbatim_entries = list(self.interleave_messages(verbatim_rows, group_messages, types))
        parallel_requests = self.make_parallel_requests(conn, types, channel_of(read), build["parallel_mark"] if build else requests_after_row)
        tokens += sum(cost[1] if kind == "made" else cost for kind, _, _, cost in verbatim_entries) + sum(request_tokens for _, _, request_tokens, _ in parallel_requests)
        outside_tokens = (sum(row.tokens for row in preamble) + sum(guide_item[2] for guide_item in guide) + overview_tokens
                   + read.fixed_tokens)                                          # the model gets these too
        tokens += outside_tokens
        if stub and self.get_provider_count(tokens) > config.max_context_tokens:
            verbatim_entries, tokens = self.stub_old_steps(conn, verbatim_entries, tokens, types, read)
        for kind, row_id, item, cost in verbatim_entries:
            items.append(item)
            refs.append(Ref(row_id=row_id) if kind == "row" else Ref(made_id=cost[0]))
        if parallel_requests:
            places = self.get_request_positions(conn, refs, len(refs) - len(verbatim_entries), rows, types, channel_of(read), parallel_requests, last_read)
            for position, i in sorted(((position, i) for i, position in enumerate(places)), reverse=True):
                made_id, item, _, _ = parallel_requests[i]              # the last first: the earlier places stay put,
                items.insert(position, item)                       # and the oldest at one place comes first
                refs.insert(position, Ref(made_id=made_id))
        return items, refs, tokens, tokens - outside_tokens

    def make_guide_message(self, conn, channel_id, types: Optional[TypeIds] = None) -> List[tuple]:
        """[(made_id, item, tokens)] of the group guide for the channel's reads, or [] with none
        configured. One made item while its text stays the same: the last one made for the channel,
        if it is that text, else a new one. A database whose channels have groups (`group` records:
        the home's one) has its hint say how to keep to the channel's own."""
        if not self.config.gatherer_guide:
            return []
        hidden = (self.get_hidden_sessions(conn, types, channel_id)
                  if self.config.db_hint and conn.path and types is not None and types.of(GROUP) else None)
        text = sections.guide(self.config, conn.path, hidden.own if hidden is not None and hidden.groups else None,
                            sorted(hidden.reads) if hidden is not None else ())
        if not text:
            return []
        item = self.format.make_section(text, GUIDE)
        col = property_column(CHANNEL)
        last_guide = conn.execute(f"SELECT made_id, item_json, tokens FROM _made_items WHERE name = ? AND ifnull({col}, '') = ? "
                             f"ORDER BY made_id DESC LIMIT 1", (GUIDE, tables.get_channel_key(channel_id))).fetchone()
        if last_guide and json.loads(last_guide[1]) == item:
            return [(last_guide[0], item, last_guide[2] or 0)]
        made_id = conn.make_item(item, self.tokenizer, properties=channel_filter(channel_id), name=GUIDE)
        return [(made_id, item, conn.made_items([made_id])[made_id][2])]

    # ---- the group's messages at their rows

    def interleave_messages(self, verbatim_rows, group_messages: List[tuple], types: TypeIds) -> List[tuple]:
        """The tail's rows, as ("row", row_id, payload, tokens), and the
        messages and notices made for outside events, together in row
        order: each where its event was stored, which -- the context sources being
        asked at read time -- is where the model first saw it. But never
        between a tool call and its output (`get_call_output_pairs`): one stored there
        goes right after the output. A call and its output come in with one
        request, so nothing is stored between them -- until the harness hangs
        up on the call that sent the output (the output withdrawn: its newest
        user row) and sends it again changed (Claude Code, resumed, puts a
        note of its own inside it): stored again as a new row, after what came
        in meanwhile. The API refuses a tool call with anything but its
        result right after it."""
        verbatim_entries = [("row", row.row_id, row.payload,
                             row.tokens) for row in verbatim_rows] + list(group_messages)
        spans = self.get_call_output_pairs(verbatim_rows, types)

        def place(entry) -> tuple:
            if entry[0] == "row":
                return (entry[1], 0, entry[1])
            position = entry[1]
            moved = True
            while moved:                                     # past every exchange it falls in, nested or chained
                ends = [end for start, end in spans if start < position < end]
                moved = bool(ends)
                position = max(ends) if ends else position
            return (position, 0 if position == entry[1] else 1, entry[1])        # moved: right after the output, in its own order
        return sorted(verbatim_entries, key=place)

    @staticmethod
    def get_call_output_pairs(verbatim_rows, types: TypeIds) -> List[Tuple[int, int]]:
        """(call row, output row) of each tool call of `verbatim_rows` whose output is in it too, paired by the call id
        the harness's adaptor gives both (CALL_ID); a row without one pairs with nothing."""
        calls_ids, outputs_ids = types.of(TOOL_CALL), types.of(TOOL_OUTPUT)
        calls: Dict[Any, int] = {}
        spans = []
        for row in verbatim_rows:
            call = (row.properties or {}).get(CALL_ID)
            if call is None:
                continue
            if row.type.id in calls_ids:
                calls.setdefault(call, row.row_id)
            elif row.type.id in outputs_ids and call in calls:
                spans.append((calls[call], row.row_id))
        return spans
