"""Over the limit, once a read has built what it could: agent steps of the verbatim part replaced by left-out notes
naming their rows (`stub_old_steps`), so the context fits; and the newest rows that fit a budget (`get_newest_rows`,
the pinned rows')."""

from typing import Dict, List, Optional, Tuple

from lighthouse.agents.context.interface import event_text
from lighthouse.agents.context.interface.policy import Read, TypeIds
from lighthouse.agents.context.policies.toolkit import history
from lighthouse.agents.context.policies.toolkit.properties import channel_of
from ..prompts import LEFT_OUT_CALLS, LEFT_OUT_NOTE
from .messages import LEFT_OUT, make_message

AGENT_STEP = ("agent_message", "tool_call", "agent_reasoning")   # what an agent step may start with


class LeftOut:
    """A part of ProactiveContextManager (policy.py): what a read leaves out when nothing else makes it fit."""

    @staticmethod
    def get_newest_rows(rows: list, budget: int) -> list:
        """The newest of `rows` whose tokens add up to at most `budget`, in order."""
        kept, used = [], 0
        for row in reversed(rows):
            if used + row.tokens > budget:
                break
            kept.append(row)
            used += row.tokens
        return kept[::-1]

    def get_step_starts(self, rows) -> List[int]:
        """The rows an agent step starts at: an agent event right after a tool output (the context
        events between them aside) -- where a cut keeps every tool call with its output and every
        model reply whole."""
        out, previous = [], None
        for row in rows:
            name = row.type.name
            if name == "context":
                continue
            if name in AGENT_STEP and previous == "tool_output":
                out.append(row.row_id)
            previous = name
        return out

    def stub_old_steps(self, conn, verbatim_entries: list, tokens: int, types: TypeIds, read: Read) -> Tuple[list, int]:
        """`verbatim_entries` brought within max_context_tokens, as far as replacing agent steps of the verbatim
        part by notes naming their rows gets there: first each step far larger than its note, largest
        first (a huge tool output); then, if still over, the oldest steps together, by one note,
        until it fits -- the newest step is kept. A step's tool calls go with their outputs, so what
        remains is still a valid conversation; user messages are never replaced."""
        config = self.config
        by_row = {row.row_id: row for row in history.rows(conn, types, self.type_groups, channel_of(read))}
        row_indices = [(i, row_id) for i, (kind, row_id, _, _) in enumerate(verbatim_entries) if kind == "row" and row_id in by_row]
        starts = set(self.get_step_starts([by_row[row_id] for _, row_id in row_indices]))
        steps, current = [], None
        for i, row_id in row_indices:
            if history.opens_turn(by_row[row_id], types, self.type_groups):
                current = None
                continue
            if row_id in starts or current is None:
                current = []
                steps.append(current)
            current.append(i)
        cost = lambda i: verbatim_entries[i][3][1] if verbatim_entries[i][0] == "made" else verbatim_entries[i][3]
        replaced: Dict[int, Optional[tuple]] = {}

        def stub(indices: List[int]) -> int:
            """Replace the entries at `indices` (consecutive steps) by one note; the tokens it saves."""
            first, last_row = verbatim_entries[indices[0]][1], verbatim_entries[indices[-1]][1]
            size = sum(cost(i) for i in indices)
            calls = [str(event_text(by_row[verbatim_entries[i][1]]) or "")[:60] for i in indices
                     if verbatim_entries[i][0] == "row" and by_row[verbatim_entries[i][1]].type.name == "tool_call"]
            listed = "; ".join(calls[:3]) + (" ..." if len(calls) > 3 else "")
            text = LEFT_OUT_NOTE.format(count=len(indices), tokens=size,
                                        calls=LEFT_OUT_CALLS.format(calls=listed) if calls else "",
                                        first=first, last=last_row, db_path=conn.path)
            made_id, item, note = make_message(conn, self.format, self.tokenizer, channel_of(read), text, LEFT_OUT, f"rows {first}-{last_row}")
            replaced[indices[0]] = ("made", first, item, (made_id, note))
            for i in indices[1:]:
                replaced[i] = None
            return size - note

        note_size = 4 * self.tokenizer.count(f"[Agent steps were left out here ... {conn.path} ...]")
        for step in sorted(steps, key=lambda candidate: -sum(cost(i) for i in candidate)):
            if self.get_provider_count(tokens) <= config.max_context_tokens or sum(cost(i) for i in step) < 5 * note_size:
                break                                    # a note per step only for a step far larger than it
            tokens -= stub(step)
        steps_left = [step for step in steps if step[0] not in replaced]
        if self.get_provider_count(tokens) > config.max_context_tokens and len(steps_left) > 1:
            oldest_steps, saved = [], 0
            for step_to_drop in steps_left[:-1]:                 # the oldest first; the newest step stays
                oldest_steps.append(step_to_drop)
                saved = sum(cost(i) for oldest_step in oldest_steps for i in oldest_step) - note_size // 4
                if self.get_provider_count(tokens - saved) <= config.max_context_tokens:
                    break
            oldest_indices = [i for oldest_step in oldest_steps for i in oldest_step]
            if all(next_index == index + 1 or replaced.get(index + 1, 0) is None for index, next_index in zip(oldest_indices, oldest_indices[1:])):
                tokens -= stub(oldest_indices)
        return [replaced.get(i, entry) for i, entry in enumerate(verbatim_entries) if replaced.get(i, entry) is not None], tokens
