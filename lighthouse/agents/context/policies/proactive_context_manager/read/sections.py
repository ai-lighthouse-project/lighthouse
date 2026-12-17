"""The proactive context manager's context sections, as text, from data already
loaded. Pure: no model calls, no database. The headings, the overview the
model reads, the database hint and the order of the sections are this
policy's; the rendering of entries and tasks it uses is the toolkit's
(`toolkit/render.py`).

With tasks T1..Tn, the last one, Tn, is still running and stays in the
context verbatim -- unless a build cut it, when its steps before the cut are
"This task so far"; everything before it becomes text at decreasing detail,
each section within its budget:

    # How this history is organised    what the sections are (and where the
    # Every earlier request            full history is), then every earlier
                                       user request, verbatim (all_task_tokens),
                                       and the other channels' requests up to
                                       the build (parallel_index_tokens)
    # Earlier messages                 whole tasks before Tn-1, newest first
                                       while they fit, as messages only
    # Related earlier tasks            whole tasks chosen by ranking, from
                                       this channel and the others, messages only
    # Previous task                    Tn-1 in full, tool activity included
    # This task so far                 Tn before the cut, when there is one"""

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from lighthouse.agents.context.interface import Tokenizer, property_column
from lighthouse.agents.context.interface.event_types import CHANNEL
from lighthouse.agents.context.policies.toolkit.history import Entry, Task, Turn
from lighthouse.agents.context.policies.toolkit.render import fit, fit_task, label, render_messages
from ..config import ProactiveContextManagerConfig
from ..prompts import (BEFORE_HEADER, BEFORE_NOTE, BEFORE_OMITTED, CLIPPED, DB_GROUPS_HINT, DB_GROUP_HINT, DB_HINT,
                      EARLIER_HEADER, FROM_PARALLEL, INDEX_HEADER, INDEX_OMITTED, JOINED_OPENING, OPENING, OVERVIEW,
                      OVERVIEW_HEADER,
                      PREVIOUS_HEADER, RELATED_HEADER, REQUESTS_HEADER, REQUESTS_INTRO, REQUESTS_OMITTED, SO_FAR_HEADER,
                      SO_FAR_NOTE)


@dataclass
class Sections:
    """What `build_sections` produces: the section texts, and where the
    verbatim part starts (the running task's start, or the cut)."""
    sections: List[Tuple[str, str]] = field(default_factory=list)
    open_from_row: int = 0
    through_row: int = 0
    parallel_mark: int = 0


def overview(config: ProactiveContextManagerConfig, joined: bool = False) -> str:
    """The sections' fixed preamble: how they are organised. `joined`: for a session that started
    from the group's other sessions (a `join` build), which has no earlier history of its own."""
    return f"{OVERVIEW_HEADER}\n\n{JOINED_OPENING if joined else OPENING}\n\n{OVERVIEW}"


def guide(config: ProactiveContextManagerConfig, db_path: Optional[str], group: Optional[str] = None,
          reads: Sequence[str] = ()) -> str:
    """The group guide that opens every context (`config.gatherer_guide`), with where the full
    history is when db_hint is set -- and, `group` given (a database every group's sessions share), how
    to keep to the session's own group there, or to the groups it is shown (`reads`: a coordinator agent's
    over several); "" for none."""
    if not config.gatherer_guide:
        return ""
    text = config.gatherer_guide.format(db_path=db_path or "", channel_column=property_column(CHANNEL))
    if config.db_hint and db_path:
        text += DB_HINT.format(db_path=db_path, channel_column=property_column(CHANNEL))
        if group is not None and reads:
            groups_shown = [group, *[other_group for other_group in reads if other_group != group]]
            text += DB_GROUPS_HINT.format(groups=", ".join(f"`{shown_group}`" for shown_group in groups_shown[1:]),
                                          listed=", ".join("'" + shown_group.replace("'", "''") + "'" for shown_group in groups_shown),
                                          channel_column=property_column(CHANNEL))
        elif group is not None:
            text += DB_GROUP_HINT.format(group=group.replace("'", "''"), channel_column=property_column(CHANNEL))
    return text


