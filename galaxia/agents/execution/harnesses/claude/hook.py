"""The context manager as Claude Code's hook. Claude Code has no hook that can replace what it sends
its model; the relay (galaxia/agents/execution/model_calls/relay.py) gives it one, and calls
this on every request Claude Code sends its ANTHROPIC_BASE_URL; its class's launch sets that up (launcher.py), and names this hook (`hook`), which its hook server runs. It is given a request -- anything
with `method`, `path`, `label`, `headers` and `body` -- and returns the request body with the context
manager's context as its `messages`, or None to leave the request as it is.

    python -m galaxia.agents.execution.model_calls.relay --hook galaxia.agents.execution.harnesses.claude.hook:ClaudeHook [--option cwd=DIR ...]

What it decides, Claude Code's own:

    a model call   a POST to .../messages (the Anthropic Messages API) whose `messages` hold a user
                   message and that offers tools -- the agent's own turn. Claude Code's side calls
                   (a title, a summary for its status line) offer none and go through as they are,
                   and so does its WebSearch tool's own call, which offers the web search server tool
                   alone (`Perform a web search for the query: ...`, the search's summary its result);
                   so do a subagent's (its `Agent` tool), which carry `X-Claude-Code-Agent-Id` and
                   the session's id: a conversation of their own, whose result reaches the session
                   as the Agent call's tool_result. Claude Code's other side calls that do offer
                   tools -- `X-Claude-Code-Request-Class` auxiliary or side_reply -- go through as
                   they are too, but for one:
    a suggestion   Claude Code's prompt suggestion: its conversation so far (the session's last
                   call, as it was) with a user message asking what the user might type next
                   (`[SUGGESTION MODE: ...`), and after it any tool call the suggestion's model
                   made with Claude Code's refusal of it. Not a turn: the conversation's events are
                   inserted, the context the next call would get is made read only (the server's
                   `context`: nothing else of the group changes, no read), the suggestion's own
                   messages are put after it, and that is sent -- nothing of it stored, counted or
                   measured
    a recap        Claude Code's "while you were away" recap: its conversation so far with a user
                   message asking for a short summary (`The user stepped away and is coming
                   back.`). Sent as a suggestion is -- the context read only, the recap's message
                   after it, no events of its own -- and its answer, once back, kept as the
                   session's recap (the server's `recap`: `_recaps`, never history)
    a compaction   Claude Code compacting its history (/compact, or its own at its limit): its
                   conversation with, at the end of its last user message, the instruction to
                   summarize it (`CRITICAL: Respond with TEXT ONLY. ...`). The group builds in
                   its place (the server's `compaction`: the conversation's events inserted, a
                   build that closes the running task, waited for and adopted at the next call),
                   and the compaction call gets the context read only, the instruction after it,
                   for the summary Claude Code goes on from -- which ag does not store, holding
                   the history itself (adaptor.py's `to_events`)
    the session    the `X-Claude-Code-Session-Id` header, else the session id in the body's
                   `metadata.user_id` (a JSON object); none: None. `claude --session-id <uuid>`
                   chooses it, and a resumed session keeps it
    group          the request's label (/h/<label>/ in ANTHROPIC_BASE_URL), each session a channel
                   in it; without one, the session id, and the channel the session id too
    cwd            the `Primary working directory:` Claude Code states in its environment notes,
                   else the `cwd` option

The `system` prompt, `tools`, `thinking` and the rest of the request go through as Claude Code sent
them: only `messages` is the context manager's. Options: `adaptor` (module:Class), `cwd`, as the codex hook
takes them; `system_messages`: how the adaptor sends system messages back
(ClaudeAdaptor), "keep" or "user" for every request, or "auto" (the default): "user" for a Gemini
model (whose gateway moves system messages into its system instruction), else "keep"; `count`:
"on" (the default), "check" or "off" -- see Counting; `files`: kept for the hook
servers started before step 20, which pass it: what each call did to files is not this hook's now.

Counting (its Counter, below). ag's own count of a context is not Claude's: Claude's tokenizer makes about
half as many tokens again of the same text, and the thinking Claude Code sends back (encrypted) is
counted by the API but not by ag. With `count` "on", once each call is sent, what it holds that is
not counted yet -- its new steps, its thinking, ag's items, the system prompt and tools -- is
counted by the API's /v1/messages/count_tokens, at the request's own upstream with its own
credentials, in the background, and the counts set in place of ag's (the server's `counted`): the
policy then sizes contexts in Claude's tokens. And before a call is sent ("on" or "check"): once
ag's count of all the call sends reaches COUNT_FROM of the policy's budget, the request is counted
exactly (about 0.1 s); a count over the budget is reported as the read's size (`measured`) and the
context read again, so the policy, seeing it, switches to a build or makes one. Under a build, the
thinking from before the switch is not sent (its Counter says why). Tool search itself, a server
tool, cannot be counted and is left out (the count then differs from the call's by a few dozen
tokens); an upstream that cannot count is not asked again.

What each of the session's tool calls did to files is not this hook's (step 20): the executor records what its own
tools did, and an app may find the rest on disk from the answers and results this hook records.

Its record (galaxia/agents/execution/harnesses/session_files.py). From each call of a session on, Claude Code's
own record of it (<its config folder>/projects/<dir>/<session>.jsonl; the folder as the launcher put it in the URL,
`/c/`) is followed as it is written, and what it says that no call carries -- a message typed while it works, a
question answered or dismissed in its terminal, Esc, a call given up on, a background task's end -- recorded as events
of the session (galaxia.agents.execution.harnesses.claude.facts's Record).

Its hook's reports. A POST to HOOK_PATH (harness_kit's) is not a model call: it is Claude Code's PermissionRequest
hook, which ag's launcher adds for the run, reporting a permission it is about to ask in its terminal. It is recorded
as `asked` and answered {} at once, which decides nothing, so the dialog is drawn as ever. The session's next turn
call, or the asking subagent's next call, settles it (model_calls/hook.py's `reported`, `moved_on`).

Claude's own count of what Claude Code's calls hold, for the context manager to size contexts by: Anthropic's half
of the shared counter (galaxia/agents/execution/model_calls/counting.py, one implementation for every proxied harness).

ag counts every event with its own tokenizer, and Claude's is not it: Claude makes about half as
many tokens again of the same text, an image costs a fraction of its base64, and the thinking
Claude Code sends back is encrypted -- ag sees no text in it, while the API counts it. The API's
/v1/messages/count_tokens counts exactly, at the request's own upstream with its own credentials,
and so does this, after each call is sent (`Counter.start`: in the background, never delaying it):

    a new step        each step of Claude Code's messages not counted yet (an assistant message with
                      the tool results answering it, or a user message), counted standalone -- after a
                      one-word placeholder, the placeholder subtracted -- then split into its blocks by
                      counting it again without each: a text, image or tool notice taken out, a tool
                      result's content cut to one word; a tool call gets what is left. A step the API
                      will not take alone (a notice of a tool since gone) is counted in the history.
    thinking          counted as sent, and without it: the difference is what the call's thinking
                      cost, and its rise since the blocks already counted is the new block's. The API
                      counts thinking only after the history the model wrote it in, so standalone it
                      would count nothing.
    the context       ag's own items (its sections, notices) standalone, once per text.
    manager's items
    the preamble      the system prompt and the tools, once per version: the placeholder with them,
                      with the system prompt alone, and with neither.

The counts go to the server (`counted`), which sets them in place of the tokenizer's.

Thinking under a build (`fresh_thinking`, before a call is sent): the API counts a thinking
block -- and the model reads it -- only after the exact history it was written in. A build replaces
that history with its sections, so the thinking from before the switch is dead weight the model no
longer reads (and, sent, it was seen to keep the model from thinking again). From a switch to a new
basis on, the thinking from before it is left out of every call -- but a tool loop's: when the
switch came at tool results, the thinking of the turn that called them stays (the API wants it
there). Their counts go to 0: they are not sent again.

What is remembered is ag's, not this process's. Where the context switched to its basis is the read
log's: the server marks each stored event of a context that came before the event its first read
made from that basis responded to (`before_basis`), and that event (`opens_basis`). Whether an event
is counted, and what it cost, are the store's: each stored event of a context comes with its size as
stored and whether that is the provider's count, and the answer names the call's events not counted
yet (`uncounted`). So a hook server started again, or a second one, leaves out and counts what the
last one would have. A `Channel` keeps caches only, whose loss costs count_tokens calls, never a
count: what this process counted (a call read before the last one's counts were stored would count
them again), what thinking cost, and the costs of ag's texts and of the preamble versions.
"""

