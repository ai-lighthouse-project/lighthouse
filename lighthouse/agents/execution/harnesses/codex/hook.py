"""The context manager as codex's hook. Codex has no hook of its own; the hook server
(lighthouse/agents/execution/model_calls/relay.py) gives it one, and calls this on every
request codex sends its model's endpoint; its class's launch sets that up (launcher.py), and names this hook (`hook`), which its hook server runs. It is given a
request -- anything with `method`, `path`, `label`, `headers` and `body` -- and returns
codex's request body with the context manager's context as its `input`, or None to
leave the request as it is.

    python -m lighthouse.agents.execution.model_calls.relay --hook lighthouse.agents.execution.harnesses.codex.hook:CodexHook [--option cwd=DIR ...]

What it decides, codex's own:

    a model call   a POST to .../responses whose `input` list holds a user
                   message (the Responses API codex speaks); anything else: None.
                   Codex says what each call is for in its turn metadata (the
                   `x-codex-turn-metadata` header, else the body's `client_metadata`):
                   `thread_source` user is the thread's own turn; any other is a
                   side call of codex's own, in a thread of its own, and goes through
                   as it is, nothing of it stored, but for two answers --
        thread_title     a title for the thread, after its first message (codex's interactive
                         UI only): its answer, {"title"}, kept as the thread's name (the
                         server's `name`, by "codex": `_names`)
        system           a "catch-up" recap of the thread (/recap), its conversation pasted
                         in: its answer, {"summary", "next_action"}, kept as the thread's
                         recap (the server's `recap`: `_recaps`)
                         -- neither names the thread it is for, so the run tells: the thread
                         whose own turn the same run (`request.run`, the /r/<run>/ codex's
                         launcher puts in its URL) sent last; with no run, or no turn yet,
                         not kept
        subagent         a subagent's thread (`parent_thread_id`): an agent it spawned,
                         /review's reviewer; what it found reaches the thread as a message
        guardian_review  the reviewer that approves an action for --approve-for-me
        memory_consolidation  codex's memories, written in the background
                   A call with no metadata (an older codex) is a turn.
    a compaction   codex compacting its thread's history (/compact, or its own at
                   its limit): `request_kind` compaction, its input ending with a
                   `compaction_trigger` item -- or, compacting on its own side (a
                   provider other than OpenAI's), with its prompt as a user message:
                   the trigger either way. The group builds in its place (the
                   server's `compaction`: the history's events inserted, a build that
                   closes the running task), and the call gets that context read only,
                   the trigger after it, for the summary codex goes on from -- which
                   ag does not store, holding the history itself (adaptor.py's `to_events`)
    the thread     the `thread-id` header (then `session-id`, then the body's
                   `prompt_cache_key`), the same when a thread is resumed; none: None
    group          the request's label (/h/<label>/ in the URL codex was pointed
                   at), each thread a channel in it; without one, the thread id,
                   and the channel the thread id too -- but the run's own thread, in
                   a run started for a channel the starter chose (/a/<channel>/: the
                   platform's id for its actor), that channel (model_calls/hook.py's
                   `channel_of`)
    cwd            the last <environment_context> in the input's: its <cwd>, or (when
                   it has none) its first workspace root

Then one model call through routing (lighthouse/agents/execution/model_calls/call.py) with codex's
adaptor (adaptor/adaptor.py, or the one named by the `adaptor` option), to the home's context
service (model_calls/reach.py: one connection for every group). None when
the context manager could not answer, or its context is codex's input as it
was. Options (given by the hook server's --option): `adaptor`, the adaptor
class as `module:Class`; `cwd`, the working directory when a request states
none; `files`, "on" or "off", taken and not used: what each of the
thread's tool calls did to files is not this hook's. From each of the thread's own turns on,
codex's rollout of it is followed, and what it says recorded as events of the thread (lighthouse.agents.execution.harnesses.codex.facts's Rollout;
session_files.py) -- as the Claude Code hook does its record.

The provider's own count of what codex's calls hold, for the context manager to size contexts by --
as the Claude Code hook's Counter does with Anthropic's count_tokens, here with OpenAI's
/v1/responses/input_tokens: OpenAI's half of the shared counter (lighthouse/agents/execution/model_calls/
counting.py, which does the counting described below for every proxied harness).

ag counts every event with its own tokenizer (o200k_base), and the model's count is not quite it:
codex's tool definitions come out higher by ag's count, the conversation lower (the framing of each
item), and a reasoning item -- encrypted -- is 0 to ag. The count endpoint counts a request as the
call itself is counted, and this asks it, after each call is sent (`Counter.start`: in the
background, never delaying it):

    a new step        each step of codex's items not counted yet (the items up to a cut that leaves
                      no tool call without its output), counted standalone -- after a one-word
                      placeholder, the placeholder subtracted -- then split into its items by
                      counting it again without each: a message (or other context item) taken out,
                      a tool output's content cut to one word; a tool call gets what is left. A step
                      the endpoint will not take alone is counted in the history, shared by size.
    the context       ag's own items (its sections, notices) standalone, once per text, as they are
    manager's items   sent (to_messages.ag_message).
    the preamble      the instructions and the tools, once per version, where the request has them
                      as fields: the placeholder with them, with the instructions alone, and with
                      neither. Codex 0.164 sends neither: its instructions and tool definitions are
                      input items (developer messages, `additional_tools`), events, counted as steps.

Where it asks: at the request's own upstream with its own credentials (an API-key login: the API's
/v1/responses/input_tokens) -- as for Claude Code. Under a ChatGPT login, codex's upstream (the
ChatGPT backend) has no such endpoint; the API's is asked instead, with the key in OPENAI_API_KEY as
the hook server has it (none: not asked). An endpoint that cannot count is not asked again; a model
it does not know, not again for that model.

Reasoning. The endpoint counts codex's encrypted reasoning as nothing -- counted with it or without,
a request comes to the same -- though the call's own count (its reported input tokens, `measured`)
holds it. So, once that count is back (`Counter.reported`): the request as sent, counted by the
endpoint, falls short of it by what the reasoning it sends costs; less the reasoning already
costed, that is what the reasoning new in it costs, shared evenly among those items (as Claude
Code's thinking's rise is). Reasoning stays where it is sent: codex's model reads an earlier turn's
reasoning while it stays beside what it produced, and the policy cuts and stubs whole steps, so it
always does.

Without the endpoint (no key, a model it does not know, an upstream that cannot count), the call's
own counts tell the rest (`Counter.reported`): two calls of a channel in a row, the later's context
the earlier's with items added (the same build, nothing taken out), differ by exactly what those
items cost -- shared among them as ag's own counts would share it (by the length of what ag counts of
each: nothing of a reasoning item, whose cost its neighbours then carry). A channel's first call is
so from nothing. After a build, the first call is not differenced; the ones after it
are again.

Codex's items are read through the adaptor class the hook is given (its `to_events` for an item's
event, its `to_messages` for how the context manager's own items are sent), as the hook reads them.

The counts go to the server (`counted`), which sets them in place of the tokenizer's.

What is known is ag's, not this process's: each stored event of a context comes with its size as
stored and whether that is the provider's count, and the answer names the call's events not counted
yet (`uncounted`). So a hook server started again counts what the last one would have, and costs
reasoning already costed at what it was found to cost (`learn`). A `Channel` keeps caches, and what
a call needs until its own count is back; differencing, which needs the last call's own count,
starts again at the next call after one whose events the store has counted.
"""

