"""The context manager as Antigravity's hook. agy has no hook that can replace what it sends its model; on its Gemini
API route the hook server (lighthouse/agents/execution/model_calls/relay.py) gives it one, and calls this on every
request agy sends; its class's launch sets that up (launcher.py), and names this hook (`hook`), which its hook server runs. It is given a request -- anything with `method`, `path`, `label`,
`headers` and `body` -- and returns agy's request body with the context manager's context as its `contents`, or None
to leave the request as it is.

What it decides, by Antigravity's rules (lighthouse/agents/execution/harnesses/agy/):

    a model call   a POST to .../models/<model>:streamGenerateContent with `contents`; anything else: None
    the session    the conversation its system instruction names (`Conversation ID:`); a call naming none is
                   agy's own side call, and goes through as it is, nothing of it stored, but for one answer --
        title          a title for the conversation, after its first message: its answer kept as the
                       conversation's name (by "antigravity") -- for the conversation whose own turn the same run
                       (`request.run`, the /r/<run>/ the launcher puts in the URL) sent last; with no run, or no
                       turn yet, not kept
    group          the request's label (/h/<label>/ in the URL agy was pointed at), each conversation a channel
                   in it; without one, the conversation id, and the channel the conversation id too
    cwd            its system instruction's `Command Working Directory:`; agy states it only when it has a
                   workspace (none in a folder it does not trust yet), else the directory the run was
                   started in, as its launch kept it (launcher.py's `keep`), else the `cwd` option

Then one model call through routing (lighthouse/agents/execution/model_calls/call.py) with Antigravity's adaptor
(adaptor/adaptor.py, or the one named by the `adaptor` option), to the home's context service (model_calls/reach.py: one
connection for every group). None when the context manager could not answer, or its context is agy's contents as they
were. Options (the hook server's --option): `adaptor`, `cwd`, and `files` ("on" or "off"), as codex's hook takes
them.

Besides its turns:

    a subagent     its calls as they are, recorded on the session it works for (its caller's), the subagent a
                   background task of it (`task_started` by its caller's call's result, `task_ended` once its own
                   answer calls no tool, `task_started` "resumed" when it is called again)
    a compaction   as codex's: the group builds in its place (the server's `compaction`), and the call gets that
                   context read only, agy's request for a summary after it
    what it asks   and its background tasks, from the answers and the calls' new pieces (harness_kit's `derived`)
    its record     followed (session_files.py): a turn given up on an error, its name
    instructions   a run's (launcher.py keeps them, by the URL's /r/<run>/; `Told` reads them), after the system instruction of each of its calls
    its counts     Gemini's own (its Counter, with its countTokens): what each call holds that is not counted yet,
                   after it is sent, in place of ag's tokenizer's; near the budget, the call counted first and, over
                   it, read again -- as codex's hook does. Option `count`: "on" (the default), "check" (the count
                   before sending only) or "off".

The provider's own count of what Antigravity's calls hold, for the context manager to size contexts by: Gemini's
half of the shared counter (lighthouse/agents/execution/model_calls/counting.py, whose doc says what is counted when),
with Gemini's `models/<model>:countTokens`.

Why. ag counts with o200k_base, and Gemini's tokenizer gives ~20% more for the same text, prose and code alike
(measured 2026-11-01 on an actor's calls: 1.13-1.25x), so an Antigravity actor's context stays ~20% bigger than ag
thinks. Counted by the endpoint, a call rebuilt from its read came within 3% of the call's own count.

What Gemini counts. The endpoint takes the request as `generateContentRequest` (its model, contents, system
instruction, tools and tool config) and answers `totalTokens`. Thought text sent back counts as text does, in the
endpoint and the call alike, so reasoning is counted as a message is. A thought signature (`thoughtSignature`, the
base64 agy sends back on a function call, or on the first part of an answer that has none) is the endpoint's blind
spot: it counts as nothing there (a call with a 9,792-character signature counts as one with 408), but the call is
charged for it. Measured 2026-11-01 on 74 calls of an actor (gemini-4-argon): the endpoint's count of each call
rebuilt from its read matched the call's own count to the token when the context held no signature, and fell short by
0.114 tokens a signature character with them (mean error 142 tokens, up to 2.7% of a context). So a signed event
costs the endpoint's count of it and its signature at a rate per character (`COSTS_HIDDEN`): once a call's own count
is back, the rate is the call's count over the endpoint's count of the request as sent, over every signature character
it sent (`hidden_counts`) -- all of them, not only the new, so a hook started again costs none of the old ones to the
new -- and each signed event first counted since is set again at it. Until a channel's first count is back, the rate
is the measured one (SIGNATURE_RATE). The endpoint refuses a function response whose call is not right before it, and a function call without its signature:
a step is cut only once every call has its response -- after the last response, or after a content not the model's
(agy sends a function response in the model's role) -- so a model's thought, words and calls stay together, with
their signatures, and with their responses (`ends_step`).

Where it asks: at the request's own upstream (Gemini's API, where agy's calls go: harness_kit's Antigravity), the
call's path with `:countTokens` for `:streamGenerateContent`, with the call's own key (agy sends `x-goog-api-key`).
A call with no key (agy on a Google login, which does not come through ag's proxy) is not counted: the call's own
counts are differenced instead.

A run's instructions for agy, as agy's hook reads them: kept by its launch (launcher.py, whose `path` this
copies), by the run -- the /r/<run>/ of the URL agy is pointed at -- and added after the system instruction of each of
the run's calls. The run's directory too, kept beside them: the hook's, for a call that names none.
"""

