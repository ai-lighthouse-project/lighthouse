"""Lighthouse's system tier, typed: GENERATED from the interface's definition (its system tier) by
`python -m lighthouse_app.generate` -- not edited by hand (`--check`, and tests/test_lighthouse_definition.py, fail when it is stale).
What only Lighthouse's own apps -- first party: shipped with it, in its repository's apps/ -- may call: versioned with
Lighthouse itself, no promise kept to any other app, free to change in any commit. Any other app is refused each call,
whatever its manifest asks.

    pane = system.at(here)          # here: lighthouse.at(instance); the calls of that instance
    pane.agents.view(channel)       # a call as the public ones are made: its parameters in order, a Stream for a stream
    system.of(lighthouse).agents.now(channel, group=group)     # bound to no instance: the backend's own

A system call named as a public one (agents.send) is the system tier's when such an app makes it: its own parameters,
its reach. `lighthouse.has(name)` says whether this platform serves one to the app."""

from typing import Any, Dict, List, Optional

from lighthouse_interface.protocol import Stream

from . import parts


class SystemAccess(parts.Part):
    _part = "access"

    def usable(self, call: str) -> Dict[str, Any]:
        """(1.14) the app instances the agent of `call` may use now, each with why (its task, its group, it
        coordinates the group) and who else is in that task; the apps every agent of its group may use ->
        {coordinator, group_apps, instances: [{id, app, name, folder, shown, why, others}]} (capability
        `coordinate`)"""
        return self._call("access.usable", {"call": call})