import asyncio
import copy
import re
import sys
import time
from typing import Callable, Dict, List, Optional, Tuple, Union
from .adaptor import blocks_of, piece_key, pieces, without_cache_control
from ..base import CallKind
# Claude Code's rules for its calls, as this module had them
from galaxia.agents.execution.harnesses.claude.transcript import (AGENT_HEADER, COMPACTION, RECAP,  # noqa: F401
                                                        REQUEST_CLASS_HEADER, SESSION_HEADER, SIDE_CLASSES, SUGGESTION,
                                                        WEB_SEARCH, compaction_split, cwd_of, is_model_call,
                                                        is_subagent, is_web_search, recap_at, request_class, session_of,
                                                        suggestion_at)
from galaxia.agents.execution.harnesses import registry
from galaxia.agents.execution.runtime import claims, local_claims
from galaxia.agents.execution.model_calls import counting
from galaxia.agents.execution.model_calls.adaptor import CHANNEL, Adaptor, load_adaptor
from galaxia.agents.execution.model_calls.call import call_ag, preamble_of
from galaxia.agents.execution.model_calls.counting import COUNT_SECONDS, STEPS_PER_CALL  # noqa: F401 - its names
from galaxia.agents.execution.model_calls.hook import ProxyHook
from galaxia.agents.execution.model_calls.reach import Context
from galaxia.agents.execution.model_calls.relay import Answer
from galaxia.agents.execution.model_calls.turn import HUNG_UP, keep_stored, report_withdrawn
from . import adaptor as back