import re
from typing import Optional, Set, Tuple
from lighthouse.agents.execution.model_calls import counting
import os
from typing import Dict, Optional, Tuple
import sys
import time
from typing import Callable, Dict, Optional, Set, Tuple, Union
from ..base import CallKind, Fact, Facts, Kind
from lighthouse.agents.execution.harnesses.agy.transcript import answer_start, with_instructions
from lighthouse.agents.execution.harnesses import registry
from lighthouse.agents.execution.model_calls.adaptor import load_adaptor
from lighthouse.agents.execution.model_calls.reach import Context
from lighthouse.agents.execution.model_calls.adaptor import CHANNEL, Adaptor
from lighthouse.agents.execution.model_calls.call import call_ag, preamble_of
from lighthouse.agents.execution.model_calls.hook import ProxyHook
from lighthouse.agents.execution.harnesses.records import derived
from .adaptor import AntigravityAdaptor


COUNTED = ("systemInstruction", "tools", "toolConfig", "cachedContent")   # what the endpoint takes besides contents
SIGNATURE_RATE = 0.114      # tokens a signature character costs a call, until a channel's own calls say (the doc)
MIN_SIGNED = 2000           # signature characters a call sends at least, to learn the rate from: fewer, too few to tell
CREDENTIALS = ("x-goog-api-key", "authorization", "x-goog-user-project")
GENERATE = re.compile(r"/models/([^/:]+):(?:stream)?[gG]enerateContent$")   # a model call's path
PLACEHOLDER = [{"role": "user", "parts": [{"text": "x"}]}]


def model_of(path: str) -> Optional[str]:
    found = GENERATE.search(path or "")
    return found.group(1) if found else None


def signature_chars(item) -> int:
    """The length of an item's thought signatures: what the endpoint counts as nothing of it."""
    parts = item.get("parts") if isinstance(item, dict) else None
    return sum(len(p.get("thoughtSignature") or "") for p in parts or () if isinstance(p, dict))


