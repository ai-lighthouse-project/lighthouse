# The `lighthouse` interface

The contract between Lighthouse and its apps, and nothing that runs an app: what an app may ask of Lighthouse and what Lighthouse
asks of it, how the two talk, what an app's manifest says, what each capability allows. It is written as **data** that
any language reads -- this folder, lighthouse/platform/protocols/ -- with **test vectors** any implementation must pass --
`vectors/` -- and, in Python, the codecs and checks of `lighthouse_interface` (lighthouse/sdk/lighthouse_interface/), which the
library apps are written with (`lighthouse_app`, beside it) is built on. The platform, in TypeScript (lighthouse/platform/src,
on @lighthouse/protocol, frontend/packages/protocol), reads the same data, implements the rules below, and passes the
same vectors.

```
lighthouse/platform/protocols/       the contract as data
  definition.json             every call and handler of both tiers, the protocol's version, the error kinds
  definition.schema.json      definition.json's format
  capabilities.json           what an app may ask in [capabilities], in the words the user is shown, and its tier
  manifest.schema.json        app.toml's format as JSON Schema
  contributions.json          (1.4) Lighthouse's contribution points: what a command picked at each is given, and the
                              facts a menu's `when` there may test
  vectors/
    capabilities.json         a manifest, a call and its context -> allowed, or refused by which kind of error
    contributions.json        a `when` and a point's facts -> whether it holds, or refused; a target -> as given
    manifest.json             an app.toml -> what it says (its defaults applied), or refused at which key
    wire.json                 messages and frames as they go on the wire and back; links; versions
    schedules.json            a [[schedules]] table and a time -> when it was last due, when next
lighthouse/sdk/lighthouse_interface/    its Python
  __init__.py                 PROTOCOLS: this folder in a checkout, its own copy (data/) where installed; read_data
  definition.py               the definition, loaded (CALLS, HANDLERS, SYSTEM, PROTOCOL, ERRORS, schema())
  protocol.py  frames.py  errors.py  links.py  schedules.py  events.py
  manifest.py                 app.toml read and checked: the schema's checks and the rules below
  capabilities.py             the one capability check (`check`), first party, served files
  contributions.py            (1.4) the contribution points, a `when` read and tested, a target checked
  schema.py                   `python -m lighthouse_interface.schema`: the public contract as JSON Schema
```

Standard library only. Installed with the SDK on its own (`pip install lighthouse/sdk`, from a checkout: its build copies
this folder into the wheel's `lighthouse_interface/data/`), or with Lighthouse (a wheel carries it as `lighthouse_interface`,
its copy of the data with it). Its tests: `tests/test_interface.py` (the vectors, the schemas),
`tests/test_lighthouse_definition.py`, `tests/test_lighthouse_versions.py`, and the codecs' own.

## The definition

`definition.json`, its format `definition.schema.json`:

| Key | What |
|---|---|
| `protocol` | `"<major>.<minor>"`. Within a major only additions: a call, an optional parameter, a handler, a key of an answer. Each minor is recorded as it was released, `tests/lighthouse_schema/<v>.json` (the public contract as `schema()` makes it), and `test_lighthouse_versions` holds the definition to every record of its major |
| `added` | what each minor added, in words |
| `frames` | the media type of a stream of frames (below) |
| `system_capabilities` | the system tier's capabilities: `chat` (an agent's pane), and the shell's -- `home`, `organize`, `regroup`, `layout`, `config`, `manage_apps`, `notifications`, `contributions` |
| `errors` | the error kinds (below), each with the HTTP status a panel's request is answered with |
| `calls` | the public contract's calls, by name `<part>.<what>` |
| `handlers` | the public contract's handlers: what Lighthouse asks of an app, which the app registers |
| `system` | the system tier's calls |

A call: `where` -- `both` (the backend, bound to an instance by `lighthouse.at(instance)`, and the panel, bound to its
own), `backend`, or `panel` (what acts on the page in front of the user: `lighthouse.ui`); `params`, an object **in
order** -- the order a panel's positional arguments follow -- each name ending in `?` optional, each value a type
(`string`, `integer`, `number`, `boolean`, `object`, `array`, `any`, `bytes`: raw bytes carried after the message,
`null`); `returns` (of a stream: each item); `capability`, the manifest's capability it needs, if any; `stream`,
answered by a stream of items; `since`, the version it came in, and `params_since`, a parameter added after it;
`unbound`, the app's own, its backend making it bound to no instance; `doc`. A handler has the same, `where` saying who
answers it (`both`: the backend and each open panel are told). The instance a call is bound to is never a parameter:
the binding adds it.

**The system tier** (`system`): what only Lighthouse's own apps -- first party: shipped with it, in its repository's
`apps/` -- may call, versioned with Lighthouse itself: free to change in any commit, never in the public schema or the
public calls' types. Each system call is refused to any app not first party, whatever its manifest asks, and needs the
system capability it names; installing refuses a manifest asking one unless it is first party. A system call named as a
public one (`agents.send`) is that call as such an app makes it: the public one's parameters among its own, its `where`
and `stream` the same. A system call whose `where` is `panel` is the page's (the compositor answers it for the panel
that asks: `layout.show`, `layout.new_tab`, `notify.system`): no backend makes it.