import itertools
import os
from typing import Optional, Set, Tuple
from urllib.parse import urlsplit
from lighthouse.agents.execution.model_calls import counting
from lighthouse.agents.execution.model_calls.counting import (  # noqa: F401 - the names this module had
    CANNOT_COUNT, COUNT_SECONDS, KEPT_SENT, REPORT_SECONDS, STEPS_PER_CALL, Channel, Sent, ag_item, event_of, key_of,
    kind_of, weight_of)
import json
import sys
import time
from typing import Callable, Optional, Tuple, Union
# its calls, as this module had them
# codex's rules for its calls, as this module had them
from lighthouse.agents.execution.harnesses.codex.transcript import (METADATA, TRIGGER, TURN, compaction_split, cwd_of,  # noqa: F401
                                                       is_model_call, metadata_of, side_call, texts_of, thread_of)
from lighthouse.agents.execution.harnesses import registry
from lighthouse.agents.execution.model_calls.reach import Context
from lighthouse.agents.execution.model_calls.adaptor import CHANNEL, Adaptor, load_adaptor
from lighthouse.agents.execution.model_calls.call import call_ag, preamble_of
from lighthouse.agents.execution.model_calls.hook import ProxyHook
from .adaptor import CodexAdaptor


COUNTED = ("model", "input", "instructions", "tools", "tool_choice", "parallel_tool_calls", "reasoning", "text",
           "truncation")                     # what the count endpoint takes