class SystemActors(parts.Part):
    _part = "actors"

    def list_op(self, call: str, op: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """(1.14) one of `lighthouse agents`' list operations for the agent of `call` -- folders, folder, move, save,
        unsave, alone, with its arguments as the command gives them (ref, folder, unfiled, do, name, to, group,
        refs) -- what it may file, reach and name decided as for that agent -> its answer (capability
        `coordinate`)"""
        return self._call("actors.list_op", {"call": call, "op": op, "args": args})

    def call_as(self, call: str, op: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """(1.15) the agent call actors_<op> -- send, new, close, wait, list, show, who, coordinators or apps, no
        other -- made as the agent whose tool call `call` names, while it is answered, with `args` as the tool
        takes them -> its result {content, isError} as the tool answers it; a new subagent not started to stay
        (`new`, subagent, not stay), or a follow-up its starter sends one closed once it answered (`send`), with
        its CLOSE_ANSWERED grant: `grant`, `subagent` (capability `coordinate`)"""
        return self._call("actors.call_as", {"call": call, "op": op, "args": args})

    def shown(self, call: str, refs: List[Any]) -> Dict[str, Any]:
        """(1.15, step 37.3b) each agent of `refs` (their ids) as `lighthouse agents watches` shows it to the agent
        whose tool call `call` names, while it is answered -- {id} alone for one it does not reach -> {shown}
        (capability `coordinate`)"""
        return self._call("actors.shown", {"call": call, "refs": refs})


class SystemAgents(parts.Part):
    _part = "agents"

    @parts.renamed
    def send(
        self,
        agent: str,
        text: str,
        kind: Optional[str] = None,
        fields: Optional[Dict[str, Any]] = None,
        cid: Optional[str] = None,
        said: Optional[Dict[str, Any]] = None,
        note: Optional[bool] = None,
        cols: Optional[int] = None,
        rows: Optional[int] = None,
        fullscreen: Optional[bool] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """the user's own message to any agent of the home, as Chat sends it -> {channel, queued, terminal}: `cid`
        the send's id, which agents.view's turns tell the message it became by; a terminal it opens cols x rows,
        `fullscreen`; `group`, an agent's not started here. Refused while its message box can't take it (busy);
        `said` ({kind, fields, by_user}): the calling app's own message, kept as from it (its sender the app, set
        here), `note`: not typed, never waking it, kept as a note its next model call carries, once per `cid`
        (needs `said`) (capability `chat`)"""
        return self._call("agents.send", {
            "channel": agent,
            "text": text,
            "kind": kind,
            "fields": fields,
            "cid": cid,
            "said": said,
            "note": note,
            "cols": cols,
            "rows": rows,
            "fullscreen": fullscreen,
            "group": group,
        })

    @parts.renamed
    def answer(self, agent: str, call: str, choice: Dict[str, Any]) -> None:
        """what any agent of the home asks answered, as the user (capability `chat`)"""
        return self._call("agents.answer", {"channel": agent, "call": call, "choice": choice})

    @parts.renamed
    def interrupt(self, agent: str) -> None:
        """any agent's turn stopped as Chat's Esc stops it: Esc typed into the terminal the platform runs for it,
        only while it works or asks, or a message opens its turn -- refused while it starts or is idle, where Esc
        would answer its harness's menu, or rewind (capability `chat`)"""
        return self._call("agents.interrupt", {"channel": agent})

    @parts.renamed
    def dismiss_notice(self, agent: str, notice: Dict[str, Any], group: Optional[str] = None) -> None:
        """Dismiss a specific model error or question shown in Chat. (capability `chat`)"""
        return self._call("agents.dismiss_notice", {"channel": agent, "notice": notice, "group": group})

    @parts.renamed
    def state(self, agent: str) -> Dict[str, Any]:
        """{status, turn_over, asking, failing, stopped, name} of any agent of the home (capability `chat`)"""
        return self._call("agents.state", {"channel": agent})

    @parts.renamed
    def transcript(
        self,
        agent: str,
        after: Optional[int] = None,
        before: Optional[int] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """what any agent of the home said and did after a row, or before one: {items: [{row_id, type, parts}]}
        (capability `chat`)"""
        return self._call("agents.transcript", {"channel": agent, "after": after, "before": before, "group": group})

    @parts.renamed
    def view(
        self,
        agent: str,
        group: Optional[str] = None,
        detail: Optional[bool] = None,
        actor: Optional[bool] = None,
    ) -> Stream:
        """the agent as it changes: `detail`, {detail} (agents.detail's) at once and as the agent changes; and,
        `actor`, {agent} -- the agent as the home lists it (its session, its state, what it asks, what Esc took
        back; null: none) -- and {harnesses} ({info, default, terminals}: the harnesses' facts, as the home has
        them, and whether the platform runs agents' terminals) at once and as the home changes -- what Chat shows
        of its conversation is Chat's backend's, of agents.events and agents.now (capability `chat`)"""
        return self._call("agents.view", {"channel": agent, "group": group, "detail": detail, "actor": actor})

    @parts.renamed
    def live_reply(self, agent: str, group: Optional[str] = None) -> Stream:
        """the latest visible text of an agent's streaming reply, at once and as it changes: {live_reply}, null when
        there is none (capability `chat`)"""
        return self._call("agents.live_reply", {"channel": agent, "group": group})

    @parts.renamed
    def detail(self, agent: str, group: Optional[str] = None) -> Dict[str, Any]:
        """what ag recorded of the agent: its calls and reads, what is pending, its tasks and builds (the Details
        view's) (capability `chat`)"""
        return self._call("agents.detail", {"channel": agent, "group": group})

    @parts.renamed
    def upload(
        self,
        data: bytes,
        type: Optional[str] = None,
        name: Optional[str] = None,
        draft: Optional[str] = None,
        agent: Optional[str] = None,
    ) -> Dict[str, Any]:
        """a file pasted into a message (an image), kept in the home for its agent to read -> {path}, which the
        message names ([Image: <path>], as Chat writes it); its media type `type`, else guessed from `name`
        (Launcher uploads are scoped by `draft`; Chat uploads by `channel`) (capability `chat`)"""
        return self._call("agents.upload", {"data": data, "type": type, "name": name, "draft": draft, "channel": agent})

    def stage_images(
        self,
        draft: str,
        text: str,
        group: str,
        machine: str,
        alone: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """store the managed images from this Launcher draft on its selected Lighthouse before starting the agent,
        then return {text} with the destination image references (capability `chat`)"""
        return self._call("agents.stage_images", {
            "draft": draft,
            "text": text,
            "group": group,
            "machine": machine,
            "alone": alone,
        })

    @parts.renamed
    def terminal(
        self,
        agent: str,
        cols: int,
        rows: int,
        open: Optional[bool] = None,
        fullscreen: Optional[bool] = None,
        group: Optional[str] = None,
    ) -> Stream:
        """the agent's terminal, cols x rows -- `open`: opened, started if it has none (`fullscreen`: the screen its
        settings choose); else the one open now, resized (0 x 0: left as it is) -- and what it prints, from all
        that is kept: items {data (bytes), at (where they end), reset (they start over: a full screen drawn
        again)}, then {exit: its code} once its process ends ({exit: null, none: true}: it had none) (capability
        `chat`)"""
        return self._call("agents.terminal", {
            "channel": agent,
            "cols": cols,
            "rows": rows,
            "open": open,
            "fullscreen": fullscreen,
            "group": group,
        })

    @parts.renamed
    def type(self, agent: str, data: bytes) -> None:
        """what was typed in the agent's terminal, as typed (UTF-8) (capability `chat`)"""
        return self._call("agents.type", {"channel": agent, "data": data})

    @parts.renamed
    def resize(self, agent: str, cols: int, rows: int) -> None:
        """the agent's terminal's new size (capability `chat`)"""
        return self._call("agents.resize", {"channel": agent, "cols": cols, "rows": rows})

    @parts.renamed
    def events(
        self,
        agent: str,
        group: Optional[str] = None,
        after: Optional[int] = None,
        before: Optional[int] = None,
        types: Optional[List[Any]] = None,
        skip: Optional[List[Any]] = None,
        limit: Optional[int] = None,
        preview: Optional[int] = None,
        stored: Optional[bool] = None,
        reads_after: Optional[int] = None,
        newest: Optional[Dict[str, Any]] = None,
        spans: Optional[bool] = None,
        uncut: Optional[List[Any]] = None,
        tail: Optional[int] = None,
        openings: Optional[bool] = None,
        digests: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """a page of the agent's events (AgentAPI's events: its EventPage) -- after row `after` (its cursor), before
        row `before`, of `types` alone and none of `skip`, `limit` at most (2000): {events, first, next, more,
        newest, remade, withdrawn, reads, reads_next, reads_more}; each event {row, type, at, agent, text,
        payload, properties, parts, cut}, a conversation's as its harness's rules read it (`parts`, an answer's
        piece as it came too: `reply_part`'s; a call's `label`, a shell command's `writes` (the files it says it
        changes), a result's `spawned`; its text and payload as stored too with `stored`), every body longer than
        `preview` characters (4000; 0: none cut) cut to it -- the user's and the model's words and its thinking
        never -- where, its `cut`; `next` the cursor to read on from; `withdrawn`, the agent's events withdrawn
        now; `reads`, its model calls after read `reads_after` (-1: from the one before the page's first row);
        `newest` ({type: n}): of each type it names, its newest n alone; `spans`: each text sent once, the page's
        `spans` saying where the others were, for its reader to put back (AgentAPI's Span); `uncut`: of these
        types, no body cut; `tail` (n): the latest turn before `before` as Chat draws it -- its start, its n
        newest conversation events and what of the rest it draws, whole, the rest outlined (`outline`: {types,
        names, ids, senders, events}; `tail_from`, `turn_count`); `openings`: each turn's start beside the page
        (`openings`: [{row, at, text, kind, sender}]) -- with `tail`, the user messages before the turn that open
        none too (`others`: [[row, at, kind, words]]); `digests`: of its records, each whose message is stored
        with its words' digest (capability `chat`)"""
        return self._call("agents.events", {
            "channel": agent,
            "group": group,
            "after": after,
            "before": before,
            "types": types,
            "skip": skip,
            "limit": limit,
            "preview": preview,
            "stored": stored,
            "reads_after": reads_after,
            "newest": newest,
            "spans": spans,
            "uncut": uncut,
            "tail": tail,
            "openings": openings,
            "digests": digests,
        })

    @parts.renamed
    def watch_events(
        self,
        agent: str,
        group: Optional[str] = None,
        after: Optional[int] = None,
        types: Optional[List[Any]] = None,
        skip: Optional[List[Any]] = None,
        limit: Optional[int] = None,
        preview: Optional[int] = None,
        stored: Optional[bool] = None,
        reads_after: Optional[int] = None,
        uncut: Optional[List[Any]] = None,
    ) -> Stream:
        """the agent's events as they are stored: items {page} -- agents.events' pages from the cursor `after` to the
        newest, at once (the first even when empty), then a page each time more are stored or its withdrawn events
        change, read on from the page before's `next` (and `reads_next`, its reads asked); after a page `remade`
        (its database made again) read again from the start; `uncut`, as agents.events' (capability `chat`)"""
        return self._call("agents.watch_events", {
            "channel": agent,
            "group": group,
            "after": after,
            "types": types,
            "skip": skip,
            "limit": limit,
            "preview": preview,
            "stored": stored,
            "reads_after": reads_after,
            "uncut": uncut,
        })

    @parts.renamed
    def event_body(self, agent: str, row: int, path: List[Any], group: Optional[str] = None) -> Dict[str, Any]:
        """one body of the agent's event of row `row`, whole -- the value at `path` in it, a cut's (agents.events'):
        {value} (capability `chat`)"""
        return self._call("agents.event_body", {"channel": agent, "row": row, "path": path, "group": group})

    @parts.renamed
    def turn_files(
        self,
        agent: str,
        start: int,
        next: Optional[int] = None,
        floor: Optional[int] = None,
        late: Optional[int] = None,
        cwd: Optional[str] = None,
        left_out: Optional[List[Any]] = None,
        part: Optional[str] = None,
        first: Optional[int] = None,
        last: Optional[int] = None,
        index: Optional[int] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """a turn's files and commands as Chat's files panel shows them, of what ag's hook recorded: every file its
        calls touched, without its lines, and every call -- {files, commands, count}; the turn by its message's
        row `start`, the next turn's `next` (none: the latest), the turn before's `floor`, `late` where its calls'
        late results are looked for up to, `left_out` the rows the context leaves out (events the harness took
        back); paths read from `cwd`. `part` the part of them Chat draws or opens: "head" (the latest 2 commands
        by their lines, each before them by its kind alone), "lines" (commands `first` to `last` by their lines),
        "one" (command `index` whole), "files" (the files alone); none: all (AgentAPI's turn_files) (capability
        `chat`)"""
        return self._call("agents.turn_files", {
            "channel": agent,
            "start": start,
            "next": next,
            "floor": floor,
            "late": late,
            "cwd": cwd,
            "left_out": left_out,
            "part": part,
            "first": first,
            "last": last,
            "index": index,
            "group": group,
        })

    @parts.renamed
    def turn_file(
        self,
        agent: str,
        start: int,
        path: str,
        next: Optional[int] = None,
        floor: Optional[int] = None,
        late: Optional[int] = None,
        cwd: Optional[str] = None,
        left_out: Optional[List[Any]] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """one file of a turn's files (agents.turn_files'), its sources each with its lines: {path, sources} --
        sources null where the turn touched no such file (AgentAPI's turn_file) (capability `chat`)"""
        return self._call("agents.turn_file", {
            "channel": agent,
            "start": start,
            "path": path,
            "next": next,
            "floor": floor,
            "late": late,
            "cwd": cwd,
            "left_out": left_out,
            "group": group,
        })

    @parts.renamed
    def turn_counts(
        self,
        agent: str,
        starts: List[Any],
        end: Optional[int] = None,
        left_out: Optional[List[Any]] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """what each of a run of turns did, for Chat to show of a turn it holds by its message alone: the turns from
        each row of `starts` to the next, the last to `end` (none: the newest) -- {counts: [{row, calls,
        replied}]}, how many commands each one's calls made, and whether the agent said or thought anything in it
        (AgentAPI's turn_counts) (capability `chat`)"""
        return self._call("agents.turn_counts", {
            "channel": agent,
            "starts": starts,
            "end": end,
            "left_out": left_out,
            "group": group,
        })

    @parts.renamed
    def now(self, agent: str, group: Optional[str] = None) -> Stream:
        """what is the agent's now and not an event, as the home lists it -- the record home.watch carries to the
        Sidebar, as AgentAPI's AgentNow: items {now} at once and each time it changes -- {agent, group, status
        (the page's word), code (the state's own), turn_over, running, stopped, cut_off, cut, stop, failing,
        asking, background, taken_back, queued (the runtime's queue for its terminal), sent (the messages sent
        from Chat, as each came), ended, terminal: {open, shown, box, stopped_at, typed}, harness, esc_takes_back,
        queue_ends_with_process} -- null: the home lists no such agent (capability `chat`)"""
        return self._call("agents.now", {"channel": agent, "group": group})

    def image(self, row: int, call: str, group: Optional[str] = None) -> Dict[str, Any]:
        """the image a call's result holds, as stored in event `row`: {type, data (bytes)} (capability `chat`)"""
        return self._call("agents.image", {"row": row, "call": call, "group": group})

    @parts.renamed
    def paths(self, agent: str, paths: List[Any], group: Optional[str] = None) -> Dict[str, Any]:
        """what is at each of `paths` (64 at most) on the agent's machine, as its executor sees it (its own, else its
        task's, else its Local one; none: this machine's), asked for no agent: nothing recorded -> {machine,
        paths: [{path (as there: a relative one from its executor's folder, `~` expanded), type: "file", "folder",
        "other", or null -- nothing there, or not one the executor may reach}]} (capability `chat`)"""
        return self._call("agents.paths", {"channel": agent, "paths": paths, "group": group})

    @parts.renamed
    def image_file(self, agent: str, path: str, group: Optional[str] = None) -> Dict[str, Any]:
        """a picture file on the agent's machine, read as agents.paths looks (its executor's `read`, for no agent;
        none: this machine's) -> {type (its media type, by its name), data (bytes), path (as there, as
        agents.paths says it)}. Refused: not a picture a browser draws (invalid), bigger than 8 MB, not there or
        not reached (not_found) (capability `chat`)"""
        return self._call("agents.image_file", {"channel": agent, "path": path, "group": group})

    @parts.renamed
    def history(
        self,
        agent: str,
        first: int,
        last: Optional[int] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """the agent's own events from row `first` (to `last`), each clipped -- to its newest, what its model
        answered that no call has stored yet (the Messages view's) (capability `chat`)"""
        return self._call("agents.history", {"channel": agent, "first": first, "last": last, "group": group})

    def context(self, read: int, group: Optional[str] = None) -> Dict[str, Any]:
        """the context one model call (`read`) was given: each item, in order (Details) (capability `chat`)"""
        return self._call("agents.context", {"read": read, "group": group})

    @parts.renamed
    def rename(
        self,
        agent: str,
        name: str,
        group: Optional[str] = None,
        harness: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> Dict[str, Any]:
        """the user's name for the agent ("": none), given to its harness too -> {name, store, error, terminal}
        (capability `chat`)"""
        return self._call("agents.rename", {
            "channel": agent,
            "name": name,
            "group": group,
            "harness": harness,
            "cwd": cwd,
        })

    @parts.renamed
    def close(self, agent: str) -> None:
        """the agent closed, as the list's × closes it: its process ended (its turn cut off) (capability `chat`)"""
        return self._call("agents.close", {"channel": agent})

    @parts.renamed
    def reopen(
        self,
        agent: str,
        cols: Optional[int] = None,
        rows: Optional[int] = None,
        fullscreen: Optional[bool] = None,
        group: Optional[str] = None,
    ) -> None:
        """a closed agent started again with no message: its terminal opened, cols x rows (the Terminal view's Open
        again) (capability `chat`)"""
        return self._call("agents.reopen", {
            "channel": agent,
            "cols": cols,
            "rows": rows,
            "fullscreen": fullscreen,
            "group": group,
        })

    @parts.renamed
    def discard(self, agent: str) -> None:
        """an agent that never started -- no process, no conversation -- forgotten (capability `chat`)"""
        return self._call("agents.discard", {"channel": agent})

    @parts.renamed
    def group_events(
        self,
        group: Optional[str] = None,
        agent: Optional[str] = None,
        after: Optional[int] = None,
        limit: Optional[int] = None,
        preview: Optional[int] = None,
    ) -> Dict[str, Any]:
        """the group's events after row `after` (the agent's alone, with `channel`), light, oldest first, `limit` at
        most (5000): {events: [{row_id, channel, type, tokens, at, text}], more} -- each one's `text` the first
        `preview` characters (300) of its words, its spaces made one: a user message's as ag cleaned it, a tool
        call's line; {error}: no database, nothing stored yet (capability `chat`)"""
        return self._call("agents.group_events", {
            "group": group,
            "channel": agent,
            "after": after,
            "limit": limit,
            "preview": preview,
        })

    @parts.renamed
    def tasks(self, group: Optional[str] = None, agent: Optional[str] = None) -> Dict[str, Any]:
        """what ag's context made of the group's history (the agent's alone, with `channel`): {tasks: [{channel,
        index, name, description, first_row, last_row, tokens}], builds: {channel: {since, build_id, status,
        reason, started, finished, error}}} -- each agent's tasks, and its latest build with the user messages it
        has since (capability `chat`)"""
        return self._call("agents.tasks", {"group": group, "channel": agent})

    @parts.renamed
    def find(
        self,
        q: str,
        group: Optional[str] = None,
        agent: Optional[str] = None,
        around: Optional[int] = None,
        limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        """the group's events (the agent's alone, with `channel`) whose words hold `q`, any case, oldest first,
        `limit` at most (2000): {hits: [{row_id, text, before, after}], more} -- `text` the words around the first
        match, `around` characters (90) either side, `before` and `after` whether its words go on past it
        (capability `chat`)"""
        return self._call("agents.find", {"q": q, "group": group, "channel": agent, "around": around, "limit": limit})

    def picked_events(self, rows: List[Any], group: Optional[str] = None) -> Dict[str, Any]:
        """picked events (each a row, or a [first, last] run), whole, oldest first, each in parts: {rows (as runs),
        events: [{row_id, channel, type, tokens, at, parts}], agents: {channel: {cwd, user_messages}}} -- of each
        agent among them its working directory and the rows of all its user messages; refused: none picked, too
        many, none of the group's (capability `chat`)"""
        return self._call("agents.picked_events", {"rows": rows, "group": group})

    def stored_events(self, rows: List[Any], group: Optional[str] = None) -> Dict[str, Any]:
        """picked events (each a row, or a [first, last] run) as stored, oldest first: {events: [{row_id, channel,
        type, at, tokens, text, payload}]}, each payload parsed (capability `chat`)"""
        return self._call("agents.stored_events", {"rows": rows, "group": group})

    def event_parts(self, row: int, group: Optional[str] = None) -> Dict[str, Any]:
        """one event, as the transcript shows it, in parts: {row_id, type, parts} (capability `chat`)"""
        return self._call("agents.event_parts", {"row": row, "group": group})

    def create(
        self,
        group: str,
        cwd: Optional[str] = None,
        harness: Optional[str] = None,
        model: Optional[str] = None,
        permission_mode: Optional[str] = None,
        alone: Optional[bool] = None,
        machine: Optional[str] = None,
        folder: Optional[str] = None,
        commands_on: Optional[str] = None,
        commands_folder: Optional[str] = None,
        initial_folder: Optional[str] = None,
    ) -> Dict[str, Any]:
        """a new agent of `group`, with no message yet -- on `harness` (none: the default), in `cwd`; `alone`: on its
        own from its start, run under `group`; its own executor (where its harness has a machine part) on
        `machine` (none or `local`: the home's own, This Mac; else one machines.list names) at `folder` there (a
        full path, `~/...` from its user's home there; none: `cwd` on This Mac, else `~/<cwd's last part>`),
        placed on that machine first where it is not yet; (32.3d1) `machine` a client of this home (one that
        joined it: machines.list's `client`): its run there too, in that folder (made there where it is not),
        Claude Code and Codex alone; (step 34b) `commands_on`: the instance its own executor opens on when not
        where it runs (`local`: this home's own, at `cwd`; another: at `~/<cwd's last part>` there, placed first)
        -- beside a `machine` that is a full client, or alone with its run here; none: where it runs (a plain
        `machine`: that machine, as before) -> its session ({session_id, gatherer, harness, cwd, status, ...}),
        which agents.send messages. Refused, nothing started there instead: a client that can't take it (another
        harness, no window, another commit, unreachable), in its words. Refused before any start: `commands_on`
        beside a `machine` that is no full client (invalid). (1.28) `commands_folder`: the folder there its
        commands' executor opens at, with `commands_on` (a full path there, `~/...`; none: `~/<cwd's last part>`),
        placed there first. Refused, the new agent forgotten: a machine named for a harness with no machine part,
        or its executor not opened there (the machine unreachable or not listed: gone), a folder that is not a
        full path (invalid) (capability `organize`)"""
        return self._call("agents.create", {
            "group": group,
            "cwd": cwd,
            "harness": harness,
            "model": model,
            "permission_mode": permission_mode,
            "alone": alone,
            "machine": machine,
            "folder": folder,
            "commands_on": commands_on,
            "commands_folder": commands_folder,
            "initial_folder": initial_folder,
        })

    def told(self, call: str) -> Dict[str, Any]:
        """(1.14) for the agent whose tool call `call` names, while it is answered: the apps agents are told of, each
        as listed (/api/apps), and those whose tools it is given by name -> {apps, offered, coordinator}
        (capability `coordinate`)"""
        return self._call("agents.told", {"call": call})

    def coordinator(self, over: str, cwd: Optional[str] = None, harness: Optional[str] = None) -> Dict[str, Any]:
        """the coordinator agent over `over` ("folder:<id>" or "all" for the list root), started if it has none. A
        legacy group name is accepted when it resolves to one folder -> its session (capability `organize`)"""
        return self._call("agents.coordinator", {"over": over, "cwd": cwd, "harness": harness})

    @parts.renamed
    def switch_harness(self, group: str, agent: str, harness: str) -> Dict[str, Any]:
        """Switch an existing agent's harness at its next model-call boundary. (capability `chat`)"""
        return self._call("agents.switch_harness", {"group": group, "channel": agent, "harness": harness})

    @parts.renamed
    def executor(self, group: str, agent: str, machine: str, folder: str) -> Dict[str, Any]:
        """(step 25) agent `channel` of `group` given its own executor on `machine` (`local`: the home's own, This
        Mac; else one machines.list names) at `folder` (a full path there, `~/...` from its user's home there):
        the executor placed on that machine first where it is not yet (as apps.place places it), its window opened
        there for the agent alone, in its task, and the agent's own executor before closed -- the agent goes on,
        its machine tools run there from its next call -> the new executor's instance ({id, app, gatherer, folder,
        machine?, agent}). Refused: the machine unreachable or not listed (gone), a folder that is not a full path
        (invalid), no such agent in `group` (not_found) (capability `chat`)"""
        return self._call("agents.executor", {"group": group, "channel": agent, "machine": machine, "folder": folder})

    @parts.renamed
    def save(self, group: str, agent: str, saved: bool) -> Dict[str, Any]:
        """an agent saved for later, or no longer -> every one saved ({group: {channel: when}}) (capability
        `organize`)"""
        return self._call("agents.save", {"group": group, "channel": agent, "saved": saved})


class SystemApps(parts.Part):
    _part = "apps"

    def list(self, group: Optional[str] = None) -> Dict[str, Any]:
        """the apps found -- each its manifest as listed, its panel's origin, its on_task as the user chose it, where
        a link to something in it opens (`links_open`, step 29.4), and, an app with [[schedules]], its work while
        none of its instances is open (`background`: "off", "running", or "stopped" by the user until it is next
        opened) -- and those whose manifest can't be read (`broken`); `group` named, its open instances, the
        agents attached to each and its tasks, with when they were read (`now`): {apps, broken, instances,
        attached, tasks?, now?} (as /api/apps) (capability `home`)"""
        return self._call("apps.list", {"group": group})

    def open_as(self, call: str, app: str) -> Dict[str, Any]:
        """open an app panel for the agent whose tool call is being answered, in its group and folder under the app's
        instance policy -> {id, app, folder, link} (capability `coordinate`)"""
        return self._call("apps.open_as", {"call": call, "app": app})

    @parts.renamed
    def open(
        self,
        app: str,
        group: str,
        folder: Optional[str] = None,
        args: Optional[Dict[str, Any]] = None,
        agent: Optional[str] = None,
        reuse: Optional[bool] = None,
        machine: Optional[str] = None,
        alone: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """app `app`'s instance in `group` (at `folder`, for an app with one per folder or checkout): the open one,
        or a new one -- `reuse`, of an app with any number, one open at `folder` in no task; `channel`, that agent
        attached to it as they come to be in one task (unless adding the app to an agent doesn't put it in a task)
        -> the instance {id, app, gatherer, folder, title, data, name}; `group` "", the home's own -- no group's,
        kept as a group's are, no agent attached: an app that comes with Lighthouse alone (Settings, a slot's
        app), which a home with no group has too; `machine` (step 23), the machine it runs on -- its backend
        there, the app placed there (apps.place) -- none: the home's; `alone` (step 31, provisional): a new one on
        its own, in a group of one of its own (`self:app:<its id>`), `group` unread (capability `organize`)"""
        return self._call("apps.open", {
            "app": app,
            "group": group,
            "folder": folder,
            "args": args,
            "channel": agent,
            "reuse": reuse,
            "machine": machine,
            "alone": alone,
        })

    def start(
        self,
        app: str,
        group: str,
        cwd: Optional[str] = None,
        harness: Optional[str] = None,
        model: Optional[str] = None,
        machine: Optional[str] = None,
        alone: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """a new instance of an app that opens with an agent of its own ([agent] offered), and a new agent in `cwd`
        attached to it -> {instance, session}; (step 27.3) `machine`: the machine the instance runs on (none: this
        one), as apps.open's -- its agent runs here; `alone` (step 31, provisional): both on their own -- the
        agent on its own run under `group`, the instance in its group of one (capability `organize`)"""
        return self._call("apps.start", {
            "app": app,
            "group": group,
            "cwd": cwd,
            "harness": harness,
            "model": model,
            "machine": machine,
            "alone": alone,
        })

    def close(self, group: str, id: str) -> None:
        """any app's instance closed as the user closes one: its agents detached, its backend told, out of its task
        (`group` "": the home's own) (capability `organize`)"""
        return self._call("apps.close", {"group": group, "id": id})

    def rename(self, group: str, id: str, name: str) -> Dict[str, Any]:
        """the user's name for an instance ("": its own title again) -> the instance (capability `organize`)"""
        return self._call("apps.rename", {"group": group, "id": id, "name": name})

    def background(self, app: str, run: bool) -> Dict[str, Any]:
        """an app the user keeps running in the background (apps.choose's `background`) stopped until it is next
        opened -- every instance of its closed, none of its schedules run, its backend's process ended -- or, with
        `run`, started again -> {background} (capability `organize`)"""
        return self._call("apps.background", {"app": app, "run": run})

    def sleep(self, group: str, id: str) -> None:
        """an instance put to sleep as its task closes: what runs for it let go of, the instance kept open, in its
        task (capability `organize`)"""
        return self._call("apps.sleep", {"group": group, "id": id})

    def watch(self, group: str, id: str) -> Stream:
        """an open instance's word as it changes, what is now first: items {name, attached} -- the user's name for
        it, the agents attached -- and {closed: by} last as it is closed ("user", "app", "group": its group merged
        into another) -- the page's frame host's (capability `layout`)"""
        return self._call("apps.watch", {"group": group, "id": id})

    def handle(
        self,
        group: str,
        id: str,
        panel: str,
        handler: str,
        args: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """a handler of the instance's panel on connection `panel` called -- intent {kind, data}, link {form, values,
        part}, notice_opened {where, id}, drop {item, x, y} -- as the page hands a panel what the user did (the
        page's frame host's) -> {value}: for `drop`, whether the panel took it (waited for), else none (capability
        `layout`)"""
        return self._call("apps.handle", {"group": group, "id": id, "panel": panel, "handler": handler, "args": args})

    def show(self, group: str, id: str, link: Optional[str] = None) -> Dict[str, Any]:
        """a connected app's instance shown (step 28): the app started by its `launch` command if it isn't running
        (its hello's, as it connected before) and waited for, then its `show` handler called -> {shown, started,
        window: its hello's {pid, bundle, url} or null, why?: what kept it from being shown} (capability `layout`)"""
        return self._call("apps.show", {"group": group, "id": id, "link": link})

    def catalog(self) -> Dict[str, Any]:
        """every app installed -- what it gives agents and costs them, what it may do, where it came from, its
        windows open, its data, its settings -- those it can install from Lighthouse's index, the folders that
        couldn't load, and the agents' requests waiting for the user's answer (each `who`: the agent as the home
        names it): {installed, available, found, broken, requests}, the app folders read again first (`found`:
        what changed since); (step 28) the apps that connected listed among `installed`, each its `origin`
        "connected" and whether it is `running` (capability `manage_apps`)"""
        return self._call("apps.catalog", {})

    def updates(self) -> Dict[str, Any]:
        """the apps installed from git that have a newer commit: {name: commit} (asks each source) (capability
        `manage_apps`)"""
        return self._call("apps.updates", {})

    def stage(self, source: str) -> Dict[str, Any]:
        """a folder or git URL copied aside and its app.toml checked -> what it is, its staging `id`, and -- one of
        that name installed -- `installed` and what an update `changes` (capability `manage_apps`)"""
        return self._call("apps.stage", {"source": source})

    def install(self, id: str, update: Optional[bool] = None) -> Dict[str, Any]:
        """the staged app installed -- `update`: in place of the one installed, its data kept -- on in every group at
        once -> {name} (capability `manage_apps`)"""
        return self._call("apps.install", {"id": id, "update": update})

    def retry(self, name: str) -> Dict[str, Any]:
        """an app of Lighthouse's index installed in the background, as a home's first run installs it (its Retry,
        once that failed) -> {name, state} (capability `manage_apps`)"""
        return self._call("apps.retry", {"name": name})

    def discard(self, id: str) -> None:
        """a staged app removed, not installed (capability `manage_apps`)"""
        return self._call("apps.discard", {"id": id})

    def uninstall(self, name: str, data: Optional[bool] = None) -> Dict[str, Any]:
        """the app uninstalled: its windows close, its backend stops, agents lose its tools at their next start; its
        data kept unless `data` -> {name, how}; (step 28) an app that connected (no installed app of its name)
        forgotten -- its windows close, its manifest and its tools go, its log is deleted, its data kept unless
        `data`; refused while it is running, since it would connect again -> {name, how: "connected"} (capability
        `manage_apps`)"""
        return self._call("apps.uninstall", {"name": name, "data": data})

    def place(self, app: str, machine: str) -> Dict[str, Any]:
        """(step 23) app `app` placed on machine `machine` (one machines.list names): its folder copied to <its
        Lighthouse folder there>/apps/<app>, Lighthouse's SDK beside it (.lighthouse/sdk), what was there before
        replaced -- so an instance opened there (apps.open's `machine`) runs its backend there, on that machine's
        Python 3 -> {app, machine, folder} (capability `manage_apps`)"""
        return self._call("apps.place", {"app": app, "machine": machine})

    def choose(
        self,
        app: str,
        agent: Optional[bool] = None,
        on_task: Optional[str] = None,
        settings: Optional[Dict[str, Any]] = None,
        links: Optional[str] = None,
        background: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """the user's choices of an app, each given kept: `agent`, opened with an agent of its own or on its own (an
        app that can have one); `on_task`, what adding it to an agent or a task does ("join", "folder", "no": one
        it can take); `settings`, {name: value} of its [[settings]], each checked against its type before any is
        kept, the app told (settings_changed); `links` (step 29.4), where a link to something in it opens, clicked
        in the page ("window", a new window of the desktop app's; "tab", a screen tab; "here", above what is
        shown); `background`, whether an app with [[schedules]] goes on running them while none of its instances
        is open -> {agent?, on_task?, settings?, links?, background?} (capability `manage_apps`)"""
        return self._call("apps.choose", {
            "app": app,
            "agent": agent,
            "on_task": on_task,
            "settings": settings,
            "links": links,
            "background": background,
        })

    def decide(self, id: str, approve: bool) -> Dict[str, Any]:
        """the user's answer to an agent's request to install, update or uninstall an app (the home's app_requests):
        done as asked, or declined; the agent told -> the request, settled (capability `manage_apps`)"""
        return self._call("apps.decide", {"id": id, "approve": approve})


class SystemCommands(parts.Part):
    _part = "commands"

    def run(self, app: str, command: str, target: Dict[str, Any]) -> Any:
        """a command the user picked, run: app `app`'s `command` handler given `target` ({point, ...}: what it was
        picked on, of the shape that point gives) -> what it answers. Refused unless the app offers that command
        there: in the palette, by a [[menus]] entry at that point, or on its [[status]] item (capability
        `contributions`)"""
        return self._call("commands.run", {"app": app, "command": command, "target": target})


class SystemConfig(parts.Part):
    _part = "config"

    def read(self) -> Dict[str, Any]:
        """ag's settings, its config.toml as Settings shows it: {path, exists, text, version, error ("": it parses),
        env, llm, policies, pollers, cli} (capability `config`)"""
        return self._call("config.read", {})

    def model(self, model: str, api_base: Optional[str] = None, key_env: Optional[str] = None) -> Dict[str, Any]:
        """the Gatherer's model set, as `ag model` sets it (`api_base`, `key_env`: none left as they are, "" removed)
        -> the settings, and `said`: what it runs on, in words. Invalid: no model named (capability `config`)"""
        return self._call("config.model", {"model": model, "api_base": api_base, "key_env": key_env})

    def defaults(
        self,
        version: str,
        policy: Optional[str] = None,
        pollers: Optional[List[Any]] = None,
        group: Optional[str] = None,
        harness: Optional[str] = None,
    ) -> Dict[str, Any]:
        """what a new group gets -- its policy, its pollers -- the group `ag` names by default (`group`), and the
        harness a new agent starts on where it names none (`harness`, [start] harness: one of the harnesses
        Lighthouse has, "" none set; step 25), set in config.toml as it was read (`version`) -> the settings.
        Refused: no config.toml yet, or it changed since; invalid: a policy, poller, name or harness ag would not
        take (capability `config`)"""
        return self._call("config.defaults", {
            "version": version,
            "policy": policy,
            "pollers": pollers,
            "group": group,
            "harness": harness,
        })

    def save(self, text: str, version: str) -> Dict[str, Any]:
        """config.toml replaced by `text`, as the user edited the one read (`version`) -> the settings. Invalid: it
        does not parse; refused: the file changed since (capability `config`)"""
        return self._call("config.save", {"text": text, "version": version})


class SystemContributions(parts.Part):
    _part = "contributions"

    def watch(self) -> Stream:
        """what the apps found add to the shared screen (README.md, "Contributions"), now, then again each time it
        changes: {commands: [{app, label, name, title, icon, palette}], menus: [{app, command, on, when}], badges:
        [{app, label, badge, title, icon, group, channel, value, tip}], status: [{app, label, item, title, icon,
        command, text, tip}]} -- for whoever draws a contribution point to draw what is offered there (capability
        `contributions`)"""
        return self._call("contributions.watch", {})


class SystemGrants(parts.Part):
    _part = "grants"

    def mint(self, call: str, ref: str) -> Dict[str, Any]:
        """(1.15) a grant to tell the agent of `call` once `ref` -- as that agent reaches it -- is done (agents_when)
        -> {grant, target, group, status}: the grant's token, the platform's record keeping only its hash; (37.3b)
        `target` as `lighthouse agents when` shows it to the agent, `group` and `status` its; refused for the
        agent itself, and for one it does not reach (capability `coordinate`)"""
        return self._call("grants.mint", {"call": call, "ref": ref})

    def revoke(self, call: str, grant: str) -> Dict[str, Any]:
        """(1.15) a grant of the agent of `call` withdrawn (agents_unwatch) -> {revoked}; refused for another agent's
        (capability `coordinate`)"""
        return self._call("grants.revoke", {"call": call, "grant": grant})

    def handover(self) -> Dict[str, Any]:
        """(1.15, step 37.3b) the watches the agent layer kept waiting, each word for word with a grant minted here
        from its own watcher and target, and the subagents open there not started to stay and not touched, each
        with a grant to close it once it has answered from its own starter (the one other place that mints) --
        once each, again only until `grants.handed` says the app keeps it; a watch handed over before and no
        longer handed out (told by the agent layer meanwhile) has its grant revoked -> {watches, next, subagents}:
        `next` the number after the highest any watch had (capability `coordinate`)"""
        return self._call("grants.handover", {})

    def handed(self, ids: List[Any], subagents: Optional[List[Any]] = None) -> Dict[str, Any]:
        """(1.15, step 37.3b) the handed-over watches `ids`, and subagents `subagents` (their ids), kept by the app:
        minted no more; the watches no longer looked at by the agent layer -> {handed, subagents} (capability
        `coordinate`)"""
        return self._call("grants.handed", {"ids": ids, "subagents": subagents})


class SystemHistory(parts.Part):
    _part = "history"

    @parts.renamed
    def build(self, agent: str, group: Optional[str] = None) -> Dict[str, Any]:
        """ag asked to build the agent's history now: what its group's policy says came of it (capability `chat`)"""
        return self._call("history.build", {"channel": agent, "group": group})

    @parts.renamed
    def complete(
        self,
        prompt: str,
        instruction: str,
        purpose: Optional[str] = None,
        agent: Optional[str] = None,
        group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """the group's model run, in the background, over `prompt`, `instruction` its system message, logged as
        `purpose` and put to the agent `channel` too, where one is named: the job as it is given -- {id, group,
        purpose, agent, prompt_tokens, running} (capability `chat`)"""
        return self._call("history.complete", {
            "prompt": prompt,
            "instruction": instruction,
            "purpose": purpose,
            "channel": agent,
            "group": group,
        })

    def job(self, job: str, wait: Optional[float] = None) -> Dict[str, Any]:
        """a history.complete job as it is once it is over, or `wait` seconds (60 at most) have passed: as it was
        given, and running, model, output, error, finished (capability `chat`)"""
        return self._call("history.job", {"job": job, "wait": wait})

    def stop(self, job: str) -> None:
        """a history.complete job stopped (capability `chat`)"""
        return self._call("history.stop", {"job": job})

    def save(
        self,
        kind: str,
        made: Dict[str, Any],
        target: str,
        directory: Optional[str] = None,
        harness: Optional[str] = None,
        version: Optional[str] = None,
    ) -> Dict[str, Any]:
        """what the model made -- `kind` agents (an AGENTS.md), memory or skill; `made` {output, memories, name} --
        saved where `harness` reads it: `target` dir (the sessions of `directory`) or user (every one). Without
        `version` the plan: {files: [{path, action, text}], where, note, home, harness, version}; with the plan's,
        written -> {saved, where}, refused if a file changed since (capability `chat`)"""
        return self._call("history.save", {
            "kind": kind,
            "made": made,
            "target": target,
            "directory": directory,
            "harness": harness,
            "version": version,
        })


class SystemHome(parts.Part):
    _part = "home"

    def read(self, topics: Optional[List[Any]] = None) -> Dict[str, Any]:
        """the home as the platform's list has it, read now (as /api/home): every group and its agents -- each its
        state, what it asks, its session -- its apps' open notifications; what the user keeps of them (the list's
        tree: nodes, items; saved, seen; the start group: start_group); the harnesses (harness_info, harnesses),
        where a new agent starts (cwd, home_dir, permission_modes), the group each open app is in (app_groups),
        the agents' requests to install an app (app_requests); `topics`, the home's fields wanted (none: all) --
        those alone, and `now` (capability `home`)"""
        return self._call("home.read", {"topics": topics})

    def launch_options(self, recent: Optional[bool] = None) -> Dict[str, Any]:
        """the launcher's groups, filing folders, recent working directories, available harnesses and machines
        (capability `home`)"""
        return self._call("home.launch_options", {"recent": recent})

    def watch(self, topics: Optional[List[Any]] = None) -> Stream:
        """the home as it changes (the page's stream's): items {home, v} -- the home whole, home.read's, first and
        again whenever its changes would not do -- then {v, base, changes}: the changes that make the item
        before's home (`base`, its `v`) this one, each {kind, id, set?, unset?, put?, delete?}: a record of the
        home by its kind (home, group, agent, app, notice, folders, folder, tasks, task, saved, seen, harness,
        app_group, app_request) and the keys on the way to it (sync/patch.py); `topics`, the home's fields
        followed (none: all) -- their records and changes alone, and `now`. A watcher whose home the changes don't
        fit closes the stream and opens it again: the home whole (capability `home`)"""
        return self._call("home.watch", {"topics": topics})

    def seen(self, seen: List[Any]) -> Dict[str, Any]:
        """items of the home the user looked at -- `seen` [[group, item, last], ...], `item` an agent's channel or
        "app:<instance id>", `last` when what was seen happened -> every one seen ({group: {item: last}}): what an
        agent's Finished and an app's Notified are counted from (capability `home`)"""
        return self._call("home.seen", {"seen": seen})


class SystemMachines(parts.Part):
    _part = "machines"

    def create(
        self,
        name: str,
        kind: str,
        fields: Optional[Dict[str, Any]] = None,
        folder: Optional[str] = None,
        to: Optional[str] = None,
        home: Optional[str] = None,
        folders: Optional[List[Any]] = None,
    ) -> Dict[str, Any]:
        """(step 25) a machine added by kind, as the machines service does it (lighthouse/core/machines/jobs.py) ->
        its job, followed by machines.jobs: `kind` ssh (`fields` {host, user?, key?, port?}), gcloud ({zone,
        instance, project}), container ({image?, on?: the machine it runs on, `local` by default}) or command
        ({command}); Python checked there (3.9 or newer); `folder`, a folder of the home's machine, copied in (to
        `to`, else <its home folder there>/<its name> -- something there already: the job asks first,
        machines.answer); `home` Lighthouse's folder there (~/.lighthouse-node); then listed, as machines.list
        says it (capability `manage_apps`)"""
        return self._call("machines.create", {
            "name": name,
            "kind": kind,
            "fields": fields,
            "folder": folder,
            "to": to,
            "home": home,
            "folders": folders,
        })

    def delete(self, name: str) -> Dict[str, Any]:
        """(step 25) a machine added by kind removed, and what adding it made: its container (only one started for
        it, still carrying its label), or Lighthouse's folder there where adding made it -> its job. Refused: one
        added otherwise (`lighthouse machines remove` takes it off the list) (capability `manage_apps`)"""
        return self._call("machines.delete", {"name": name})

    def jobs(self) -> List[Any]:
        """(step 25) each add and remove by kind, running or ended in the last ten minutes, oldest first: {id, what,
        machine, title, state, error, steps: [{text, state, said}], started, ended, result, asking} -- `asking`,
        what it waits to be answered (machines.answer) (capability `manage_apps`)"""
        return self._call("machines.jobs", {})

    def answer(self, job: str, choice: str, folder: Optional[str] = None) -> Dict[str, Any]:
        """(step 25) the answer to what job `job` asks: a folder there already where one is to be copied -- `choice`
        into (copy into it), other (into `folder`, a full path there: asked again if that is there too) or skip
        (no copy) -> the job (capability `manage_apps`)"""
        return self._call("machines.answer", {"job": job, "choice": choice, "folder": folder})

    def details(self) -> List[Any]:
        """(step 25) what is known of each machine listed, and of each added by kind and listed no more: {name,
        listed, made (added by kind: machines.delete removes it), kind, python, hostname, home_dir, made_home,
        added, container: {name, host, image}, copied: {from, to, how, files, bytes}, and (Step 25's "Trouble")
        its link's as the machines service last told it: said (what its reach wrote during its last failed try,
        the lines worth showing), hint (its cause in plain words, where one is known), next (when it is tried
        next; null while a try is on, or it is reachable), tries} (capability `manage_apps`)"""
        return self._call("machines.details", {})

    def serve(
        self,
        name: str,
        home: Optional[str] = None,
        port: Optional[int] = None,
        to: Optional[str] = None,
    ) -> Dict[str, Any]:
        """(step 27) a Lighthouse home started on machine `name`, as the machines service does it
        (lighthouse/core/machines/servers.py) -> its job, followed by machines.jobs: Node and Python checked
        there, this home's Lighthouse checkout copied in (to `to`, else <its home folder there>/lighthouse;
        something there already: the job asks first, machines.answer -- into it is an update), installed and built
        there, and its home `home` (~/.lighthouse) started with its platform on `port` (4200) (capability
        `manage_apps`)"""
        return self._call("machines.serve", {"name": name, "home": home, "port": port, "to": to})

    def unserve(self, name: str) -> Dict[str, Any]:
        """(step 27) the Lighthouse home started on machine `name` stopped (everything of it) -> its job; its folders
        stay there (capability `manage_apps`)"""
        return self._call("machines.unserve", {"name": name})

    def servers(self) -> List[Any]:
        """(step 27) each Lighthouse home started on a machine: {machine, state: running | stopped | unreachable,
        code, home, port, address, started, commit} (capability `manage_apps`)"""
        return self._call("machines.servers", {})

    def connect(self, name: str) -> Dict[str, Any]:
        """(step 27) a window onto the Lighthouse home started on machine `name` (running): this home's platform run
        as a window there, which serves that home's page and apps on ports of its own here and passes everything
        to it -> {machine, url, folder}: the window's address, and its folder (its desktop token there, for the
        desktop app); the one open already, if there is one (capability `manage_apps`)"""
        return self._call("machines.connect", {"name": name})

    def disconnect(self, name: str) -> Dict[str, Any]:
        """(step 27) the window onto machine `name`'s Lighthouse closed -> {closed: whether one was open} (capability
        `manage_apps`)"""
        return self._call("machines.disconnect", {"name": name})

    def lend(self, name: str, named: Optional[str] = None) -> Dict[str, Any]:
        """(step 27.3) this machine lent to the Lighthouse home started on machine `name`: from now on that home
        reaches it back over the link to `name`, listing it as `named` (default: what this home calls its machine,
        else its host name), and anything of that home -- its agents included -- can run programs here as this
        machine's user; -> its job, done once that home reaches it. Off until asked (capability `manage_apps`)"""
        return self._call("machines.lend", {"name": name, "named": named})

    def unlend(self, name: str) -> Dict[str, Any]:
        """(step 27.3) this machine taken back from the Lighthouse home on machine `name`: at once, what that home
        runs here through the link ended and refused from now on; then, as a job, the machine it lists removed
        there and what it ran here stopped -> its job (capability `manage_apps`)"""
        return self._call("machines.unlend", {"name": name})

    def retry(self, name: str) -> Dict[str, Any]:
        """(Step 25's "Trouble") machine `name`'s link tried again now, where it is down and waits out its backoff
        (its backoff from its first again; one being tried, or up: nothing done) -> its state as the machines
        service had it when asked: {name, state, since, why, tries, said, hint, next, ...} (capability
        `manage_apps`)"""
        return self._call("machines.retry", {"name": name})

    def instances(self) -> List[Any]:
        """(step 34) the Lighthouse instances found on each machine, its Lighthouse folders looked through, reading
        only (the machines service's `instances`): [{machine, folders, host, user, found: [{kind: server | client
        | node, path, running, ...}], said: [{folder, why}], error}] (capability `manage_apps`)"""
        return self._call("machines.instances", {})

    def use(self, name: str) -> Dict[str, Any]:
        """(step 34) machine `name` used as a client of this home from now on: agents' commands and apps may be
        placed there -> it, as the machines service lists it (capability `manage_apps`)"""
        return self._call("machines.use", {"name": name})

    def unuse(self, name: str) -> Dict[str, Any]:
        """(step 34) machine `name` no longer used as a client of this home: nothing new is placed there; what runs
        there runs on -> it (capability `manage_apps`)"""
        return self._call("machines.unuse", {"name": name})

    def listing(
        self,
        name: str,
        dir: Optional[str] = None,
        group: Optional[str] = None,
        alone: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """(step 35) the folders in `dir` (none: the machine's home folder) on machine `name` (`local`: this one),
        folders only, for a start box's Browse… -- listed there by a program run once on it through its
        supervisor, nothing placed or kept -> {dir, home, folders, more}. A read: it adds, removes and reaches no
        machine (those are `machines`'s). not_found: not listed; unavailable: its link is down or it does not
        answer; invalid: `dir` is not a folder there. (1.30) `name` another Lighthouse instance of this server
        (`lighthouse:<id>`, as agents.create's `machine`): its own folders, listed there for a start in `group`
        (`alone`: one on its own, run under it) -- the data server's router checking it as a launch in that group
        (launch_forbidden: a group not shared with both; unavailable: that instance not running, or a data server
        older than router 1.4) (capability `organize`)"""
        return self._call("machines.listing", {"name": name, "dir": dir, "group": group, "alone": alone})

    def folders(self, name: str, folders: Optional[List[Any]] = None) -> List[Any]:
        """(step 34) machine `name`'s Lighthouse folders (`local`: this one's): as they are (`folders` not given), or
        said ([]: the defaults, ~/.lighthouse, ~/.lighthouse-clients, ~/.lighthouse-node*, again) -> them
        (capability `manage_apps`)"""
        return self._call("machines.folders", {"name": name, "folders": folders})

    def starting(
        self,
        what: str,
        machine: str,
        path: Optional[str] = None,
        folder: Optional[str] = None,
        port: Optional[int] = None,
        client: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """(step 34) what starting it would run, running nothing, for the user's confirmation: `what` server (a new
        one on `machine`, its home `folder`), found (the server found stopped at `path`), client (this machine a
        client of the server found at `path`, in `folder`) -> {what, machine, folder, port, command} (capability
        `manage_apps`)"""
        return self._call("machines.starting", {
            "what": what,
            "machine": machine,
            "path": path,
            "folder": folder,
            "port": port,
            "client": client,
        })

    def start(
        self,
        what: str,
        machine: str,
        path: Optional[str] = None,
        folder: Optional[str] = None,
        port: Optional[int] = None,
        client: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """(step 34) it started, as machines.starting says it, as a job -- the user's click, once confirmed, alone ->
        its job (capability `manage_apps`)"""
        return self._call("machines.start", {
            "what": what,
            "machine": machine,
            "path": path,
            "folder": folder,
            "port": port,
            "client": client,
        })


class SystemNotify(parts.Part):
    _part = "notify"

    def settle(self, group: str, id: str, which: str) -> None:
        """an app instance's open notification (`which`: its id, or its key) dismissed by the user, from the list or
        a pop-up: settled, gone from the home's (capability `notifications`)"""
        return self._call("notify.settle", {"group": group, "id": id, "which": which})


class SystemSubagents(parts.Part):
    _part = "subagents"

    def look(self, subagents: List[Any]) -> Dict[str, Any]:
        """(1.15) each subagent the app keeps ({id, by, grant}) looked at by the agent layer: whether it has answered
        its starter's turn and is done -> {looked, refused}: one the user touched refused, its grant revoked
        (capability `coordinate`)"""
        return self._call("subagents.look", {"subagents": subagents})

    def close(self, id: str, by: str, grant: str) -> Dict[str, Any]:
        """(1.15) the subagent closed, if the agent layer finds it answered and the user has not touched it -- its
        grant used -> {closed} (capability `coordinate`)"""
        return self._call("subagents.close", {"id": id, "by": by, "grant": grant})


class SystemTools(parts.Part):
    _part = "tools"

    def call_as(self, call: str, tool: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """(1.14) the tool `tool` called as the agent of `call` would call it itself -- routed and checked as its own
        (the instance it may use; `args`' instance) -> the tool's result {content, isError}; a tool of the calling
        app's own refused (capability `coordinate`)"""
        return self._call("tools.call_as", {"call": call, "tool": tool, "args": args})


class SystemTree(parts.Part):
    _part = "tree"

    def ls(self, call: str, path: Optional[str] = None) -> str:
        """(1.14) one place of the list as the agent of `call` sees it -- a folder by its path from its root,
        app:<id> (an app and its own agents), / the top; none, where it is: its folders, agents and app instances
        (`lighthouse ls`) (capability `coordinate`)"""
        return self._call("tree.ls", {"call": call, "path": path})

    def make(self, name: str, parent: Optional[str] = None, kind: Optional[str] = None) -> Dict[str, Any]:
        """a new folder named `name` under node `parent` -- a folder ("folder:<n>"); none or "all": at the list's top
        -- or, `kind` "group", a new group titled `name`, no place in the list (step 35's untie: a group is no
        node) -> what the change answered, with the list's tree after it: {nodes, items, now}, made: its node (a
        group's "group:<name>") (capability `organize`)"""
        return self._call("tree.make", {"name": name, "parent": parent, "kind": kind})

    def rename(self, node: str, name: str) -> Dict[str, Any]:
        """a folder's or task's name; `node` "group:<name>": that group's title ("": its own again) -> what the
        change answered, with the list's tree after it: {nodes, items, now} (capability `organize`)"""
        return self._call("tree.rename", {"node": node, "name": name})

    def move(
        self,
        to: str,
        items: Optional[List[Any]] = None,
        group: Optional[str] = None,
        nodes: Optional[List[Any]] = None,
        plan: Optional[bool] = None,
        keep: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """(step 35: refiles only, no one's group changed) `items` of group `group` -- agents by their channels, app
        windows as "app:<id>" -- put under node `to` (a folder, "all" the top), each keeping its group (a task's
        every item: the task with them; some of them: out of it); in a task of their group ("task:<n>"), joining
        it. Or one of `nodes`: a folder, into another folder or the top; a task, its items with it -> what the
        change answered, with the list's tree after it: {nodes, items, now}. `plan` and `keep` are taken and
        change nothing: there is never anything to ask (capability `organize`)"""
        return self._call("tree.move", {
            "to": to,
            "items": items,
            "group": group,
            "nodes": nodes,
            "plan": plan,
            "keep": keep,
        })

    def task(self, group: str, items: List[Any], name: Optional[str] = None) -> Dict[str, Any]:
        """a task made of `items` (two or more) of group `group`, where the first of them is, called `name` (none:
        named by what is in it), each agent attached to its apps -> what the change answered, with the list's tree
        after it: {nodes, items, now}, task, attached. Refused: the coordinator agent, an app every agent of the
        group uses (capability `organize`)"""
        return self._call("tree.task", {"group": group, "items": items, "name": name})

    def remove(self, node: str) -> Dict[str, Any]:
        """the folder `node` gone, what was in it moved up -> what the change answered, with the list's tree after
        it: {nodes, items, now} (capability `organize`)"""
        return self._call("tree.remove", {"node": node})

    def close(self, node: str) -> Dict[str, Any]:
        """a folder closed: every agent in it closed, whatever its group, its bookmark off, its terminals ended, then
        it marked closed, with the folders in it -> what the change answered, with the list's tree after it:
        {nodes, items, now}, left (the agents left open) (capability `organize`)"""
        return self._call("tree.close", {"node": node})

    def reopen(self, node: str) -> Dict[str, Any]:
        """a closed folder open again -> what the change answered, with the list's tree after it: {nodes, items, now}
        (capability `organize`)"""
        return self._call("tree.reopen", {"node": node})

    def hide(self, node: str, choice: str) -> Dict[str, Any]:
        """node `node` (a folder, a task, or "all") kept "hidden" or "shown" in the list ("": as it is) -> what the
        change answered, with the list's tree after it: {nodes, items, now} (capability `organize`)"""
        return self._call("tree.hide", {"node": node, "choice": choice})

    def set_group(
        self,
        node: str,
        group: Optional[str] = None,
        move: Optional[bool] = None,
        plan: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """(step 35) folder `node`'s group setting: the group what starts in it from now on gets -- a group's name,
        "self:" (on its own), or none (unset: its parent's; at the top, [start] group) -- kept -> {set: {node,
        group}}, with the list's tree after it: {nodes, items, now}. `move`: everything under it now, whatever its
        group, put in the group it gives now (the user's "put everything in this folder in one group"), each kept
        where it is filed (`moved`: those items); with `plan`, what that would move, nothing set: {plans}
        (capability `organize`)"""
        return self._call("tree.set_group", {"node": node, "group": group, "move": move, "plan": plan})

    def regroup(
        self,
        to: str,
        items: Optional[List[Any]] = None,
        plan: Optional[bool] = None,
        from_group: Optional[str] = None,
    ) -> Dict[str, Any]:
        """(step 35) agents (channels) and app windows ("app:<id>") put in group `to` -- the agent layer's move from
        the group each is in, each kept where it is filed -- or, `to` "self:", each agent on its own where it is
        -> {regrouped: {to, agents, apps}}, with the list's tree after it: {nodes, items, now}. `plan`: what it
        would do, to ask first: {plans: [{from, agents, ...}]}. Or `from_group` in place of `items` (capability
        `organize` too, besides `regroup`): every agent and app window of that group put in `to` -- the merge: it
        gone (its agents' history kept), nothing in the list moved; its coordinator agent over the group `to`'s
        where `to` has none, else closed -> {merged: {group, agents, apps, joined, from, crew?}} and the tree;
        `plan`: {merge: {from, to, agents, before, apps, crew?}} (capability `regroup`)"""
        return self._call("tree.regroup", {"to": to, "items": items, "plan": plan, "from_group": from_group})


class SystemUpdate(parts.Part):
    _part = "update"

    def plan(self, tests: Optional[bool] = None) -> Dict[str, Any]:
        """what updating Lighthouse would do (`lighthouse update --plan`, its repository fetched first): {can,
        why_not, up_to_date, live, target ({commit, short, subject, date}), changes [{commit, short, subject}],
        more, files, restarts [{name, label, closes, why}] (the platform's last), full {why, closes} or null (the
        supervisor's code: every agent ends), backends [{name, label, closes, why, process, pid}] (a running
        shipped app's backend whose code changes, or that runs the code of before an earlier update: restarted;
        none in a full restart), stops [{name, label, closes, process, pid}] (a running backend whose app is no
        longer shipped or installed: stopped), clients [{server, as, folder, restarts, full, why, closes}] (step
        32.2c: each client on this machine whose own processes run older code: restarted after the hook servers,
        its server listing this machine throughout), homeless (no home on this machine: its clients alone
        restart), install {python, packages}, check (`tests`: the go-live check's {tests, of, suites, minutes,
        everything}, null where it can't tell), running (an update under way: its progress)} -- and, of the home,
        `agents` [{agent, name, group, status}] (each open agent: those a full restart ends; those running, whose
        reply a hook server's restart may cut) and `apps` [{name, label, commit, open}] (each app from git with a
        newer commit, and how many of its windows are open) -- and (step 32.3a) `old_rule` [{agent, name, group,
        state, why, since}] (the runs still on the old rule, answered as they say with no run token: waiting,
        started again with one once their turn is over; kept, started outside the agent service, until they end;
        starting, started again with one and not ready yet; asking, started again and at a menu or a dialog in its
        terminal, waiting on the user; and failed, not started again: AgentAPI's `old_rule`) (capability
        `manage_apps`)"""
        return self._call("update.plan", {"tests": tests})

    def start(self, to: str, force: Optional[bool] = None, apps: Optional[List[Any]] = None) -> Dict[str, Any]:
        """Lighthouse updated to commit `to` (as update.plan named it), on its own (`lighthouse update --start`,
        which outlives the restarts it makes): the go-live check first unless `force`, then the update, then the
        `apps` named updated -> {started, log} or {started: false, why} (capability `manage_apps`)"""
        return self._call("update.start", {"to": to, "force": force, "apps": apps})

    def progress(self) -> Dict[str, Any]:
        """the last update's progress (<home>/run/update.json), null where none ran: {state (running, done, failed),
        said, started, ended, log, from, to, full, force, apps, steps [{name, label, state (waiting, running,
        done, failed, skipped), said, at}], step} (capability `manage_apps`)"""
        return self._call("update.progress", {})


class SystemWatches(parts.Part):
    _part = "watches"

    def look(self, watches: List[Any]) -> Dict[str, Any]:
        """(1.15) each watch the app keeps ({id, group, watcher, target, note, created, seen_running, outcome,
        grant}) looked at by the agent layer: its group and whether its target was seen at work as they are now,
        and whether it is due (`tell`, or `moved`, `told_in`) -> {looked, refused}: one whose grant is refused not
        looked at, said why; one the app ended itself (`ended`: true) not looked at either, its grant closed, said
        in `refused` (capability `coordinate`)"""
        return self._call("watches.look", {"watches": watches})

    def tell(self, watch: Dict[str, Any]) -> Dict[str, Any]:
        """(1.15) the watch told, if the agent layer's look finds it due now -- its grant claimed, used once told (or
        once it cannot be told at all, as the agent layer's own watches), given back where its watcher's box
        cannot take it now (`busy`: told at a later look) -> {told, due, busy?, failed?, look, retry?,
        unsettled?}: `retry` (why) where nothing was asked of the telling -- its grant not claimed or the watch
        not looked at, the database not answering: asked again at a later look; `unsettled` where it was answered
        and its grant could not be closed: the app ends the watch and says so at a look (`ended`) (capability
        `coordinate`)"""
        return self._call("watches.tell", {"watch": watch})


class System:
    """The system tier's calls of one instance (`at`), part by part."""

    access: SystemAccess
    actors: SystemActors
    agents: SystemAgents
    apps: SystemApps
    commands: SystemCommands
    config: SystemConfig
    contributions: SystemContributions
    grants: SystemGrants
    history: SystemHistory
    home: SystemHome
    machines: SystemMachines
    notify: SystemNotify
    subagents: SystemSubagents
    tools: SystemTools
    tree: SystemTree
    update: SystemUpdate
    watches: SystemWatches

    def __init__(self, session: Any, instance: Any) -> None:
        self.access = SystemAccess(session, instance)
        self.actors = SystemActors(session, instance)
        self.agents = SystemAgents(session, instance)
        self.apps = SystemApps(session, instance)
        self.commands = SystemCommands(session, instance)
        self.config = SystemConfig(session, instance)
        self.contributions = SystemContributions(session, instance)
        self.grants = SystemGrants(session, instance)
        self.history = SystemHistory(session, instance)
        self.home = SystemHome(session, instance)
        self.machines = SystemMachines(session, instance)
        self.notify = SystemNotify(session, instance)
        self.subagents = SystemSubagents(session, instance)
        self.tools = SystemTools(session, instance)
        self.tree = SystemTree(session, instance)
        self.update = SystemUpdate(session, instance)
        self.watches = SystemWatches(session, instance)


def at(here: Any) -> System:
    """The system tier's calls of `here`'s instance (here: lighthouse.at(instance))."""
    return System(here._session, here.instance)


def of(lighthouse: Any) -> System:
    """The system tier's calls bound to no instance -- the backend's own, as an app whose panels are bound to
    none makes them (Chat's: every agent's pane), each naming its agent's group (`group`)."""
    return System(lighthouse._session, None)