#: Its User-Agent from a run with no terminal (`-p`, as the runtime drives it headless; the Agent SDK's): "claude-cli/<v>
#: (external, sdk-cli)" -- its terminal's says "cli" (2.1.336). Stopped before any of its answer, such a run keeps the
#: user's message in its conversation, marked interrupted, and sends it again with its next call.
HEADLESS_AGENT = re.compile(r"claude-cli/[\d.]+ \([^,)]*,\s*sdk-")


def keeps_on_esc(headers) -> bool:
    """Whether the run that made a call with `headers` keeps the user's message when it hangs up on the call before any
    of its answer (HEADLESS_AGENT) -- its terminal's takes it back into its box instead (the harness's esc_takes_back)."""
    agent = next((str(v) for k, v in (headers or {}).items() if str(k).lower() == "user-agent"), "")
    return bool(HEADLESS_AGENT.search(agent))
from .adaptor import ClaudeAdaptor
from .adaptor import COUNTED, TAIL, Continuity, reminder


#: What count_tokens takes of a request. (Not COUNTED, adaptor.py's: the event types a Continuity's TAIL counts.)
COUNT_FIELDS = ("model", "messages", "system", "tools", "tool_choice", "thinking")
CREDENTIALS = ("authorization", "x-api-key", "anthropic-version", "anthropic-beta")
CANNOT_COUNT = (404, 405, 501)               # the upstream has no count_tokens: not asked again
PLACEHOLDER = [{"role": "user", "content": [{"type": "text", "text": "x"}]}]
THINKING = ("thinking", "redacted_thinking")
TAKEN_OUT = ("text", "image", "document", "tool_addition", "tool_removal")    # counted without them


def countable(body: dict) -> dict:
    """What count_tokens takes of a Messages request: its model, messages, system prompt, thinking,
    and its tools but the server tools it refuses (tool search itself). Deferred tools stay: once tool
    search has loaded one, the history refers to it, and a count without it is refused."""
    out = {k: body[k] for k in COUNT_FIELDS if k in body}
    tools = [t for t in out.get("tools") or () if isinstance(t, dict) and t.get("type") in (None, "custom")]
    if tools:
        out["tools"] = tools
    else:
        out.pop("tools", None)
        out.pop("tool_choice", None)
    return out