class Counter(counting.Counter):
    """The provider's counts of Antigravity's calls (the shared Counter, with Gemini's countTokens)."""

    INPUT = "contents"
    PLACEHOLDER = PLACEHOLDER
    PREAMBLE = ("systemInstruction", "tools")
    COSTS_HIDDEN = True               # thought signatures: nothing to the endpoint, the call is charged for them

    def where(self, request, body: dict) -> Optional[Tuple[str, dict]]:
        upstream, path = getattr(request, "upstream", None), getattr(request, "path", "") or ""
        found = GENERATE.search(path)
        headers = {k: v for k, v in (getattr(request, "headers", None) or {}).items() if k.lower() in CREDENTIALS}
        if not upstream or not found or not headers:
            return None
        return upstream.rstrip("/") + path[:found.start()] + f"/models/{found.group(1)}:countTokens", headers

    def model_of(self, request, body: dict) -> Optional[str]:
        return model_of(getattr(request, "path", "") or "")

    def payload(self, request, body: dict) -> dict:
        inner = {k: body[k] for k in COUNTED if body.get(k) is not None}
        return {"generateContentRequest": {"model": f"models/{self.model_of(request, body)}",
                                           "contents": body.get(self.INPUT) or [], **inner}}

    def tokens_of(self, answer) -> Optional[int]:
        return answer.get("totalTokens") if isinstance(answer, dict) else None

    def unknown_model(self, status: int, error, message: str) -> bool:
        return "model" in message.lower() and "not found" in message.lower()

    def base_of(self, body: dict) -> dict:
        return {k: body[k] for k in COUNTED if body.get(k) is not None}

    def call_of(self, item) -> Optional[str]:
        for part in (item.get("parts") if isinstance(item, dict) else None) or ():
            for key in ("functionCall", "functionResponse"):
                if isinstance(part, dict) and isinstance(part.get(key), dict) and part[key].get("id"):
                    return part[key]["id"]
        return None

    def cut_output(self, item) -> dict:
        parts = []
        for part in item.get("parts") or ():
            if isinstance(part, dict) and isinstance(part.get("functionResponse"), dict):
                part = dict(part, functionResponse=dict(part["functionResponse"], response={"output": "x"}))
            parts.append(part)
        return dict(item, parts=parts)

    def ends_step(self, item, kind: str, waiting: Set[str]) -> bool:
        if waiting:
            return False
        return kind == self.output_type or (item.get("role") if isinstance(item, dict) else None) != "model"

    def made_weight(self, item) -> int:
        return sum(len(p.get("text") or "") for p in item.get("parts") or () if isinstance(p, dict))

    @staticmethod
    def rate(ch: counting.Channel) -> float:
        return ch.rate if ch.rate is not None else SIGNATURE_RATE

    def extra(self, ch: counting.Channel, item) -> int:
        chars = signature_chars(item)
        return round(chars * self.rate(ch)) if chars else 0

    def hidden_estimate(self, ch: counting.Channel, items: list) -> int:
        return round(self.rate(ch) * sum(signature_chars(i) for i in items))

    def hidden_counts(self, ch: counting.Channel, sent: Optional[counting.Sent], tokens: int,
                      exact: Optional[int]) -> dict:
        """The rate a signature character costs, from the call's own count (`tokens`) over the endpoint's count of the
        request as sent (`exact`), over every signature character it sent; then each signed event this process
        counted the step of and has not costed by a call's own count: its endpoint count and its signature at it."""
        if sent is None or not isinstance(exact, int):
            return {}
        signed = [(at, signature_chars(item)) for kind, at, item in sent.parts if kind == "event"]
        chars = sum(c for _, c in signed)
        if chars < MIN_SIGNED or tokens < exact:
            return {}
        ch.rate = (tokens - exact) / chars
        counts = {}
        for at, c in signed:
            if c and at and at in ch.visible and at not in ch.reasoning:
                ch.reasoning[at] = round(c * ch.rate)
                counts[at] = ch.visible[at] + ch.reasoning[at]
        return {"counts": counts}


def path(home: str, run: str, kind: str = "txt") -> str:
    return os.path.join(home, "run", "runs", "antigravity", f"{run}.{kind}")


class Told:
    """The runs' files as the hook reads them: each read again only once it changed."""

    def __init__(self, home: Optional[str]):
        self.home = home
        self.kept: Dict[Tuple[str, str], Tuple[int, Optional[str]]] = {}   # (run, kind) -> (its file's mtime, its text)

    def of(self, run: Optional[str]) -> Optional[str]:
        """The run's instructions, None when it has none."""
        return self._read(run, "txt")

    def cwd(self, run: Optional[str]) -> Optional[str]:
        """The directory the run was started in, None when it is not known (a run of ag from before it was kept)."""
        return self._read(run, "cwd")

    def _read(self, run: Optional[str], kind: str) -> Optional[str]:
        if not self.home or not run:
            return None
        key, p = (str(run), kind), path(self.home, str(run), kind)
        try:
            mtime = os.stat(p).st_mtime_ns
        except OSError:
            self.kept.pop(key, None)
            return None
        got = self.kept.get(key)
        if got is None or got[0] != mtime:
            try:
                with open(p, encoding="utf-8") as fh:
                    got = (mtime, fh.read() or None)
            except OSError:
                return None
            self.kept[key] = got
        return got[1]


ANSWERED = "antigravity_answered"   # the hook's key in the hook server's `request.state`: where a call's answer is kept
FILES = "antigravity_files"         # the same, for what the answer's calls do to files: (group, session, cwd, since)
TITLE = "antigravity_title"         # the same, for a title call: (label, run, the call), its conversation known by its answer
SUBAGENT_OF = "antigravity_subagent"   # the same, for a subagent's call: (group, channel, the subagent)
NAME_CHARS = 120                    # the longest name kept