CREDENTIALS = ("authorization", "openai-organization", "openai-project")
API = "https://api.openai.com/v1/responses/input_tokens"   # where a ChatGPT login's calls are counted
KEY_ENV = "OPENAI_API_KEY"                   # the key it is asked with
CHATGPT = "/backend-api/"                    # a ChatGPT login's path (codex's chatgpt.com/backend-api/codex)
PLACEHOLDER = [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "x"}]}]
REASONING = "reasoning"


def countable(body: dict) -> dict:
    """What the count endpoint takes of a Responses request: its model, input, instructions, tools and
    the settings that change what the model is given (reasoning, text, tool choice)."""
    return {k: body[k] for k in COUNTED if k in body and body[k] is not None}


def is_reasoning(item) -> bool:
    return isinstance(item, dict) and item.get("type") == REASONING


class Counter(counting.Counter):
    """The provider's counts of codex's calls (the shared Counter, with OpenAI's Responses API)."""

    INPUT = "input"
    PLACEHOLDER = PLACEHOLDER
    PREAMBLE = ("instructions", "tools")
    COSTS_HIDDEN = True               # its encrypted reasoning: nothing to the endpoint, the call is charged for it

    def where(self, request, body: dict) -> Optional[Tuple[str, dict]]:
        """Its upstream's endpoint with its credentials -- or, under a ChatGPT login, the API's with
        OPENAI_API_KEY (none: not counted)."""
        upstream, path = getattr(request, "upstream", None), getattr(request, "path", "") or ""
        if not upstream:
            return None
        if CHATGPT in path or (urlsplit(upstream).hostname or "").endswith("chatgpt.com"):
            key = os.environ.get(KEY_ENV)
            if not key:
                return None
            return API, {"authorization": f"Bearer {key}"}
        url = upstream.rstrip("/") + path.rstrip("/") + "/input_tokens"
        return url, {k: v for k, v in (request.headers or {}).items() if k.lower() in CREDENTIALS}

    def payload(self, request, body: dict) -> dict:
        return countable(body)

    def tokens_of(self, answer) -> Optional[int]:
        return answer.get("input_tokens") if isinstance(answer, dict) else None

    def unknown_model(self, status: int, error, message: str) -> bool:
        return isinstance(error, dict) and (error.get("code") == "model_not_found"
                                            or "model" in message.lower() and "exist" in message)

    def base_of(self, body: dict) -> dict:
        return {k: body[k] for k in COUNTED if k in body and k != "input"}

    def bare_of(self, base: dict) -> dict:
        return {"model": base.get("model")}

    def call_of(self, item) -> Optional[str]:
        return item.get("call_id") if isinstance(item, dict) else None

    def cut_output(self, item) -> dict:
        return dict(item, output="x")

    def ends_step(self, item, kind: str, waiting: Set[str]) -> bool:
        """After any item but a tool call or reasoning, once every tool call since the last cut has its output."""
        return kind not in (self.call_type, self.reasoning_type) and not waiting

    def is_reasoning(self, item) -> bool:
        return is_reasoning(item)

    def made_weight(self, item) -> int:
        content = item.get("content") if isinstance(item.get("content"), list) else []
        return sum(len(c.get("text") or "") for c in content if isinstance(c, dict))