def without_markers(value):
    """`value` without cache_control anywhere: Claude Code moves its markers from call to call."""
    if isinstance(value, dict):
        return {k: without_markers(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [without_markers(v) for v in value]
    return value


def as_blocks(messages: list) -> List[dict]:
    """The messages with a string content as its one text block, cache markers taken out."""
    return [dict(m, content=[{"type": "text", "text": m["content"]}]) if isinstance(m.get("content"), str) else m
            for m in without_markers(messages)]


def signature(block: dict) -> Optional[str]:
    """What names a thinking block: its signature (or redacted data)."""
    return block.get("signature") or block.get("data")


def steps_of(messages: list) -> List[tuple]:
    """(start, end) of each step: cut after any message but an assistant one ending in a tool call or
    thinking -- the cuts the API takes."""
    out, start = [], 0
    for i, m in enumerate(messages):
        blocks = blocks_of(m)
        last = blocks[-1].get("type") if blocks else None
        if m.get("role") != "assistant" or last not in ("tool_use",) + THINKING:
            out.append((start, i + 1))
            start = i + 1
    if start < len(messages):
        out.append((start, len(messages)))
    return out


def answers_tools(messages: list) -> bool:
    """Whether the request's last message is tool results: the call goes on a turn's tool loop."""
    return bool(messages) and messages[-1].get("role") == "user" and \
        any(b.get("type") == "tool_result" for b in blocks_of(messages[-1]))


def stored(context: Optional[list]) -> Dict[str, dict]:
    """The stored events of a context the server answered, by id."""
    return {e["id"]: e for e in context or () if isinstance(e, dict) and isinstance(e.get("id"), str)
            and isinstance(e.get("payload"), dict)}


def thinking_of(context: Optional[list]) -> Dict[str, dict]:
    """The thinking blocks of a context the server answered: each signature, its stored event."""
    return {signature(b): e for e in stored(context).values() for b in blocks_of(e["payload"])
            if b.get("type") in THINKING and signature(b)}


def opened_at(messages: list, piece: Optional[dict]) -> Optional[int]:
    """The index of the message of `messages` holding the event `piece` (its payload), the latest such;
    None if none does."""
    want = [without_cache_control(b) for b in blocks_of(piece or {})]
    if not want:
        return None
    for i in range(len(messages) - 1, -1, -1):
        if messages[i].get("role") == piece.get("role"):
            have = [without_cache_control(b) for b in blocks_of(messages[i])]
            if all(w in have for w in want):
                return i
    return None


def fresh_thinking(context: Optional[list], messages: list) -> Tuple[list, Dict[str, int]]:
    """(`messages`, made from the server's `context` to be sent, without the thinking from before its
    basis -- see the module's doc --, and what that took out: {its event's id: its size as stored}).
    As they are under the history itself (no event of the context `before_basis`)."""
    before = {s: e for s, e in thinking_of(context).items() if e.get("before_basis")}
    if not before:
        return messages, {}
    opening = next((e["payload"] for e in stored(context).values() if e.get("opens_basis")), None)
    at, keep = opened_at(messages, opening), set()
    if at is not None and answers_tools(messages[:at + 1]):      # the tool loop's own, at the switch
        last = next((m for m in reversed(messages[:at]) if m.get("role") == "assistant"), None)
        keep = {signature(b) for b in blocks_of(last or {}) if b.get("type") in THINKING}
    out, gone = [], {}
    for m in messages:
        if m.get("role") == "assistant" and isinstance(m.get("content"), list):
            kept = []
            for b in m["content"]:
                s = signature(b) if b.get("type") in THINKING else None
                if s in before and s not in keep:
                    gone[before[s]["id"]] = before[s].get("tokens") or 0
                else:
                    kept.append(b)
            if not kept:
                continue
            if len(kept) != len(m["content"]):
                m = dict(m, content=kept)
        out.append(m)
    return out, gone


class Counter(counting.Counter):
    """Claude's own counts of Claude Code's calls (the shared Counter, counting.py, with Anthropic's count_tokens):
    `exact` before a call is sent (the pre-send check), `start` once it is sent. A message's blocks are its pieces, each
    an event (adaptor.py's `pieces`); its thinking is counted by the call counted with it and without (`after_steps`),
    and what the hook left out of a call (`fresh_thinking`) is counted 0 (`found`). The call's own count tells it
    nothing (`BY_OWN_COUNT`): the API counts thinking, and all else, itself."""

    INPUT = "messages"
    PLACEHOLDER = PLACEHOLDER
    PREAMBLE = ("system", "tools")
    CANNOT_COUNT = CANNOT_COUNT
    STATUS_FIRST = True               # (a gateway's refusal may be no JSON)
    BY_OWN_COUNT = False

    def __init__(self, enabled: bool = True, log=lambda group, line: None):
        super().__init__(None, enabled=enabled, log=log)     # (it reads no item through an adaptor)

    # ------------------------------------------------------------------ the provider's half: Anthropic's

    def where(self, request, body: dict) -> Optional[Tuple[str, dict]]:
        """count_tokens at the request's own upstream, with its credentials."""
        upstream = getattr(request, "upstream", None)
        if not upstream:
            return None
        headers = {k: v for k, v in (request.headers or {}).items() if k.lower() in CREDENTIALS}
        return upstream.rstrip("/") + request.path.rstrip("/") + "/count_tokens", headers

    def payload(self, request, body: dict) -> dict:
        return countable(body)

    def tokens_of(self, answer) -> Optional[int]:
        return answer.get("input_tokens") if isinstance(answer, dict) else None

    def base_of(self, body: dict) -> dict:
        return {k: body[k] for k in COUNT_FIELDS if k in body and k != "messages"}

    def bare_of(self, base: dict) -> dict:
        return {"model": base.get("model")}

    # ------------------------------------------------------------------ a message's blocks, each an event

    def pieces_of(self, item) -> list:
        return blocks_of(item)

    def hidden(self, piece) -> bool:
        return piece.get("type") in THINKING          # thinking: its own count's (`after_steps`)

    def kinds_of(self, items: list) -> List[str]:
        return [""] * len(items)                       # (its blocks' types say what each is)

    def steps_of(self, items: list, kinds: List[str]) -> List[tuple]:
        return steps_of(items)

    def role(self, piece, kind: str) -> Optional[str]:
        what = piece.get("type")
        if what in THINKING:
            return None
        if what in TAKEN_OUT:
            return "out"
        return "cut" if what == "tool_result" else "rest"

    def cut_piece(self, item, j: int):
        item["content"][j]["content"] = "x"
        return item

    def without(self, step: list, k: int, j: int) -> list:
        cut = copy.deepcopy(step)
        cut[k]["content"] = [x for n, x in enumerate(cut[k]["content"]) if n != j]
        return [x for x in cut if x["content"]]

    def step_of(self, items: list, start: int, end: int) -> Tuple[List[Tuple[int, List[int]]], list]:
        """Each message with its blocks but thinking, each block keeping its place -- or, where that leaves a message
        with none (the API refuses it), each whole."""
        at = [[j for j, b in enumerate(blocks_of(m)) if b.get("type") not in THINKING] for m in items[start:end]]
        step = [dict(m, content=[blocks_of(m)[j] for j in js]) for m, js in zip(copy.deepcopy(items[start:end]), at)]
        if any(not m["content"] for m in step):
            at = [list(range(len(blocks_of(m)))) for m in items[start:end]]
            step = copy.deepcopy(items[start:end])
        return [(start + k, js) for k, js in enumerate(at)], step

    def event_ids(self, items: list, events: list) -> List[List[Optional[str]]]:
        """For each block of each message, the id of the event it is (None: one stored before this
        call's events start, counted after an earlier call)."""
        queue: Dict[str, List[str]] = {}
        for e in events:
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                queue.setdefault(piece_key(e.get("payload")), []).append(e["id"])
        out = []
        for m in items:
            ids = []
            for piece in pieces([m]):
                taken = queue.get(piece_key(piece))
                ids.append(taken.pop(0) if taken else None)
            out.append(ids)
        return out

    def items_of(self, items: list) -> list:
        return as_blocks(items)

    def made_item(self, text: str) -> Optional[dict]:
        """As the adaptor sends one nearly always: made user text before the user's next words, a system reminder
        (adaptor.py's `placed`); one left a system message where it stands costs a little less."""
        return {"role": "user", "content": [reminder({"type": "text", "text": text})]}

    # ------------------------------------------------------------------ what the hook left out; thinking

    def found(self, ch: counting.Channel, out: dict) -> dict:
        """What the hook left out of the call (`left_out`, `left_out_events`: `fresh_thinking`'s) counted 0 -- not
        sent again -- unless the store has it so already."""
        found = {"counts": {}, "made": {}, "preamble_counts": [], "left_out": {}}
        if out.get("left_out") and isinstance(out.get("read_id"), int):
            found["left_out"][str(out["read_id"])] = out["left_out"]
        known = stored(out.get("context"))
        for event in out.get("left_out_events") or ():
            if not (known.get(event, {}).get("counted") and not known[event].get("tokens")):
                found["counts"][event] = 0
                ch.counting.add(event)
        return found

    async def after_steps(self, session, request, ch: counting.Channel, base: dict, sent: list, out: dict,
                          found: dict) -> None:
        """The sent thinking's cost, by counting the call with and without it: a new block's is the rise
        over the blocks already counted -- by the store (as the context came), or by this process."""
        sent, context, new_events = as_blocks(sent), out.get("context"), out.get("events")
        events = {**thinking_of(new_events), **thinking_of(context)}
        for s, e in events.items():
            if e.get("counted") and s not in ch.reasoning:
                ch.reasoning[s] = e.get("tokens") or 0
        sigs = [signature(b) for m in sent if m.get("role") == "assistant"
                for b in blocks_of(m) if b.get("type") in THINKING and signature(b)]
        new = [s for s in sigs if s not in ch.reasoning]
        if not new:
            return
        full = await self.ask(session, request, dict(base, messages=sent))
        bare = []
        for m in copy.deepcopy(sent):
            if m.get("role") == "assistant":
                m["content"] = [b for b in m["content"] if b.get("type") not in THINKING]
                if not m["content"]:
                    continue
            bare.append(m)
        without = await self.ask(session, request, dict(base, messages=bare))
        if not (isinstance(full, int) and isinstance(without, int)):
            return
        rise = full - without - sum(ch.reasoning[s] for s in sigs if s in ch.reasoning)
        for k, s in enumerate(new):
            ch.reasoning[s] = max(rise // len(new) + (1 if k < rise % len(new) else 0), 0)
            if s in events:
                found["counts"][events[s]["id"]] = ch.reasoning[s]
                ch.counting.add(events[s]["id"])


ANSWERED = "claude_answered"   # the hook's key in the hook server's `request.state`: where a call's answer is kept
RECAPPED = "claude_recap"      # the same, for a recap: (group, session), its answer kept as the session's recap
FILES = "claude_files"         # the same, for what the answer's calls do to files: (group, session, cwd, since)


def is_gemini(model) -> bool:
    """Whether the request's model is a Gemini model (as a gateway names it: gemini-..., or provider/gemini-...)."""
    return isinstance(model, str) and model.lower().rsplit("/", 1)[-1].startswith("gemini")


def _print(group: str, line: str) -> None:
    print(f"[{group}] {line}", flush=True)



def _claimed(group: str, channel: str, process: dict) -> dict:
    """The call's process claims its session (`refused`'s), the change told the home's feed once it is its; refused,
    the holder as the refusal names it (`named`: its command read here, on the claim's thread)."""
    got = claims.claim(channel, process, "call")
    if got.get("claimed"):
        claims.told(group)
    elif isinstance(got.get("holder"), dict):
        got["named"] = claims.named(got["holder"].get("pid"), got["holder"].get("opened_at"))
    return got

class ClaudeHook(ProxyHook):
    """The hook: `await hook(request)` -> Claude Code's body with new `messages`, or None.

    Args:
        cwd: the working directory when a request does not state one.
        context: the context service (model_calls/reach.py's Context, of the home's: one for every group).
        adaptor: the adaptor, or its class as "module:Class"; Claude Code's own by default.
        system_messages: "auto" (by the request's model: Gemini "user", any other "keep"), "keep" or
            "user" -- the adaptor's setting for a request (see ClaudeAdaptor).
        count: "on" (a context near its budget counted before it is sent, and every call's new
            events after it is), "check" (only the first), or "off".
        files: "on" or "off", taken and not used (what each call did to files: not this hook's).
        log: (group, line) -> None, for what each model call came to.
    """
    harness = registry.harness("claude")   # the registry's, one a process (DESIGN.md, "Step 20c")
    ANSWERED, FILES = ANSWERED, FILES

    def __init__(self, cwd: Optional[str] = None, context: Optional[Context] = None,
                 log: Callable[[str, str], None] = _print,
                 adaptor: Union[Adaptor, str, None] = None, system_messages: str = "auto", count: str = "on",
                 files: str = "on"):
        if files not in ("on", "off"):
            raise ValueError(f"files: {files!r}, not on or off")
        super().__init__(context if context is not None else Context(), log)
        self.cwd = cwd
        self.adaptor = load_adaptor(adaptor) if isinstance(adaptor, str) else (adaptor or ClaudeAdaptor())
        if system_messages not in ("auto", "keep", "user"):
            raise ValueError(f"system_messages: {system_messages!r}, not auto, keep or user")
        self.system_messages = system_messages
        if count not in ("on", "check", "off"):
            raise ValueError(f"count: {count!r}, not on, check or off")
        self.counter = Counter(enabled=count != "off", log=log)
        self.count_events = count == "on"
        self.adaptors = {}                                  # one per mode: requests run concurrently
        for mode in ("keep", "user"):
            a = copy.copy(self.adaptor)
            a.system_messages = mode                        # the adaptor's own setting (ClaudeAdaptor)
            self.adaptors[mode] = a

    async def __call__(self, request) -> Optional[dict]:
        body, since = request.body, time.time()
        if self.reporting(request):                       # its own hook's report: a permission it asks (`reported`),
            session = body.get("session_id") if isinstance(body, dict) else None     # answered {} at once: deciding
            if isinstance(session, str) and session:                                  # nothing, its dialog drawn as ever
                self.reported(request, *self.where(request, session))
            return Answer(200, {})
        call = self.harness.call(request.method, request.path, request.headers, body)
        actor, native = getattr(request, "actor", None), getattr(request, "native_session", None)
        if (actor and call is not None and call.kind == CallKind.OTHER
                and call.session and call.session != native):
            # A startup request can have its own ID. It must never set the main session on an older route.
            self.called(request.label or actor, actor, call)
            return None
        if call is not None and call.session and call.kind in (CallKind.TURN, CallKind.SUBAGENT) and self.permissions:
            agent = next((str(v) for k, v in (request.headers or {}).items() if k.lower() == AGENT_HEADER and v), None)
            self.moved_on(*self.where(request, call.session), agent if call.kind == CallKind.SUBAGENT else None)
        if call is not None and call.session:              # its record of the session, followed (session_files.py)
            self.following(request, *self.where(request, call.session), call)
        if call is None or not call.detail.get("model") or call.kind == CallKind.SUBAGENT:
            if call is not None and call.session:         # a call of its own ag takes no part in: recorded, as it is
                self.called(*self.where(request, call.session), call)
            return None
        session = call.session
        if not session:
            print("a model call with no session id; request unchanged", file=sys.stderr, flush=True)
            return None
        group, channel = self.where(request, session)
        client = self.context
        refused = await self.refused(client, group, channel, getattr(request, "process", None))
        if refused is not None:
            return refused
        if call.kind == CallKind.OTHER:
            self.called(group, channel, call)
            return None                                   # a side call of Claude Code's own: as it is
        messages = body["messages"]
        mode = self.system_messages if self.system_messages != "auto" else \
            ("user" if is_gemini(body.get("model")) else "keep")
        adaptor = self.adaptors[mode]
        continuity = None
        if isinstance(adaptor, ClaudeAdaptor):                    # its ids carry on from the channel's stored history
            continuity = await self.continuity(client, group, channel, session if session != channel else "")
            adaptor = adaptor.for_channel(continuity, body.get("tools"))
        if call.kind == CallKind.RECAP and isinstance(getattr(request, "state", None), dict):
            request.state[RECAPPED] = (group, channel)
        if call.kind in (CallKind.RECAP, CallKind.SUGGESTION, CallKind.COMPACTION):
            self.called(group, channel, call)
            op = "compaction" if call.kind == CallKind.COMPACTION else "context"
            return await self.side_call(request, client, group, channel, body, call.history, call.own,
                                        adaptor, mode, op, call.kind)

        cwd = cwd_of(messages) or self.cwd
        handoff = await self.harness_handoff(request, group, channel, adaptor, messages, cwd)
        if handoff is not None:
            return handoff

        def fell_back(out):                                # Claude Code went back: which case ag took it for
            said = continuity.fallback() if continuity is not None else None      # (adaptor.py's `to_events`)
            if said:
                self.log(group, f"[{channel}] {said}")
        new, out = await self.turn(request, call, group, channel, cwd, messages, "messages", body,
                                   preamble_of({"system": body.get("system"), "tools": body.get("tools")}), since,
                                   adaptor=adaptor, first=fell_back)
        if new is None or new == messages:
            return None                                   # nothing to change: Claude Code's own bytes go through
        return dict(body, messages=new)

    def arrived(self, group: str, channel: str, messages: list) -> None:
        # its last answer and what came after -- its calls' results, tasks' notices: what they say of its asks and tasks
        last = next((i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], dict)
                     and messages[i].get("role") == "assistant"), 0)
        self.derive(group, channel, self.harness.read(self.harness.items(messages[last:])), asks=False)

    def kept(self, request, group: str, channel: str, call, out: dict, stored) -> None:
        keep_stored(request, group, {CHANNEL: channel}, stored)   # withdrawn, should Claude Code take it back

    def sending(self, new, out: dict):
        if new is not None and "read_id" in out:          # thinking the model has not had: left out, off the read's count
            new, out["left_out_events"] = fresh_thinking(out.get("context"), new)
            out["left_out"] = sum(out["left_out_events"].values())
        return new

    def counting(self, request, client, group: str, channel: str, body: dict, items: list, sent: list, out: dict,
                 preamble: list) -> None:
        self.counter.start(request, client, group, {CHANNEL: channel}, body, items, sent, out)

    def where(self, request, session: str) -> Tuple[str, str]:
        """The gatherer and stable channel of a native Claude Code session."""
        channel = self.channel_of(request, session)
        return request.label or channel, channel

    async def continuity(self, client, group: str, channel: str, native: str = "") -> Continuity:
        """Where the channel's next request carries on (adaptor.py's `to_events`): its last stored events -- TAIL of them
        counted without Claude Code's own notes (COUNTED), the notes among them too -- read from the
        group on every call -- nothing of it is kept here, so a hook server started again carries on as
        this one would. The group not answering: none, and the ids are chained from the request's start."""
        try:
            answer = await client.latest(group=group, n=TAIL, properties={CHANNEL: channel},
                                         types=list(self.adaptor.outputs),
                                         counted=[t for t in self.adaptor.outputs if t in COUNTED])
        except Exception as exc:  # noqa: BLE001 - never block the model call
            answer = {"error": repr(exc)}
        events = answer.get("events") if isinstance(answer, dict) else None
        if not isinstance(events, list):
            self.log(group, f"[{channel}] the stored history's end not read "
                               f"({answer.get('error') if isinstance(answer, dict) else answer!r}): ids chained from the start")
            return Continuity(seed=native)
        found = [(e["payload"], e["id"]) for e in events if isinstance(e, dict) and isinstance(e.get("id"), str)]
        if native:
            prefix = native + ":"
            found = [(payload, key[len(prefix):]) for payload, key in found if key.startswith(prefix)]
        return Continuity(found, seed=native)

    async def refused(self, client, group: str, channel: str, process: Optional[dict]):
        """None when the call may go on: its process opens the session (execution's claims: runtime/claims.py, in
        agents.db, on a thread of its own -- a database's lock never holds up the relay), or it cannot be told. Else
        the hook server's Answer refusing it: another process that still runs has the session open -- after a /resume
        to it, say -- and two must never write one session. A client's node keeps none (claims.py's `kept`)."""
        if not claims.kept():
            return None
        if not process:                                  # (not told: nothing claimed -- unless this home decides its
            try:                                         #  own claims, which never lets an unknown process write)
                from galaxia.core import home as homes
                decided = local_claims.active(homes.galaxia())
                why = "the process making this call cannot be identified on this machine"
            except local_claims.Unavailable as exc:
                decided, why = True, str(exc)
            if not decided:
                return None
            why = f"ag: session {channel} cannot be used now: {why}"
            self.log(group, f"[{channel}] refused: {why}")
            return Answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": why}})
        begun = time.monotonic()
        try:
            answer = await asyncio.to_thread(_claimed, group, channel, process)
        except local_claims.Unavailable as exc:          # (this machine decides its claims, and cannot decide this one:
            why = f"ag: session {channel} cannot be used now: {exc}"      # two must never write one session -- refused)
            self.log(group, f"[{channel}] refused: {why}")
            return Answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": why}})
        except Exception as exc:  # noqa: BLE001 - a claim that cannot be made never blocks the call
            self.log(group, f"[{channel}] could not claim the session after {time.monotonic() - begun:.1f} s: {exc!r}")
            return None
        if not isinstance(answer, dict) or answer.get("claimed") is not False:
            return None
        held = answer.get("holder") or {}
        named = answer.get("named") or f"{held.get('pid')}, since {held.get('opened_at')}"
        why = (f"ag: session {channel} is already open in another process: {named}. Close it there, or go on in "
               f"that one; here, resume another session")
        self.log(group, f"[{channel}] refused: {why}")
        return Answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": why}})

    async def side_call(self, request, client, group: str, channel: str, body: dict, history: list,
                        prompt: list, adaptor, mode: str, op: str, what: str) -> Optional[dict]:
        """A side call's body (a prompt suggestion, a compaction): the context the session's next call
        would get, read only (`op`: the server's `context`, or `compaction`, which builds first), with
        the call's own message after it; None (Claude Code's own) when there is none."""
        out = {}
        new, note = await call_ag(client, group, {CHANNEL: channel}, cwd_of(history) or self.cwd, history,
                                  adaptor, out=out, limit=getattr(request, "limit", None), op=op,
                                  preamble=preamble_of({"system": body.get("system"), "tools": body.get("tools")}))
        self.log(group, f"[{channel}] {what}: {note}")
        if new is None:
            return None
        new, _ = fresh_thinking(out.get("context"), new)
        joined = new + [dict(m) for m in prompt]
        joined = back.as_user(back.tools_placed(joined)) if mode == "user" else back.placed(back.tools_placed(joined))
        return dict(body, messages=joined)

    def answer_items(self, output_items: list) -> list:
        return [{"role": "assistant", "content": output_items}]

    async def failed(self, request, status: Optional[int], error: str, withdrawn: Optional[bool] = None) -> None:
        """ProxyHook's (`call_failed` recorded), and for a call Claude Code hung up on (HUNG_UP: the user pressed Esc)
        before the answer was through, the events it stored withdrawn too. Before any of the answer, Claude Code puts
        the user's message back in its input box and never sends it again; after, it sends it again with its next call,
        and storing it again keeps it (the server's `withdraw`). Withdrawn first: a reader that finds the hang-up finds
        what it withdrew with it (the platform tells a message taken back from a turn stopped by the two together),
        and the hang-up says it withdrew (`withdrawn`). Not when Claude Code's process has ended (`harness_ended`): its
        terminal closed -- Claude Code drops its calls only once its process is gone -- and its record keeps the
        message, which a resumed session shows and sends with its next call. Nor for a run with no terminal (headless:
        `keeps_on_esc`), which keeps the message, marked interrupted, and sends it again with its next call."""
        if status == HUNG_UP:
            kept = (getattr(request, "state", None) or {}).get(self.ANSWERED)
            if await self.harness_ended(request):
                withdrawn = False
                if kept is not None:
                    self.log(kept[0], f"[{kept[1]}] hung up as its process ended: what the call stored kept")
            elif keeps_on_esc(getattr(request, "headers", None)):
                withdrawn = False
                if kept is not None:
                    self.log(kept[0], f"[{kept[1]}] hung up on, run headless: what the call stored kept, as it keeps it")
            else:
                withdrawn = await report_withdrawn(self.context, request)
        await super().failed(request, status, error, withdrawn)

    async def side_answered(self, request, status: int, answer) -> bool:
        """A recap's answer, kept as its session's recap (`recap`): the text of its answer, if any."""
        recapped = (getattr(request, "state", None) or {}).get(RECAPPED)
        if recapped is None:
            return False
        if status == 200 and isinstance(answer, dict) and not answer.get("error"):
            reply = self.harness.read(self.harness.items(self.answer_items(answer.get("output_items") or [])))
            await self.recapped(*recapped, self.harness.recap(reply))
        return True