def _print(group: str, line: str) -> None:
    print(f"[{group}] {line}", flush=True)


class AntigravityHook(ProxyHook):
    """The hook: `await hook(request)` -> agy's body with new `contents`, or None.

    Args:
        cwd: the working directory when a request does not state one.
        context: the context service (model_calls/reach.py's Context, of the home's: one for every group).
        adaptor: the adaptor, or its class as "module:Class"; Antigravity's own by default.
        files: "on" (what each tool call did to files, found on disk) or "off".
        count: "on" (Gemini's counts of what each call holds, its Counter), "check" (only the count before
            sending, near the budget) or "off".
        log: (group, line) -> None, for what each model call came to.
    """
    harness = registry.harness("antigravity")   # the registry's, one a process (DESIGN.md, "Step 20c")
    ANSWERED, FILES = ANSWERED, FILES

    def __init__(self, cwd: Optional[str] = None, context: Optional[Context] = None,
                 log: Callable[[str, str], None] = _print, adaptor: Union[Adaptor, str, None] = None, files: str = "on",
                 home: Optional[str] = None, count: str = "on"):
        if files not in ("on", "off"):
            raise ValueError(f"files: {files!r}, not on or off")
        super().__init__(context if context is not None else Context(), log)
        self.cwd = cwd
        self.adaptor = load_adaptor(adaptor) if isinstance(adaptor, str) else (adaptor or AntigravityAdaptor())
        if count not in ("on", "check", "off"):
            raise ValueError(f"count: {count!r}, not on, check or off")
        self.counter = Counter(self.adaptor, enabled=count != "off", log=log)
        self.count_events = count == "on"
        self.runs = {}                    # (label, run) -> (group, session): the one whose own turn it sent last
        self.told = Told(home or os.environ.get("LIGHTHOUSE_HOME"))     # each run's instructions (launcher.py's `keep`)
        self.callers: Dict[str, str] = {}                       # a subagent's conversation -> its caller's
        self.ended: Set[Tuple[str, str]] = set()                # (channel, subagent) whose turn ended: idle

    async def __call__(self, request) -> Optional[dict]:
        body, since = request.body, time.time()
        call = self.harness.call(request.method, request.path, request.headers, body)
        if call is None:
            return None
        run = getattr(request, "run", None)
        if call.kind == CallKind.SUBAGENT:
            return self.subagent(request, call)
        if call.kind not in (CallKind.TURN, CallKind.COMPACTION):
            if call.kind == CallKind.TITLE and run and isinstance(getattr(request, "state", None), dict):
                request.state[TITLE] = (request.label, run, call)       # its conversation: known by its answer
            else:
                print(f"agy's own {call.kind} call, for no conversation known: as it is", file=sys.stderr, flush=True)
            return None
        session = call.session
        channel = self.channel_of(request, session)            # the platform's id for its own conversation (/a/)
        group = request.label if request.label else session
        if run:
            self.runs[(request.label, run)] = (group, channel)
        told = self.told.of(run)
        if told:
            body = with_instructions(body, told)
        cwd = call.cwd or self.told.cwd(run) or self.cwd      # agy, given no workspace, names none (launcher.py's `keep`)
        if call.kind == CallKind.COMPACTION:
            self.following(request, group, channel, call)
            self.called(group, channel, call)
            return await self.compaction(request, group, channel, body, cwd, call.history, call.own, told)
        items = self.harness.items(body["contents"])
        preamble = preamble_of({"systemInstruction": body.get("systemInstruction"), "tools": body.get("tools")})
        messages, out = await self.turn(request, call, group, channel, cwd, items, "contents", body, preamble, since,
                                        run=run)
        if messages is None or messages == items:
            return body if told else None                 # nothing to change: agy's own bytes go through
        return dict(body, contents=messages)

    def arrived(self, group: str, channel: str, items: list) -> None:
        # its last answer and what came after -- its calls' results, tasks' notices: what they say of its asks and tasks
        self.derive(group, channel, self.harness.read(items[answer_start(items):]), items, asks=False)

    def kept(self, request, group: str, channel: str, call, out: dict, stored) -> None:
        # its record followed (session_files.py) once the call is stored: agy makes it before its first call, so it is
        # found at once -- and a new group's database is made by that first call's insert, which another would race
        self.following(request, group, channel, call)

    def subagent(self, request, call) -> None:
        """A subagent's call: as it is -- ag takes no part in its conversation, as in a Claude Code subagent's -- recorded
        on the session it works for (its caller's; a subagent's subagent, the first caller's), and the subagent a
        background task of it: going on again (`task_started`, "resumed") when it had ended its turn, its end known by
        its answer (`side_answered`)."""
        agent = call.detail.get("agent")
        if agent and call.session:
            self.callers[agent] = call.session
        root, seen = call.session, set()
        while root in self.callers and root not in seen:
            seen.add(root)
            root = self.callers[root]
        group, channel = (request.label if request.label else root), self.channel_of(request, root)
        self.called(group, channel, call)
        if agent and (channel, agent) in self.ended:
            self.ended.discard((channel, agent))
            self.facts(group, channel, [Fact(Facts.TASK_STARTED, f"{agent}.{time.time():.3f}", time.time(),
                                                {"task": agent, "kind": "agent", "how": "resumed", "label": None,
                                                 "output": None})])
        if agent and isinstance(getattr(request, "state", None), dict):
            request.state[SUBAGENT_OF] = (group, channel, agent)
        return None

    async def compaction(self, request, group: str, channel: str, body: dict, cwd: Optional[str], history: list,
                         own: list, told: Optional[str]) -> Optional[dict]:
        """A compaction call's body, as codex's: the group built in agy's place (the server's `compaction`), its
        context read only, agy's request for a summary after it -- the summary agy goes on from, which ag does not
        store, holding the history itself (adaptor.py's `to_events`); agy's own call where there is none."""
        new, note = await call_ag(self.context, group, {CHANNEL: channel}, cwd,
                                  self.harness.items(history), self.adaptor, limit=getattr(request, "limit", None),
                                  op="compaction", process=getattr(request, "process", None),
                                  run=getattr(request, "run", None),
                                  preamble=preamble_of({"systemInstruction": body.get("systemInstruction"),
                                                        "tools": body.get("tools")}))
        self.log(group, f"[{channel}] compaction: {note}")
        if new is None:
            return body if told else None
        return dict(body, contents=new + [dict(o) for o in own])

    def facts(self, group: str, channel: str, facts: list) -> None:
        """Facts the hook knows itself, recorded in the background, beside the session's reads."""
        self.keep(self.outbox.record(group, channel, [derived(f) for f in facts], beside=True))

    async def side_answered(self, request, status: int, answer) -> bool:
        """A subagent's answer (`subagent`): one that calls no tool ends its turn -- its task ended until it is called
        again. Then a title call's answer (`titled`)."""
        state = getattr(request, "state", None) or {}
        sub = state.get(SUBAGENT_OF)
        if sub is not None:
            group, channel, agent = sub
            ok = status == 200 and isinstance(answer, dict) and not answer.get("error")
            reply = self.harness.read(self.harness.items(answer.get("output_items") or [])) if ok else []
            if ok and not any(p.kind == Kind.TOOL_CALL for p in reply):
                self.ended.add((channel, agent))
                self.facts(group, channel, [Fact(Facts.TASK_ENDED, f"{agent}.{answer.get('response_id')}",
                                                    time.time(), {"task": agent, "kind": "agent", "status": "completed"})])
            return True
        return await self.titled(request, status, answer)

    async def titled(self, request, status: int, answer) -> bool:
        """A title call's answer, kept as the name (by "antigravity") of the conversation whose own turn its run sent
        last: its words, on one line. agy asks for the title as the conversation's first turn starts, so which one it is
        for is known by its answer, not its call; with no turn of the run by then, it is not kept."""
        kept = (getattr(request, "state", None) or {}).get(TITLE)
        if kept is None:
            return False
        label, run, call = kept
        of = self.runs.get((label, run))
        if of is None:
            print(f"agy's title, for no conversation known (run {run}): not kept", file=sys.stderr, flush=True)
            return True
        self.called(*of, call)
        ok = status == 200 and isinstance(answer, dict) and not answer.get("error")
        reply = self.harness.read(answer.get("output_items") or []) if ok else []
        text = " ".join((self.harness.title(reply) or "").split())[:NAME_CHARS]
        await self.named(*of, text or None, "antigravity")
        self.log(of[0], f"[{of[1]}] agy's title: {text!r}" if text else f"[{of[1]}] agy's title: nothing to keep ({status})")
        return True