def every_earlier_request(turns: List[Turn], stop_row: int, other: List[Tuple[Optional[str], Entry]],
                          config: ProactiveContextManagerConfig, tokenizer: Tokenizer) -> str:
    """This channel's user requests before `stop_row`, then the other
    channels' requests -- within parallel_index_tokens, or, with none of this channel's own (a
    session that joined the group), within all_task_tokens as well."""
    lines = [REQUESTS_HEADER, "", REQUESTS_INTRO]
    used = tokenizer.count("\n".join(lines))
    mine = [turn.entries[0] for turn in turns if turn.first_row < stop_row]
    for index, entry in enumerate(mine):
        line = f"{label(entry)} USER: {entry.text}"
        cost = tokenizer.count(line)
        if used + cost > config.all_task_tokens:
            left = mine[index:]
            lines.append(REQUESTS_OMITTED.format(count=len(left), first=left[0].row_id, last=left[-1].row_id))
            break
        lines.append(line)
        used += cost
    budget = config.parallel_index_tokens + (0 if mine else config.all_task_tokens - used)
    block = index_block(other, budget, tokenizer)
    if block:
        lines += ["", block]
    return "\n".join(lines)


def earlier_messages(tasks: List[Task], turns: List[Turn], config: ProactiveContextManagerConfig,
                     tokenizer: Tokenizer) -> Tuple[str, Set[int]]:
    """Whole tasks, newest first, messages only, while they fit; shown in
    session order. Stops at the first that does not fit. Returns the text and
    the positions of the tasks it holds."""
    chosen, used = [], 0
    for i in range(len(tasks) - 1, -1, -1):
        text = render_messages(tasks[i], turns)
        cost = tokenizer.count(text)
        if used + cost > config.keep_temporal_relevant_tokens:
            break
        chosen.append((i, text))
        used += cost
    if not chosen:
        return "", set()
    chosen.reverse()
    return "\n\n".join([EARLIER_HEADER] + [task_text for _, task_text in chosen]), {i for i, _ in chosen}


def related_tasks(ranked: List[Task], turns_by_channel: Dict, own_channel,
                  config: ProactiveContextManagerConfig, tokenizer: Tokenizer) -> str:
    """Whole ranked tasks, messages only, within budget: the first always
    (trimmed if it alone is over), then any that still fit. Shown in session order (by row)."""
    chosen, used = [], 0
    for task in ranked:
        note = "" if task.channel_id == own_channel else FROM_PARALLEL.format(channel=str(task.channel_id)[:8])
        text = render_messages(task, turns_by_channel[task.channel_id], note)
        cost = tokenizer.count(text)
        if used + cost > config.keep_task_relevant_tokens:
            if chosen:
                continue
            # the most relevant task, alone over the budget: trimmed to fit, never shown whole
            text = fit_task(task, turns_by_channel[task.channel_id], config.keep_task_relevant_tokens, tokenizer,
                            full=False, note=note)
            cost = tokenizer.count(text)
            if cost > config.keep_task_relevant_tokens:
                continue
        chosen.append((task.first_row, text))
        used += cost
    if not chosen:
        return ""
    return "\n\n".join([RELATED_HEADER] + [task_text for _, task_text in sorted(chosen)])


def previous_task(task: Task, turns: List[Turn], config: ProactiveContextManagerConfig, tokenizer: Tokenizer) -> str:
    return f"{PREVIOUS_HEADER}\n\n" + fit_task(task, turns, config.keep_previous_task_tokens, tokenizer, full=True)


def so_far(task: Task, cut_row: int, turns: List[Turn], config: ProactiveContextManagerConfig, tokenizer: Tokenizer) -> str:
    """The running task before `cut_row` -- every turn from its start, a turn begun after the build
    included -- in full, fitted to keep_so_far_tokens."""
    entries = [entry for turn in turns if turn.index >= task.start_turn for entry in turn.entries
               if entry.row_id < cut_row and entry.text.strip() and (entry.is_message or entry.is_tool)]
    return fit(f"{SO_FAR_HEADER}\n\n{SO_FAR_NOTE}", entries, config.keep_so_far_tokens, tokenizer)