The system tier's calls, by capability: `chat` -- an agent's pane: `agents.*` (any agent of the home; its own executor
moved to another machine or folder too, `agents.executor`: its pane's Details and its card in the list; what is at
paths on its machine and a picture file there, read through its executor, `agents.paths`, `agents.image_file`: the
pictures and paths of its messages), `history.*`;
`home` -- the whole home read (`home.read`) and followed (`home.watch`: the home whole, then its changes, by its
records), the apps found and open (`apps.list`), what the user looked at (`home.seen`) -- each actor's latest
turn, the Monitor's cards, is the Monitor's backend's own, of `agents.events` (`home.monitor` until step 15); `organize` -- actors started (`agents.create`, `agents.coordinator`) and saved (`agents.save`),
`groups.*`, `folders.*`, `tasks.*`, apps opened, started, renamed, put to sleep and closed (`apps.open` ... `apps.sleep`);
`regroup` (step 35) -- `tree.regroup` alone: actors and app windows moved from one group to another -- Chat's Details and
Manage groups', split from `organize` so Chat, which draws what agents write, is given no other change of the list; a
group merged whole into another (`tree.regroup`'s `from_group`) needs `organize` too (Manage groups');
`layout` -- what the page shows (`layout.watch`, `show`, `close`), what it follows of a change of groups made elsewhere
(`layout.follow`: Groups'), the new tab a new_tab slot's panel draws, what is typed on it and where this browser starts
things (`layout.new_tab`, `layout.set_draft`, `layout.set_start`: the Launcher's, the start pick the Sidebar's too), and
its frame host's (`apps.watch`, `apps.handle`);
`config` -- ag's settings (`config.read`, `model`, `defaults`, `save`) and the page's look (`config.look`);
`manage_apps` -- the app manager (`apps.catalog` ... `apps.decide`), and the machines added and removed by kind as
the machines service does it (`machines.create`, `delete`, `jobs`, `answer`, `details`: Settings' Machines, step 25),
and Lighthouse's own update (`update.plan`, `start`, `progress`: the `lighthouse update` command's, Settings' Update);
`notifications` -- the platform's notes and
notifications (`notify.*`; not the public `notify`, an app's own `notices.*`).

What is generated from it, each checked for drift:

| Generated | By | Checked by |
|---|---|---|
| `frontend/packages/protocol/src/definition.gen.ts`, `frontend/packages/kit/lighthouse.d.ts`, `lighthouse-system.d.ts` | `frontend/packages/kit/scripts/gen-kit.mjs`, reading definition.json | `pnpm check:kit`, `tests/test_panel_kit.py` |
| `lighthouse/sdk/lighthouse_app/calls.py`, `system.py` | `python -m lighthouse_app.generate` | `tests/test_lighthouse_definition.py` |
| `frontend/packages/app/src/calls.gen.ts` (the Node SDK's calls, both tiers) | `frontend/packages/app/scripts/gen-app.mjs` | `pnpm check:app`, its `process.test.ts` |
| the public contract as JSON Schema | `python -m lighthouse_interface.schema` (`--system`: the system tier) | `tests/test_lighthouse_versions.py` |

A change: edit definition.json (a public call or handler: a new minor -- `protocol`, `added`, its `since`, and the new
record in `tests/lighthouse_schema/`), then `pnpm gen:kit`, `pnpm gen:app` and `python -m lighthouse_app.generate`.

## The wire

An app's backend speaks to Lighthouse over its stdin and stdout -- or, an app Lighthouse did not start (1.7), over a
WebSocket on the platform's address (below, "A connected app") -- and a panel over its own WebSocket (`/_lighthouse/ws` on
its app's origin). All carry the same messages.

- **A message** is one JSON object: on a pipe, one line (`\n` after it); on a WebSocket, one text frame.
- **Bytes** are never base64. A message holding bytes says `"bytes": n`, and exactly n raw bytes follow it -- on a pipe
  right after its newline, on a WebSocket as the next frame, binary. Each bytes value in the message stands in its
  place as `{"$bytes": [offset, length]}`, a slice of those n bytes, in the order they were written; `"bytes"` is the
  message's last key. A message whose bytes are all empty has no `"bytes"` and nothing after it.
- **Ids** are each side's own: the app's (the panel's) odd, Lighthouse's even, so an id names one request whichever side
  sent it.

| Message | What |
|---|---|
| `{"hello": {"protocol", "app", "library", "reattach"}}` | the app's first message (a panel's: `protocol`, `library`); `"reattach": true`, it takes a reattach (below); (1.7) a connected app's also `manifest`, and `group`, `folder`, `instance` where it says them (below) |
| `{"hello": {"protocol", "calls", "pid"}}` | Lighthouse's answer: the calls it serves this app (its system calls only to a first party app), or with `"refused"`, why it refuses the app, and the end; (1.6) `pid`, the platform's process -- a backend run by a supervisor has the supervisor for its parent (LIGHTHOUSE_PLATFORM_PID in its environment says it until a hello does) |
| `{"hello": {"protocol", "calls", "reattach": true}}` | Lighthouse, mid-session: attached to the app's process again (below); the app answers with its hello again |
| `{"id", "call", "args"}` | a request, either way: a call of the definition's, or a handler's |
| `{"reply": id, "value"}` | its answer |
| `{"reply": id, "error": kind, "message"}` | its failure |
| `{"event": name, "args"}` | told, never answered; taken in order |
| `{"reply": id, "stream": true}` | an answer that is a stream: then its items |
| `{"stream": id, "item"}` | each item, as it comes -- from either side: the side that asked may send items on it too (a two-way stream: the desktop link), until it sends its own `end` |
| `{"stream": id, "end": true}` | its end (the answering side's ends it for both) |
| `{"stream": id, "error": kind, "message"}` | or its failure |
| `{"cancel": id}` | a stream (or a request) no longer wanted, by either side |

- **Versions**: both sides of the same major, or both refuse, each saying so; a minor is only additions, so a newer
  minor talks to an older one (the calls in the hello say which it serves).
- **Each request is answered on its own**, so a call made while another waits (an app asking Lighthouse while Lighthouse waits
  for its tool's answer) is answered meanwhile. Events are taken in order.
- **The other side gone** -- its end closed, its process dead -- fails every call waiting and every stream (`gone`),
  and cancels every stream being answered.
- **A panel's connection carries its backend's streams of frames** (`requests.stream` {path, query}, which its hello
  lists): the backend's `request` asked a GET of `path` for the panel's instance, as its origin's `/api/<path>` asks
  it, the panel named (`Request.panel`); its answer of frames (`Response.stream`) a stream of items `{head, data}`
  (data bytes, or null), each frame one -- what the panel kit's `lighthouse.stream` reads there, rather than over an HTTP
  request of its own, which would hold one of the six connections a browser keeps to the app's origin. An answer
  refused (its status: the error kinds' table) or no stream of frames fails it.
- **`protocol.*` calls are the connection's own**, answered whatever the app is: `protocol.echo`, a two-way stream that
  sends back each item it is sent (bytes too) until either side ends it -- what the conformance check streams with.
- **A reattach** (DESIGN.md, step 23, 6). A backend whose stdin and stdout outlive the platform's hold on them -- a
  supervisor's process: a dropped stream to it does not end it -- is attached again by a new stream, Lighthouse's first
  message on it `{"hello": {..., "reattach": true}}`. Only an app whose first hello said `"reattach": true` is reattached;
  any other is restarted. The app then fails every request of its own still waiting (`gone`), ends its streams both
  ways (those it was answered with: `gone`; those it was answering: cancelled), and drops whatever it was still to send
  for the attachment before (a late answer to a request of Lighthouse's) -- what it sends after is the new attachment's
  alone, starting with its hello again (`refused` in it, should it refuse the new one: another major). Its handlers
  and its state are kept: the process goes on, and what follows events subscribes again. Lighthouse, reattaching, passes
  over whatever comes before that hello (what the app sent for the attachment before). Both libraries do this
  (`lighthouse_app`, `@lighthouse/app`); their fakes' `reattach()` plays the platform's side.

**An app's process.** The manifest's `[backend] command` is run in the app's folder (a first `python`: the app's own
environment's, `<folder>/.venv`, else Lighthouse's own Python with the SDK's folder first on `PYTHONPATH`; a first `node`:
the Node on PATH, running a TypeScript app's one built file, `@lighthouse/app` in it), its stdin and
stdout the protocol's, its stderr its log. Its environment marks it: `LIGHTHOUSE_APP`, the app's name (a process started
otherwise connects, below); `LIGHTHOUSE_CLOCK_BEHIND`, seconds its clock is held behind the
computer's (a test harness's fixed clock), where set. Its children inherit neither the pipes nor the mark. The app
speaks first (its hello); the server answers with its own, then either side asks.

**A connected app** (1.7; DESIGN.md, step 28). A process Lighthouse did not start connects to it: a WebSocket to
`/apps/connect` on the platform's address -- the one given, else `LIGHTHOUSE_URL`, else `url` in
`$LIGHTHOUSE_HOME/run/address.json` (LIGHTHOUSE_HOME set: that home's alone), else in `~/.lighthouse/run/address.json` (the
platform writes it as it starts, and takes it away as it stops) -- with no Origin (one with an Origin, a page's, is
refused) and a Host naming the platform. The socket carries the protocol's messages as a panel's does: a text frame
each, its bytes the next frame, binary. The app speaks first, its hello carrying, beside `protocol`, `app` and
`library`:

| Key | What |
|---|---|
| `manifest` | its app.toml's data, read as the installer reads one (its rules, its version); its `name` the hello's `app`. Its `[backend]` may be left out: the app is its own backend, which nothing runs |
| `group` | the group its instance is in (none: `[start] group`, where `lighthouse claude` starts) |
| `folder` | the folder its instance is on, for an app opened per folder |
| `place` | the folder of the list its window is filed in as it first opens (a path, `Feeds/News`; made if new) -- after that it stays where the user puts it |
| `window` | (1.8) it has a window of its own: `{pid, bundle?, url?}` -- its process, its macOS bundle id, a URL that opens it -- what the page brings forward when the user asks to see it (`show`) |
| `launch` | (1.8) how Lighthouse starts it while it isn't running: `{command, cwd?, env?}` -- kept, the last said |
| `instance` | the id of the instance it was given before, while that is open (an app of many instances finds it again) |

Lighthouse refuses, in its hello's `refused`, an app with no manifest, one that does not parse, one asking what only
Lighthouse's own apps may (a system capability, a `[panel] slot`), and one of an installed app's name. Else it answers as
to any app, then opens the app's instance as `apps.open` would -- the group's open one where there is one to be (one
per group, one per folder: the manifest's `instances`), else a new one, its `open` handler asked -- or the instance
`instance` names, still open. Lighthouse keeps the app's last manifest: while it is not connected its instances stay open,
its tools are still listed to agents, and a call to one answers that it isn't running. A newer connection of the same
app takes over, the older closed. The connection lost, the app's library connects again, saying its hello again, its
handlers kept; meanwhile its calls fail `gone` ("not connected"). The Apps page lists it (`apps.catalog`: `origin`
"connected", `running`), and uninstalling it forgets it (`apps.uninstall`: its windows close, its manifest and tools
go), refused while it runs -- it would connect again at once. It keeps its own time: its library runs its
[[schedules]] (lighthouse_app's clock.py, the platform's rules), connected or not, and the platform runs none of a connected
app's. A file it answers a request with (`Response.file_at`) goes as its bytes, not a path the platform reads. (1.8) The
user asking to see it (the system tier's `apps.show`) asks its `show` handler, at the link they followed; not running,
it is first started by its `launch` through the supervisor (LIGHTHOUSE_HOME and LIGHTHOUSE_URL set) and waited for. (1.9) Its
manifest's `[panel]` opens in the page as an installed app's does: an origin of its own (its port opened as it
connects), the kit, the blank page and the panel's socket the platform's, its `/api` its backend's -- and its panel's
own files asked of it (the `panel_file` handler, `{path}` -> `{status, headers, body}`), since the platform reads no
disk of a connected app's: each under its panel's folder alone (no `..`, no absolute path, no link out), the libraries
answering it from the folder beside its app.toml. Not running, its origin answers 503, saying so. A process an app runs
(the app's name in its environment, `LIGHTHOUSE_APP_PARENT`, which the libraries set) connects only as an app of its own --
an app.toml of its own, naming another app; with none, or its parent's, its `connect()` refuses (`not_started`) -- else
it would connect as its parent, and take its connection over; an installed app's name stays refused as any app's is.

## Errors

A failure says its kind, a word both sides know (`definition.json`'s `errors`):

| Kind | What | A panel's request answered |
|---|---|---|
| `refused` | not allowed: a capability the app did not ask for, an agent not its to message | 403 |
| `busy` | (1.2) a refusal that may pass later: an agent's terminal busy, a dialog open in it -- a `refused` to code written before | 409 |
| `not_found` | no such thing: an instance, a tool, a call the other side doesn't know | 404 |
| `gone` | the other side went away, or what was asked of ended | 502 |
| `invalid` | malformed: an argument missing or of the wrong type | 400 |

A kind not among these (a newer side's) is still an error carrying it. A request answered with a failure answers
`{"error": kind, "message"}` with its status.

## Frames

A request's answer that is a stream of items over one HTTP body (`Response.stream`, the panel kit's `lighthouse.stream`
where its connection does not carry it: below), its `Content-Type` the definition's `frames`:

    frame := head length (4 bytes) | data length (4 bytes; 0xFFFFFFFF: no data) | head | data

Lengths unsigned, big-endian; the head UTF-8 JSON, an object; data raw bytes (empty data is data, not none). A reader
takes the body however its bytes are cut; a head longer than 16 MiB is no frame.

## Links

`ag://<app>/<path>[?instance=<id>][#<part>]`: a page of Notes, a line of a file -- which an agent writes in a reply and
the user clicks to open there. `<app>` is an app's name; the path's segments %-encoded; `#<part>` decoded is the app's to
read; `?instance=` names the instance (none: the page picks one). With an instance named and no path
(`ag://<app>?instance=<id>`), the page shows that instance as it is, asking nothing of it. A text that is not of this
shape (another scheme, an app name not one) is no link to an app.

An app takes the paths of the forms its manifest's `[[links]]` lists: segments split by `/`, none empty, each a word
(letters, digits, `. _ ~ -`), a `<name>` (one segment), or a last `<name...>` (the rest of the path); a `<name>` once.
A path matches a form when each of its words is the form's and each value is there; the values are given decoded, and a
value empty or holding NUL is no match. `file/<path...>` is a file by its absolute path (its first `/` left out); the
form that says `paths = true` takes a file's path an agent writes with no app named. Building a link: each segment of
the path %-encoded (nothing kept), the part %-encoded, the instance after `?instance=`.

`ag://actors/<id>` is a link to an actor, not to an app (`actors` is no app's name): `<id>` its id or its first
characters, one segment of at least 8 of the word characters, no `?instance=`; a `#<part>` is read past.

`ag://platform/folder/<path>` is a link to a folder of the list, not to an app (`platform` is no app's name): `<path>`
the names of the folders from the list's top, each a segment, %-encoded; a name empty, or holding `/` or NUL, is no
folder, nor is a link with `?instance=`; a `#<part>` is read past. Building one: each name %-encoded (nothing kept).

## Schedules

An app's `[[schedules]]`: work its backend does on its own. `at` (times of day `HH:MM`, 24-hour) or `every` (`Ns`, `Nm`,
`Nh`, one minute at least, counted from midnight of each day it runs: `6h` is 00:00, 06:00, 12:00, 18:00); `days` (the
first three letters of a day's name, any case; none: every day); `timezone` (an IANA name; none: the computer's);
`catch_up` (default true: a run missed while Lighthouse was off or the computer asleep is run once on waking). A time a clock
change skips is the one after it; one it repeats, the first. The backend's `scheduled` handler gets the time the run was
due and answers when to try again (seconds), or nothing: done.

The platform runs an app's schedules while one of its instances is open, and ends its backend's process shortly after
the last one closes. The user may keep an app running when closed instead (Settings' Apps page, "When closed":
`apps.choose`'s `background`): closing its last window then leaves that instance open with no panel shown -- its
backend, its notifications and its schedules go on -- and it stays in the Dock, whose menu stops it (every instance
closed, its process ended) until it is next opened (`apps.background`).

## What agents are told: the context types

The event types any app may insert besides its own -- those ag's policies show agents already -- in ag's insert shape
(`{type, payload, id?, text}`): `context_stream` -- `payload` `stream`, `author`, `text` (each text, none empty) and
`timestamp` -- a message in an agent's conversation; and `environment_update` -- `subject` (text, not empty), `what`
(text), `source` (text, default `""`), `timestamp` -- something an agent opened changed. A `timestamp` missing is now; a
`text` missing is `"<author> in <stream>: <text>"`, or `"<subject>: <what>"` (`"<subject>"` when `what` is empty). An
event's `channel` makes it that agent's alone; none, every agent's of the group. Inserting either needs the capability
`context` (1.2).

(1.6) An executor (`[executor]`) may insert `file_touched` too, with `context`: what each of its calls read and changed,
in its caller's channel -- an agent that may use it, attached or not -- in the shape the harness's own tools' records
have (`{type, id: "file_touched:<call>:<how>:<path>", payload: {call, path, how, checked, named, detail}, properties:
{call_id}}`: apps/executor/executor/records.py's `touched`).

(1.10) A `context_stream` note in an agent's channel may say what it is (`payload` `said`: `{kind, fields, by_user?}`):
one of the messages of the app's own its manifest declares (`[[messages]]`, by `kind`) and that message's data, by name;
`by_user` true where its words are the user's own, which the app carries (else the app's own). Where the
note starts the next turn of an agent whose turn is over (an executor's note of a command's end), it is kept as the
app's message, not the user's -- a Sender of `from` "app", its `kind` and `fields` -- and Chat draws it by its kind's
`shape`: a notice, drawn as a message between agents is -- folded, `line` with each `{field}` filled as plain text
(never markdown or markup: a field cannot change how Chat draws); opened, the words the agent was given, and a link to
`open` (an ag:// link, its `{field}`s filled). A kind it does not declare, or none, is a notice of the words' first
line.

(1.11) `agents.send` may say the same of a message an app sends: `kind`, one of its `[[messages]]` kinds, and `fields`,
its data. The platform keeps it as the app's message whichever way it reaches the agent (typed, or queued for its
turn's end), `said` `{kind, fields, by_user}` -- `by_user` as the manifest declares it, never the caller's to say; a
kind the app does not declare is refused. A `[[messages]]` entry's `by_user` (default false) says its words are the
user's own, which the app carries: the message counts as the user's (a turn the user started). Two more shapes:
`yours`, the user's own words (its `words` field, else the words the agent was given) drawn as the user's message, with
`line` the source above them (`{field}`s filled; "": the app's label) and `open` its link back -- a yours message's
`by_user` must be true; `inline`, never drawn in the conversation: the app draws it where it belongs (Chat's own page
error, under the failed page).

(1.12) A `[[messages]]` entry's `wakes` (default false): a note of that kind -- a `context_stream` whose `said` names
it -- wakes its agent, as an executor's note of a command's end does. Where the agent's turn is over it is the message
that starts its next turn (kept as the app's message, never also as a note); at work, a note its next model call
carries, followed to that turn's end so one stored as its last call ran is sent then, once. Its other notes stay notes.
An app may message its agents only with the capability `message_agents`, so a manifest saying `wakes` without it is
refused (`messages[i].wakes`).

(1.16) What an app's own messages are to its agents' contexts. A `[[messages]]` entry's `shared` says what the group's
other agents are shown of a message of that kind -- in their requests made in parallel, the user's earlier requests and
the related tasks: `"line"`, a request the user made in the app (a question typed in its panel, a button asking for a
draft), shown as its `line`, filled from its fields -- with the words the user typed, its `words` field, whole beside
it where it carries them -- never the data the message carries; `"none"`, the app's own
work (sorting new mail, picking the day's papers, a daily brief), never shown. Its `kept`, `"line"`: once the turn the
message started is over, its agent's own history keeps its line (and the user's own `words`, whole) and the agent's
answer, not the rest of its words and the work done on them -- for messages each turn of which stands alone, the app keeping what it needs. The platform stamps both, with
the line filled, onto the record of the message's delivery (the Sender's `shared`, `kept` and `line`), whichever way
it reaches the agent (agents.send's `kind`, a note that wakes it). Neither given: as before 1.16. A message carrying
the user's own words (`by_user`) takes neither: its manifest is refused at `messages[i].shared` or `.kept`.

## The manifest

`app.toml`, its format `manifest.schema.json`: its tables and keys, their types, enums and defaults; a key not
there is refused, not read past. An implementation reads it as the schema says, applies its defaults, and refuses it
saying where (`<file>: <key>: <why>`, the key as `tools[0].name`), by the schema's checks and these rules besides, which
no schema says:

- (1.11) A manifest whose `lighthouse` asks a protocol this one can't run -- a newer minor, another major -- is refused as
  that before anything else of it is read, in the words the user is shown ("Notes needs Lighthouse's app protocol 1.12,
  and this Lighthouse speaks 1.11: update Lighthouse to run it."): a key or a value only that protocol knows is never what an
  update of the app is refused for.

- An event type's name is `<the app's name>.<what>`; a tool's name as agents see it, `<app>_<tool>`, is 64 characters at
  most.
- Names given twice are refused: tools, event types, an event's properties, pollers, link forms, schedules, settings.
- A tool its backend answers (`handled_by = "backend"`, the default) needs a `[backend]`; one its panel answers, a
  `[panel]`.
- (1.13) A tool with no response (`respond = false`) is answered by no app: the platform checks a call's arguments
  against its `input_schema` -- `type`, `enum`, `const`, `required`, `properties`, `additionalProperties` false,
  `items`, `minLength`, `maxLength`, `pattern`, `minimum`, `maximum`; any other keyword passed over -- and answers its
  `reply` (default `"Done."`) itself, or, the arguments not what the schema says, an error naming where. The app learns
  of each call from the caller's records, as any tool call is recorded. It needs no `[backend]` or `[panel]`, and is
  listed with no `instance` argument; a `reply` on a tool that does respond is refused (`tools[i].reply`).
- `asked.pattern` is a regular expression; a link form's `<name>` comes once; `every` is one minute at least;
  `timezone` names a zone; `replaces` never names the app itself; a setting's `default` is one its type takes (a
  choice's, one of its `choices`).
- Read from its folder: the files it names -- `panel.entry`, `mark`, `instructions_file`, `tools_file`, a poller's
  `file` -- are in the folder (a path never leaves it) and exist; `instructions_file`'s text is its instructions;
  `tools_file`'s tools (a JSON list of `[[tools]]` tables) follow those listed.
- Defaults that depend on another key: `label` its name; `on_task` `"join"` for access `"task"`, `"no"` for `"group"`
  and `"all"` -- an app in no task, which `"join"` is refused for;
  the older keys `offer` (`always`: access `group`; `attached`: `task`) and `agent.start` (`agent.offered`) read as the
  new ones; a setting's `default`: `""`, false, or a choice's first.
- (1.27) `remote_links` controls links clicked in an agent conversation when the agent runs on another Lighthouse.
  Since 2026-12-16 it applies only to links Lighthouse makes there (a web page's link clicked in the agent's pane):
  an `ag://` link the agent wrote opens only the instance it names, or a new one on the machine it names
  (`?new=1&machine=<machine>`), whatever the app declares.
  `"agent-first"` prefers the agent's Lighthouse and falls back to the reader's for links without an instance.
  A link naming an instance opens that instance or reports that it is closed or unreachable.
  `"local-new"` requires `instances = "many"` and opens a new instance owned by
  the reader's Lighthouse. Browser starts without a working directory. A Files link roots the pane at the linked
  file's parent or the linked folder, on the named or inferred file machine. The reader's Lighthouse must have
  a machine connection to read remote files this way. With the field omitted, the normal remote-link rules apply,
  including machine routing for file paths. The field has no effect on links from local agents or app panels.
  An app declaring the field should require protocol 1.27 so older versions show the update message.
- `lighthouse`, the protocol version it needs: a Lighthouse of another major, or of an older minor, can't run it (refused at
  install, found broken), saying which.
- `chat`, `home`, `organize`, `regroup`, `layout`, `config`, `manage_apps`, `notifications`, `coordinate`,
  `contributions` -- the system tier's: only a first party app may ask one (installing refuses any other); so with a `[panel] slot` of the
  screen's own (1.4: anything but `panel`) -- among them `agent`, every agent's pane: a panel for each, bound to no
  instance, its agent told by the page (`ui.pane`), which one app has.
- (1.13) Access `"all"`: an app for every agent, whatever its group or task -- its tools offered to, and its
  instructions told to, every agent (Chat: how it shows an agent's replies, and `chat_say`). Only a first party app may
  be one: installing refuses any other. (1.14) It has ONE instance, the home's own (in no group), which every call of
  its tools goes to -- so a tool of its may take `instance` as an argument of its own (the lighthouse app's `apps_call`:
  the instance of the app it calls); any other app's tool may not (a rule, no longer the schema's).
- (1.14) `exact_tool_names = true`: agents see each of its tools by its name as written, not `<app>_<name>` -- the
  platform's own tools as an app's (the lighthouse app: `apps_list`, `platform_ls`, `actors_save`), whose names agents
  already call. Only a first party app may: installing refuses any other, and the platform finds broken, saying which
  name, one a name of whose is one of the platform's own tools (`lighthouse_exec`), another app's tool's as
  agents see it, another such app's, or starts with another app's name and `_`. A name as written is 64 characters at
  most.
- (1.15) A tool's `waits`: the name of its number argument saying how many seconds it may wait (the lighthouse app's
  `actors_wait`). The platform bounds one call at 600 s (the agent calls again to wait on), gives the call that long,
  and, as it stops, answers it cut short rather than cutting it off. Only a first party app may: installing refuses any
  other. It names a `number` or `integer` argument of the tool's own; a tool with no response waits for nothing.
- (1.17) `[[agents]]`: the agents the app has (DESIGN.md, step 44) -- one made for each entry as an instance of it
  opens, wherever it is opened from (the page, an agent's call that opens one, a start with an agent of its own), named
  as the entry says (`name`: `{app}`, its label; `{folder}`, the instance's folder's name), in the instance's group and
  at its folder (the home folder for an instance with none), the instance's own agent -- started once something
  messages it (its app, the user) -- and gone with the instance: forgotten if never messaged, else closed. No one else
  adds an agent to it. In the manifest's
  JSON only where it has any. `[agent]` (an agent it may be opened with, at the user's choice) is as it was.
  (1.18) agents.list says which are the instance's own: each row's `own` is true for an agent its app made for it (one
  of its `[[agents]]`, or one `agents.start` started attached) and false for any other it lists -- an app finds its own
  by `own`, never by a name the user may change. A Lighthouse before 1.18 says no `own`.
  (1.19) `agents.close` closes one of the instance's own agents, as the list's × closes one -- its process ended, a
  turn it is in cut off, its conversation kept (one never messaged forgotten) -- and refuses any other: an app closes
  what it made, nothing the user or another app did. With it an app runs a job on an agent of its own: start it, wait
  for its turn to end, close it (the libraries' `agents.job`).
- (1.4) Contributions: commands, badges and status items each named once; a `[[menus]]` entry's `command`, and a status
  item's, one of its `[[commands]]`, a command offered at one point once; a `when` that is one ("Contributions" below),
  testing only facts its point has; `[[commands]]` need a `[backend]` (the handler runs there).
- (1.5) `[context_source]`: its `entry` a module of the app's folder; `outputs` need the capability `context`, `texts`
  the capability `transcript`, each of `watches` a type its `reads` names.
- (1.6) `[executor]`, a table of no keys: the app's role as an executor, serving agents' machine tools (DESIGN.md, step
  23). Its tools are offered to no agent by name -- the harnesses' translations call them, the platform sending each to
  the executor of the agent's task, else the agent's own -- and it may insert `file_touched`. The capabilities
  `processes`, `machines` and `agent_files` (1.6) are in the manifest's JSON only where asked.

## Context sources

(1.5) An app's `[context_source]` is a part the agent layer runs, not the platform: a process of its own
(`lighthouse_app.context_source`: a `ContextSource` subclass, `run`), asked before each model call of a group it is on that
has a conversation (`before_call(call)`: the group, the agent, its conversation, its folder, `since` its answer for it
was last stored, and with `texts` what the conversation's raw part says that is new since then -- all of it, `reset`,
the first time and whenever the part was rebuilt), and handed the types it `watches` as they are stored
(`watched(events)`). What it answers is stored before the call's context is built: events of the types it `outputs`,
the group's (none names an agent) unless one does. Its calls are waited for together 200 ms at most: one late is asked
without waiting until it answers in time again, its answer stored for the next call; one failing is skipped; three
crashes in a minute turn it off. Up its host's connection it may insert events (`lighthouse.events.insert`, checked as the
answers are) and read the watched types (`lighthouse.events.query`). Its wire is its own (the module's doc): a Unix
socket it serves, lines of JSON, each connection's first request a `hello` with the token its host gave it. Only first
party apps' sources run for now (another's waits for the Apps page to grant what it asks).

## Contributions

(1.4) What an app adds to the shared screen without a panel, declared in its manifest and drawn by whoever owns the
place -- as VS Code's `contributes`:

- `[[commands]]`: `name`, `title` (what the user reads), `icon`, `palette` (default true: listed in the command
  palette). Run in the app's own process by its backend's `command` handler (`lighthouse.commands.handle(name, fn)`),
  given only what the user picked it on, `target`; the click is the user's consent. Its answer is its own; one that
  names a place in its own app -- `{"link": "ag://<app>/<path>"}` -- is opened there by whoever drew the menu, as a
  click on that link opens it (a picker in the app's panel, on what the command was picked on).
- `[[menus]]`: one of its commands offered `on` a contribution point that has a menu, where `when` holds.
- `[[badges]]`: `name`, `title`, `icon`: a mark on actors' rows, its value set by `badges.set(badge, channel, {value,
  tip})` -- 16 characters at most; none: taken off -- on an agent attached to the instance, or, the app asking
  `actors`, any agent of the instance's group: a badge says only what the app may reach. Kept until set again, or the
  instance closes.
- `[[status]]`: `name`, `title`, `icon`, `command`: an item of the top bar, shown once `status.set(item, {text, tip})`
  gives it text (40 characters at most), its command run when pressed. The app's own, not an instance's.

A contribution only adds: it never changes, hides or restyles another's; no app draws into another app's panel; and
apps define no contribution points of their own. Each is shown to the user before the app is installed (the manifest's
`added()`, in their words).

**The points** are Lighthouse's, fixed (`contributions.json`): each with who draws it, what a command picked there is
given -- `{point, ...}`, of that point's shape, nothing else -- and the facts a `when` there may test.

| Point | Drawn by | Target | Facts |
|---|---|---|---|
| `actor.row` | the Sidebar (the page's list until it is an app) | `channel`, `group` | `status`, `harness`, `coordinator`, `attached` |
| `actor.pane` | Chat | `channel`, `group` | as `actor.row` |
| `task` | the Sidebar | `group`, `task` (its item, `t<n>`), `actors` (their channels) | `actors`, `apps` (how many) |
| `tab` | the compositor | `tab`, `actors` ([{channel, group}]), `panels` ([{app, instance, group}]) | `actors`, `panels` (how many) |
| `panel` | the compositor: a panel's frame | `app`, `instance`, `group` | `app`, `own` |
| `notice` | Notifications | `app`, `instance`, `notice` | `app`, `own` |
| `palette` | the compositor: every command whose `palette` is true | nothing | none |
| `status` | the compositor: the top bar | `item` | none |

`status`'s facts are the list's words: `idle`, `running`, `asking`, `error`, `building`, `background`, `finished`,
`closed`, `starting`; `attached`, the actor is attached to an instance of the contributing app; `own`, the panel (or
notice) is the contributing app's.

**A `when`** is a small expression of the point's facts:

    when   := either ("||" either)*
    either := one ("&&" one)*
    one    := "!" one | "(" when ")" | fact [op value]
    op     := "==" | "!=" | "<" | "<=" | ">" | ">="
    value  := 'text' | "text" | a number | true | false

A fact is lowercase letters, digits and `_`; alone, it holds when it is true, a number not 0, or text not empty. `==`
and `!=` compare JSON values (a boolean equals only a boolean; a fact not given equals nothing, so `!=` holds of it);
`<` and the rest compare numbers, and are false where either side is none. `""` holds always.

**Drawing them** is the system tier's (capability `contributions`, a first party app's): `contributions.watch` streams
what every app found contributes -- its commands, menus, badges with their values, status items with their text --
anew as it changes; `commands.run(app, command, target)` runs one the user picked, refused unless the app offers that
command there (in the palette, a `[[menus]]` entry at that point, or its status item) and `target` is of the point's
shape.

**Icons** a contribution may name, Lighthouse's (frontend/packages/ui's contribution-icons.ts): `bell`, `check`,
`clock`, `copy`, `eye`, `file`, `flag`, `folder`, `link`, `list`, `play`, `refresh`, `search`, `send`, `sparkle`, `star`,
`tag`, `trash`, `warning`, `zap`. One the page has not got is drawn as none.

## Slots and dragging

(1.4) **A slot**: `[panel] slot` says where an app's panel draws -- `panel` (the default: a panel of a task, as any
app's), or one of the screen's own places, each a first party app's alone: `side` (a column at the left of the screen), `corner`
(the bottom right corner, as tall as `ui.compact_height` asks; 0: hidden) and `new_tab` (a new tab's page), each one
app's (the second found is broken); and `overlay` (over the whole screen while it is open, any number of apps, one shown
at a time: opened from the command palette or by the page, closed by Esc or `ui.close`). A slot's app has one
instance, the home's own (in no group: `apps.open` with `group` "", which only a first party app has; a home with no
group has it too), opened by the compositor.

**Dragging** between apps and the page: a panel starts a drag with `ui.drag(item, x, y)` while a press is held (its
pointerdown, or a move after it), `item` what is dragged (`{kind, label?, ...}`: `actor` {channel, group?} -- (1.25)
`agent` for `channel`, or both alike, handed on both --, `file` {path}, `link` {href}, `text` {text}, or the app's own
`<app>.<what>`). The page draws its label under the pointer --
the panel's kit forwards the pointer while the press lasts -- and, where it is let go, gives it: to a panel that takes
drops (its `drop` handler, `lighthouse.ui.onDrop(fn)`: fn(item, x, y) -> whether it took it, x and y in its own
coordinates), or to the page itself -- an actor shown, as a click on its row shows it, a link or a file opened as a click
on it would. The page's own drags (an actor's row of the list) reach a panel's `drop` the same way. Its answer says
where it went: `{dropped: true, on: "page" | <app>}`, or `{dropped: false}`. A drag of the panel's own -- a bar, a row
picked up -- follows its press with the kit's `lighthouse.ui.followPress(el, ev, {move, end})`, which ends it once however
the press ends: its release, or none heard (a cancel, the pointer's capture lost, the frame's window losing the keys, a
move with no button held, or let go over a native page of the desktop app, as the page tells the panel); ui.drag's
press is followed so.

## Capabilities

What an app may ask beyond its own events, tools and panel (`capabilities.json`: each in the words the user is shown
before granting it). Every call of the `lighthouse` object is checked by one function, whichever way it came -- a backend's
over its connection, a panel's over its WebSocket or the page -- with what the caller knows: the app's manifest, whether
it is first party, the side the call came from, and the agents attached to the instance it is bound to. In order:

1. **No such call** in either tier: `not_found`.
2. **The tier**: the system tier's definition for a first party app asking that call's system capability, else the
   public one. A system call alone, not that app's to make: `refused`.
3. **The side**: a panel's call from the backend, or a backend's from the panel: `refused`.
4. **The arguments**: each required one given (`null` is not given), none the call doesn't take (the binding's
   `instance` aside), each of its type (an integer is a number; `true` is no integer): `invalid`. A public call named
   as a system one, given the system one's own arguments by an app that may not make it: `refused`, not `invalid`.
5. **The system tier's**: allowed -- any agent of the home.
6. **The rules**, by the call, of the public tier:
   - `agents.send`, `answer`, `interrupt`: to an agent attached to the instance, `message_agents` or
     `message_group_agents`; to any other (`"gatherer"`, its group's coordinator, among them), `message_group_agents`.
   - `agents.start`: `message_agents`; with `attach = false`, `message_group_agents`.
   - `agents.list`, `agents.states` with `all`: `group_agents`. `agents.state` of an agent not attached:
     `group_agents`.
   - `agents.transcript`: of an agent attached, and `transcript`.
   - (1.19) `agents.close`: of an agent attached, and `message_agents`; the platform then closes only the instance's
     own (agents.list's `own`), refusing any other.
   - `events.read`, `events.subscribe`: each type its own (`<app>.*`), a context type, one of the host's records of it
     (`app_opened`, `app_call`, ...), or one `reads` names.
   - `events.insert`: each event an object whose type is one of its declared `[[events]]` or a context type -- or, an
     executor's (1.6), `file_touched`; a context type, or `file_touched`, needs `context`.
   - (1.32) `apps.use`, `apps.call`: `app` one that `uses` names, never the app itself.
7. **The call's own capability** (the definition's `capability`): the manifest asks it, or `refused`.

**(1.24) Names now.** `group_agents` and `message_group_agents` are the capabilities `actors` and `message_actors`
(capabilities.json's `names`): a manifest gives either name -- both only with the same value, else it is refused at the
name now -- and it is one capability, asked, granted and refused alike, so an update that only renames one asks
nothing new. Inside, and in the definition's `capability`, each keeps the key it has had.

**(1.25) An answer names the agent `agent`.** What the platform hands an app that names an agent names it `agent`
beside `channel`, the same id: agents.list's rows, agents.states' items, agents.send's answer, events.read's and
events.subscribe's events (`agent`: the agent the event is of, its properties' `channel`, which stay as stored; null
for none), ui.actors' agents, ui.selection, docs.listing's and docs.writers' writers, a tool's and a guard's `caller`,
attached and detached, an agent's ui.drag and drop item. What an app hands back -- edits.check's `caller`, a ui.drag
item of kind `actor` -- may name it either way, both only alike. The system tier's answers are as they were.

**(1.14) Acting for an agent: `coordinate`.** A tool call reaches its app with the caller's `call`: an id the
platform keeps only while the call is answered. The system capability `coordinate`'s calls -- `agents.told`,
`access.usable`, `tools.call_as`, `tree.ls`, `actors.list_op` -- each name that id, and act for the agent whose call it
is: never for one the app names, never with an id of another app's call, never once the call is answered (`refused`).
`tools.call_as` routes and checks the tool as the agent's own, and refuses `lighthouse_exec` and the asking app's own
tools. What the agent may use, reach and file stays the platform's to decide; the app says it in its tools' words.

**(1.15) Coordinating for an agent, and grants.** `actors.call_as` makes one of the agent calls send, new, close, wait,
list, show, who, coordinators or apps -- no other -- as the agent whose call it answers. What lets the app act for an
agent once that call is over (a watch told, a subagent closed once it has answered) is a GRANT: minted while the asking
call is answered (`grants.mint`; a new subagent's with `actors.call_as`'s `new`) -- or, once, by the handover of a watch
the agent layer kept (`grants.handover`) -- and kept as the platform's record, its token hashed. A grant is presented by
the app it was minted for alone, for its act, target and asker alone, and used once (`watches.tell`,
`subagents.close`: claimed, the act done, used; given back where the act cannot be done now); it is revoked by its
asker (`grants.revoke`), by a discard of its asker or target, and, a subagent's, once the user touched it. When a watch
or a subagent is due is the agent layer's to say (`watches.look`, `subagents.look`), and what a watcher is told.

**(1.32) An app using another: `uses`.** An app's backend may use other apps of its group as an agent of the group
may -- the Twitter app reading the user's timeline in a Browser, with no agent between them -- each one its manifest
names in `[capabilities] uses` (app names; the user is shown them before installing it). `apps.use(app, kept?)` gives
an instance of it: `kept`, the id of one it was given before, while that is open in the app's group, else one opened
there at the instance's folder, as an agent's apps_open opens one. `apps.call(app, target, tool, args?)` calls its tool
on `target`, an instance of it in the group, and answers what the tool does, an error result as an agent reads one.
The app called is told a caller with no agent, `app` and `app_instance` the calling app's, and applies its own rules to
it as to an agent's call (a Browser asks the user about a site, shows each action and is stopped by Esc). The platform
refuses Lighthouse's own apps and executors (agents use those: Lighthouse's own app's tools start agents and move
groups), an instance of another group, an app `uses` doesn't name, and a call from an instance no longer open (its
group is the one the platform holds it in now). An app's call is never carried to another Lighthouse instance of the
server: an instance another one runs is refused, and a carried call naming an app is refused by its owner, which has
no record of the app's instance to check it by.

**First party**: an app read from a folder of its own directly in the folder where Lighthouse keeps the apps it ships (the
repository's `apps/`; the installer's `finding.SHIPPED`), or, for tests, in a folder `LIGHTHOUSE_FIRST_PARTY_APPS` names.

**A file served** (a request answered with `Response.file_at`): a regular file under the app's data folder, the
instance's folder or the app's own -- or, a `root` named and the app asking `docs`, under that root -- by its absolute
path, its links followed: else `refused` (`not_found`: nothing there).

## The test vectors

The bar any implementation of the interface must pass -- this Python's, and a server written in another language:

| Vectors | Cases |
|---|---|
| `vectors/capabilities.json` | each a manifest (app.toml's data), first party or not, a side, the agents attached, a call and its arguments -> `allowed`, or the kind of error (`refused`, `invalid`, `not_found`); and installs refused for a system capability |
| `vectors/manifest.json` | each an app.toml -> `accepted`, what it says with its defaults applied (as the server lists it), or `refused` at a key, `by` the schema alone or by a rule (which the schema lets pass) |
| `vectors/wire.json` | messages as they go (`line`, `blob`) and are read back; frames, alone and in one stream; links read, matched and built, and forms refused; whether two versions work together |
| `vectors/contributions.json` | (1.4) a menu's `when` at a point and the point's facts -> whether it holds, or `refused`; a target at a point -> as its handler is given it, or `invalid` |
| `vectors/schedules.json` | a schedule and a time (each in a time zone named) -> when it was last due and when it is next, clock changes among them, and what it says for the user |

Bytes in a vector are written `{"$base64": "..."}`. `tests/test_interface.py` runs them against this Python; the
protocol's core in TypeScript (`frontend/packages/protocol`) runs the wire's (`src/vectors.test.ts`), the
capabilities' (`src/capabilities.test.ts`: its own check, `capabilities.ts`, which the panel kit's fake Lighthouse checks
each call by), and -- its readers of the manifest, links, schedules and contributions, which the TypeScript platform
reads apps with (DESIGN.md, "Step 15", 15.2) -- the manifest's (`src/manifest.test.ts`), the links' (`src/links.test.ts`),
the schedules' (`src/schedules.test.ts`) and the contributions' (`src/contributions.test.ts`, `src/when.test.ts`); and
the page's links (`frontend/compositor/src/features/apps/links.test.ts`) the links'. A case is added where an implementation's
behaviour is decided, and never changed but with the rule it pins.