ANSWERED = "codex_answered"   # the hook's key in the hook server's `request.state`: where a call's answer is kept
FILES = "codex_files"         # the same, for what the answer's calls do to files: (group, thread, cwd, since)
SIDE = "codex_side"                   # the same, for a side call whose answer is kept: (kind, group, thread)
CALL_ORDER = "codex_call_order"       # the turn call's order in this relay, independent of the context server
KEPT = ("thread_title", "system")     # the side calls whose answers are kept: a title, a recap
NAME_CHARS = 120                      # the longest name kept (codex asks for 36 characters at most)


def answer_object(answer: dict) -> dict:
    """What a side call's answer says, read as the JSON object codex asked for (its output schema): the
    text of its messages; {} when it is not one."""
    text = "".join(t for item in answer.get("output_items") or [] if isinstance(item, dict)
                   and item.get("type") == "message" for t in texts_of(item))
    try:
        found = json.loads(text)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _print(group: str, line: str) -> None:
    print(f"[{group}] {line}", flush=True)


class CodexHook(ProxyHook):
    """The hook: `await hook(request)` -> codex's body with a new `input`, or None.

    Args:
        cwd: the working directory when a request does not state one.
        context: the context service (model_calls/reach.py's Context, of the home's: one for every group).
            by default).
        adaptor: the adaptor, or its class as "module:Class"; codex's own by default.
        files: "on" (what each tool call did to files, found on disk) or "off".
        log: (group, line) -> None, for what each model call came to.
    """
    harness = registry.harness("codex")   # the registry's, one a process (DESIGN.md, "Step 20c")
    ANSWERED, FILES = ANSWERED, FILES

    def __init__(self, cwd: Optional[str] = None, context: Optional[Context] = None,
                 log: Callable[[str, str], None] = _print,
                 adaptor: Union[Adaptor, str, None] = None, count: str = "on", files: str = "on"):
        if files not in ("on", "off"):
            raise ValueError(f"files: {files!r}, not on or off")
        super().__init__(context if context is not None else Context(), log)
        self.cwd = cwd
        self.adaptor = load_adaptor(adaptor) if isinstance(adaptor, str) else (adaptor or CodexAdaptor())
        if count not in ("on", "check", "off"):
            raise ValueError(f"count: {count!r}, not on, check or off")
        self.counter = Counter(self.adaptor, enabled=count != "off", log=log)
        self.count_events = count == "on"
        self.runs = {}                    # (label, run) -> (group, thread): the thread whose own turn it sent last
        self.call_order = itertools.count(1)
        self.latest = {}                  # (group, channel) -> order of its newest call that read context

    async def recorded(self, group: str, channel: str, events: list) -> Optional[dict]:
        """Keep call and reply records ordered together, beside context requests that may wait for a build."""
        return await self.outbox.record(group, channel, events, beside=True)

    async def __call__(self, request) -> Optional[dict]:
        body, since = request.body, time.time()
        call = self.harness.call(request.method, request.path, request.headers, body)
        if call is None:
            return None
        thread = call.session
        if not thread:
            print("a model call with no thread id; request unchanged", file=sys.stderr, flush=True)
            return None
        group = request.label if request.label else thread
        metadata = call.detail.get("metadata") or {}
        kind, run = call.detail.get("source"), getattr(request, "run", None)
        if kind is not None:                              # in a thread of its own, never the run's own (`channel_of`):
            of = self.runs.get((request.label, run)) if kind in KEPT and run else None   # a title can come before the
            if of is not None and isinstance(getattr(request, "state", None), dict):     # thread's first turn
                request.state[SIDE] = (kind, *of)
                self.log(of[0], f"[{thread}] codex's own {kind} call, for {of[1]}: as it is, its answer kept")
            else:
                self.log(group, f"[{thread}] codex's own {kind} call: as it is, not stored")
            if of is not None:                            # recorded in the thread it is for; one of a thread of its own, not
                self.called(*of, call, source=kind)
            return None
        channel = self.channel_of(request, thread)              # the platform's id for its own thread (/a/)
        if run:
            self.runs[(request.label, run)] = (group, channel)
        self.following(request, group, channel, call)       # its rollout, followed (session_files.py)
        items = body["input"]
        cwd = cwd_of(items) or self.cwd
        compaction = compaction_split(metadata, items)
        if compaction is not None:
            self.called(group, channel, call)
            return await self.compaction(request, group, channel, body, cwd, *compaction)
        handoff = await self.harness_handoff(request, group, channel, self.adaptor, items, cwd)
        if handoff is not None:
            return handoff
        preamble = preamble_of({"instructions": body.get("instructions"), "tools": body.get("tools")})
        learn = lambda out: self.counter.learn(group, channel, out.get("context"))   # noqa: E731 - reasoning as
        if isinstance(getattr(request, "state", None), dict):
            request.state[CALL_ORDER] = next(self.call_order)
        messages, out = await self.turn(request, call, group, channel, cwd, items, "input", body, preamble, since,
                                        run=run, first=learn)                            # costed: for the check
        if messages is None or messages == items:
            return None                                   # nothing to change: codex's own bytes go through
        return dict(body, input=messages)

    def kept(self, request, group: str, channel: str, call, out: dict, stored) -> None:
        order = (getattr(request, "state", None) or {}).get(CALL_ORDER)
        if order is not None and isinstance(out.get("read_id"), int):
            key = group, channel
            self.latest[key] = max(order, self.latest.get(key, 0))

    async def compaction(self, request, group: str, channel: str, body: dict, cwd: Optional[str], history: list,
                         trigger: list) -> Optional[dict]:
        """A compaction call's body: the group built in codex's place (the server's `compaction`), its
        context read only, with codex's trigger after it (codex requires it last); None (codex's own)
        when there is none."""
        new, note = await call_ag(self.context, group, {CHANNEL: channel}, cwd, history,
                                  self.adaptor, limit=getattr(request, "limit", None), op="compaction",
                                  preamble=preamble_of({"instructions": body.get("instructions"), "tools": body.get("tools")}))
        self.log(group, f"[{channel}] compaction: {note}")
        if new is None:
            return None
        return dict(body, input=new + [dict(t) for t in trigger])

    def overtaken(self, request, group: str, channel: str) -> bool:
        """Whether a later call of the thread has been read since this one: codex sends its next call
        once it has the whole answer -- before the end of its stream is written, before the hook server
        is done with it -- and that call carries this answer back, stored. Recorded now, it would show
        twice until the thread's next call."""
        # Context read IDs belong to the server that issued them and can go down when the server moves.
        order = (getattr(request, "state", None) or {}).get(CALL_ORDER)
        return order is not None and order < self.latest.get((group, channel), 0)

    async def side_answered(self, request, status: int, answer) -> bool:
        """A side call's answer, kept for the thread it was for: a title as its name (by "codex"); a recap
        -- its summary, and the next action when it says one -- as its recap. Not kept: a failed answer, or
        one that is not what codex asked for ({"title"}, {"summary", "next_action"})."""
        side = (getattr(request, "state", None) or {}).get(SIDE)
        if side is None:
            return False
        kind, group, thread = side
        ok = status == 200 and isinstance(answer, dict) and not answer.get("error")
        reply = self.harness.read(answer.get("output_items") or []) if ok else []
        if kind == "thread_title":
            text = self.harness.title(reply)
            await self.named(group, thread, text, "codex")
        else:
            text = self.harness.recap(reply)
            await self.recapped(group, thread, text)
        if not text:
            self.log(group, f"[{thread}] codex's {kind}: nothing to keep ({status})")
        return True