def clip(text: str, budget: int, tokenizer: Tokenizer) -> str:
    """`text` within `budget` tokens: as it is if it fits, else its start and end with the middle left
    out -- the last word on a section's budget, after the fitting that trims whole items (which keeps
    at least one, however long)."""
    if tokenizer.count(text) <= budget:
        return text
    low, high = 0, len(text)
    while low < high:                                       # the most characters kept that still fit
        middle = (low + high + 1) // 2
        if tokenizer.count(text[:middle // 2] + CLIPPED + text[len(text) - middle // 2:]) <= budget:
            low = middle
        else:
            high = middle - 1
    return text[:low // 2] + CLIPPED + text[len(text) - low // 2:] if low else ""


# ---------------------------------------------------------------- other channels
#
# A channel is one line of work; the session's other channels are parallel work
# by the same agent on the same material. What was established there -- a
# definition, a convention, a correction -- binds here too, so each context
# carries the other channels' requests: in the index, up to the build
# (`index_block`); those that arrived since are shown in place, before the
# channel's latest request, or mid-turn after its latest step (parallel.py's
# `make_parallel_requests`, `get_request_positions`). The requests
# themselves come from `toolkit/history.other_requests`.


def _line(entry: Entry) -> str:
    return f"{label(entry)} USER: {entry.text}"


def index_block(requests: Iterable[Tuple[Optional[str], Entry]], budget: int, tokenizer: Tokenizer) -> str:
    """The other channels' requests for `# Every earlier request`: oldest
    first, until `budget`; the rest named as omitted. `requests` read only as far as the block
    needs -- one past the last that fits -- so the later ones are never read."""
    if budget <= 0:
        return ""
    lines, used, any_ = [INDEX_HEADER, ""], tokenizer.count(INDEX_HEADER), False
    for channel, entry in requests:
        any_ = True
        line = f"{_line(entry)}  (channel {str(channel)[:8]})"
        cost = tokenizer.count(line)
        if used + cost > budget:
            lines.append(INDEX_OMITTED.format(first=entry.row_id))
            break
        lines.append(line)
        used += cost
    return "\n".join(lines) if any_ else ""


def requests_before(newest_first: Iterable[Tuple[Optional[str], Entry]], budget: int, tokenizer: Tokenizer) -> str:
    """The other channels' requests made before a session with no build of its own began, as one
    block within `budget`: the newest that fit, in order, after a line naming the earlier ones
    left out. `newest_first`: those requests, the newest first, read only as far as the block
    needs -- one past the last that fits -- so the group's older ones are never read."""
    head = [BEFORE_HEADER, "", BEFORE_NOTE, ""]
    omitted = BEFORE_OMITTED.format(last=10 ** 12)
    used = tokenizer.count("\n".join(head)) + tokenizer.count(omitted)   # room for the line, whatever row it names
    kept, left_out = [], None
    for channel, entry in newest_first:
        line = f"{_line(entry)}  (channel {str(channel)[:8]})"
        cost = tokenizer.count(line)
        if used + cost > budget:
            left_out = entry.row_id                  # (the newest left out: it and every earlier one)
            break
        kept.append(line)
        used += cost
    kept.reverse()
    if left_out is not None:
        head.append(BEFORE_OMITTED.format(last=left_out))
    return "\n".join(head + kept)


def build_sections(turns: List[Turn], tasks: List[Task], ranked: List[Task],
                   earlier: Tuple[str, Set[int]], other_requests, turns_by_channel: Dict,
                   own_channel, config: ProactiveContextManagerConfig, tokenizer: Tokenizer, db_path: Optional[str],
                   through_row: int, parallel_mark: int, cut_row: Optional[int] = None,
                   joined: bool = False) -> Sections:
    """The sections for a channel with at least one task.

    `ranked` are the related-task candidates, most relevant first (the policy
    has already left out the running, previous and earlier-messages tasks). `earlier` is
    `earlier_messages(tasks[:-2], ...)`. `cut_row`, a row inside the running task, moves the
    verbatim part's start there: the steps before it become "This task so far". Every section
    is within its budget (`clip`); the overview, the agent's view of how the sections work, is
    the sections' fixed preamble and is not counted. `joined`: a session that started from the
    group's other sessions (a `join` build) -- its one task is the running one, and the
    sections are the other channels' requests and tasks.
    """
    running = tasks[-1]
    previous = tasks[-2] if len(tasks) > 1 else None
    verbatim_start = max(cut_row or running.first_row, running.first_row)
    earlier_text, earlier_set = earlier
    reproduced = ([previous.first_row] if previous else [running.first_row]) + \
        [tasks[i].first_row for i in earlier_set]
    out = Sections(open_from_row=verbatim_start, through_row=through_row, parallel_mark=parallel_mark)
    requests = every_earlier_request(turns, min(reproduced), other_requests, config, tokenizer)
    out.sections.append(("requests", overview(config, joined) + "\n\n" +
                         clip(requests, config.all_task_tokens + config.parallel_index_tokens, tokenizer)))
    if earlier_text:
        out.sections.append(("earlier", clip(earlier_text, config.keep_temporal_relevant_tokens, tokenizer)))
    related = related_tasks(ranked, turns_by_channel, own_channel, config, tokenizer)
    if related:
        out.sections.append(("related", clip(related, config.keep_task_relevant_tokens, tokenizer)))
    if previous is not None:
        out.sections.append(("previous", clip(previous_task(previous, turns, config, tokenizer),
                                              config.keep_previous_task_tokens, tokenizer)))
    if verbatim_start > running.first_row:
        out.sections.append(("so_far", clip(so_far(running, verbatim_start, turns, config, tokenizer), config.keep_so_far_tokens, tokenizer)))
    return out
