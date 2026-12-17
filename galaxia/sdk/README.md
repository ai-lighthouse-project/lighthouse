# Writing a Lighthouse app

An app is a folder with three parts: a manifest (`app.toml`), a backend that runs as a program of its own, and a panel
(a web page the platform shows beside an agent's conversation). The backend talks to Lighthouse through `galaxia_app`
over its stdin and stdout. The panel talks to it through the panel kit over a WebSocket on the app's own port. Both
use the same `galaxia` object (protocol 1.4), defined once, as data, by the interface: the contract as data
(`galaxia/platform/protocols/`, its README the specification -- the definition, the wire, the manifest's format, the
capability rules -- and its test vectors), read in Python by `galaxia_interface` (beside `galaxia_app`, here in
`galaxia/sdk/`). `galaxia_app` is built on it, and an app imports only `galaxia_app`: what moved to the interface
(`galaxia_app.manifest`, `.protocol`, `.links`, `.errors`, ...) is importable here too. The two are the Python SDK,
installable alone: `pip install galaxia/sdk` (from a checkout of Lighthouse), or with Lighthouse itself.

The example throughout is Notepad, Lighthouse's test app (`tests/apps/notepad/`): a notepad the user and their agents
share. Copy its layout to start an app.

**A backend in TypeScript** is written the same way with `@galaxia/app` (`frontend/packages/app/`, its README the guide,
following this one's examples): `connect()`, the same object typed from the definition, the same handlers, a
`FakeGalaxia` for its tests, run as one built file on Node (`command = ["node", "dist/backend.mjs"]`). Its test app is
Memo (`tests/apps/memo/`), Notepad's backend ported. What follows is the Python SDK's.

```
notepad/
  app.toml                the manifest
  pyproject.toml          the backend as a Python package: its name, its dependencies
  notepad/__init__.py
  notepad/backend.py      the backend: setup(galaxia), and the program that runs it
  panel/index.html        the panel
  tests/test_notepad.py   its unit tests (FakeGalaxia)
  e2e/                    its browser tests, with package.json, playwright.config.ts, tsconfig.json (see "Testing")
```

## The manifest

```toml
name = "notepad"                  # lower case, digits, _: its tools are notepad_<tool>, its events notepad.<what>
label = "Notepad"
version = "1"
description = "a notepad you and your agents share"
instances = "per-folder"          # one | per-folder | per-checkout | per-repository | many
access = "task"                   # "task": each instance its own, with its own agents if it has any; "group": one the
                                  # group shares. Every agent of the group may use either (step 44)
galaxia = "1.3"                   # the protocol version it needs: refused by an older Lighthouse, saying why
instructions = """What its agents are told: Notepad is a notepad the user sees beside your conversation..."""

[backend]
command = ["python", "-m", "notepad.backend"]    # run in the app's folder; "python" is its environment's

[panel]
entry = "panel/index.html"
compact = true                    # (1.3) minimized, it draws a small form of its own ("Minimized", below)
popups = ["notes"]                # (1.3) the popups its panel opens ("Popups", below)

[[tools]]                         # what agents call: notepad_add
name = "add"
description = "Keep a note in the user's notepad."
input_schema = { type = "object", properties = { text = { type = "string" } }, required = ["text"] }

[[tools]]
name = "picked"                   # answered by its panel, not its backend
description = "The note the user has picked in the notepad, if any."
handled_by = "panel"

[[events]]                        # its own event type in the group's log
name = "notepad.added"
properties = ["by"]

[[handles]]                       # an intent it takes: a Markdown file asked for opens here
intent = "open-file"
types = ["text/markdown"]

[[links]]                         # ag://notepad/note/3: a link an agent writes, which opens the panel there
form = "note/<n>"
about = "A note: its number, the first 1."

[[settings]]                      # what the user sets for it on the Apps page
name = "remind_after"
label = "Remind me after"
type = "choice"                   # string | path | boolean | choice (with `choices`)
choices = ["5", "30", "60"]
default = "5"
description = "Seconds before its Remind me button rings."

[[settings]]
name = "tell_agents"
label = "Tell agents what I add"
type = "boolean"
default = true

[capabilities]
notify = true                     # notifications to the user
context = true                    # what it says put in its agents' context
```

More keys, as other apps use them (`tests/apps/scribe/` and `tests/apps/shelf/` show each):

- (1.17) `[[agents]]`, each with a `name` (`{app}`: its label; `{folder}`: the instance's folder's name): the agents the
  app has. The platform makes one for each entry as an instance opens -- named, in the instance's group, attached to it
  -- and starts it once something messages it (the app, the user); closing the instance closes them (one never
  messaged is forgotten). No one else adds an agent to an app or takes one from it ("An app's own agents", below).
- `[agent] offered = true`: an agent the user may open the app with, at their choice. The menu lists it as
  "Notepad…", and `lighthouse agents new --notepad` starts one.
- `mark = "mark.svg"`: its icon, shown on that agent's avatar.
- `[[schedules]]`: work its backend does on its own, at set times.
- `replaces = ["old"]`: it takes over the instances of an app gone.
- `folded = "..."`: what the merge of two groups says it does with the merged group's instance.
- A setting's `from_config = "<section>.<key>"`: a key of the home's `config.toml` whose value it takes the first time,
  when the user never set one, so an app moving a setting out of `config.toml` keeps the user's value.

## The backend

The backend is a plain program. It connects, registers what it answers on the `galaxia` object, and runs:

```python
import os

from galaxia_app import connect


def setup(galaxia):                                 # a test calls it with FakeGalaxia's object
    @galaxia.instances.on_open                      # a new instance: its title
    def opened(here, args):
        return {"title": os.path.basename(here.instance.folder or "") or "Notepad"}

    @galaxia.tools.handle("add")                    # here = galaxia.at(the instance the call is on)
    def add(here, args, caller):
        here.events.insert([{"type": "notepad.added", "payload": {"text": args["text"]},
                             "properties": {"by": caller.agent or "user"}}])
        here.panels.tell({"said": "kept"})          # to every open panel of the instance
        return "kept"                               # text, JSON, a ToolResult, or ToolResult.error(...)

    @galaxia.agents.on_attached
    def attached(here, agent):
        here.agents.tell("The notepad holds: ...", agent=agent)        # into that agent's context

    @galaxia.requests.get("count")                  # its panel's galaxia.request("count")
    def count(here, query):
        return {"notes": len(here.events.read(["notepad.added"]))}


if __name__ == "__main__":
    galaxia = connect()                             # the hello; every later connect() gives the same object
    setup(galaxia)
    galaxia.run()                                   # served until the platform closes the connection
    # what follows run() is the program's cleanup
```

The manifest's command, `python -m notepad.backend`, runs it in the app's folder. The platform starts it when it is
first needed and restarts it if it dies. A handler's call that arrives before `galaxia.run()` waits for it, so
everything `setup` registers is there first. Each handler runs in a thread of its own, and every call is safe from any
thread. What the app keeps, `setup` keeps (Notepad's open panels, its settings), in its closure or wherever it likes.
A backend the platform holds through a supervisor (step 23) may be attached again mid-session, after a dropped stream
to it: the library takes the platform's reattach hello itself (the interface's README, "The wire") -- each call
waiting raises `Gone`, each stream ends, and the app's handlers and state go on as they were; its first hello says it
takes one (`"reattach": true`).

Its stdout belongs to the protocol. Import `galaxia_app` before anything that prints: in a process the platform
started, the import takes stdin and stdout for the protocol, so any later `print` (yours, a library's, a child
process's) goes to its log, `<home>/apps/notepad/log`. Its child processes inherit neither the connection nor the
platform's mark: a child that imports `galaxia_app` is not an app, and its `connect()` raises `GalaxiaError` (kind
`not_started`). Test an app with `FakeGalaxia`.

**An app Lighthouse did not start** (1.7). The same program, run by you -- a desktop app, a script, a program on another
machine -- connects to the Lighthouse it finds and runs as it would inside it: agents get its tools, its instance opens in
the platform, it messages agents.

```python
galaxia = connect()                     # its app.toml from the folder it runs in; the Lighthouse of ~/.lighthouse
galaxia = connect(url="http://127.0.0.1:4200", manifest="path/to/app.toml", group="research")
```

It finds Lighthouse at `url`, else `GALAXIA_URL`, else in the home's `run/address.json` (`$GALAXIA_HOME`, else
`~/.lighthouse`), and says who it is with its manifest (`manifest`: a dict, an app.toml or its folder; else
`GALAXIA_MANIFEST`, else `./app.toml`; reading TOML needs Python 3.11). Its `[backend]` may be left out: it is its own.
Its instance opens in `group` (else GALAXIA_GROUP, else the group `lighthouse claude` starts in), on `folder` for an app
opened per folder, its window filed in the folder of the list `place` names (else GALAXIA_PLACE) as it first opens. Its
`[[schedules]]` run on its own clock (`galaxia_app.clock`), connected or not, its state in its data folder; a file it
answers with (`Response.file_at`) is sent as its bytes. (1.8) An app with a window of its own says so
(`connect(window=True)`, or `{bundle, url}`) and brings it forward when asked (`@galaxia.instances.on_show`, given the
link the user followed); `connect(launch=True)` lets Lighthouse start it again as it was started, the user asking to see it
while it isn't running. (1.9) Its manifest's `[panel]` opens in Lighthouse's page as an installed app's does: the library
answers the platform's `panel_file` with the files of its panel's folder (the `[panel] entry`'s, beside its app.toml;
none outside it), and its panel uses the kit, `galaxia.request` and its routes as any panel does.
With no Lighthouse running, or its connection lost, it goes on: its calls raise `Gone` ("not connected"), `galaxia.connected`
says so, and it connects again by itself, its handlers and its followers kept. `galaxia.run()` returns once you call
`galaxia.close()` (or Lighthouse refuses it). Lighthouse keeps its manifest, so while it isn't running its tools still list
for agents and answer that it isn't running. An installed app's name is refused: uninstall it, or name yours otherwise.

**Calls.** `galaxia.at(instance)` (`here`) has every call of the definition for that instance, named
`<part>.<what>`, with their parameters in order. Each part is a class in `galaxia_app/calls.py`, generated from the
definition, so an editor shows each call's parameters, types and doc:

| Part | Calls |
|---|---|
| `agents` | `attached`, `list`, `attach`, `detach` (step 44: answered, nothing recorded), `state`, `states` (a stream), `send`, `answer`, `interrupt`, `transcript`, `start`, `harnesses`; and `tell` (below) |
| `events` | `read`, `subscribe` (a stream; `agent=`: one agent's), `insert`; and `on` (below) |
| `tools` | `call` |
| `notices` | `send`, `clear` |
| `docs` | the files shared live, edited by the user, the agents and the app together (capability `docs`) |
| `panels` | `tell`, `count` |
| `instances` | `close` (1.3): the app ends the instance itself, as the user closes one (a shell that exited) |
| `settings` | `get` |

**An agent, by `agent`.** A call of one agent takes it as `agent` (`here.agents.send(agent, text)`, `events.read(types,
agent=...)`), and a tool's `caller.agent` says which called. `channel`, its name before, is still taken -- `channel=`
in Python, `{ channel }` in an options object -- as the same argument, as it was. `agent` given by name must be an
agent's id, a non-empty string, and `channel` given with it the same: anything else is refused (`TypeError`) before
anything is sent -- an empty `agent` is never "every attached agent". (1.25) An answer names an agent `agent` too,
beside its `channel`, the same id: `agents.list`'s rows, `agents.states`' items, `agents.send`'s answer, an event's
(the agent it is of), `ui.actors`' agents, `ui.selection`, the writers of `docs.listing` and `docs.writers`, a dragged
agent's item, and what the handlers are given (a tool's or a guard's caller, `on_attached`); a platform before 1.25
says `channel` alone, so an app that runs on one reads `r.get("agent") or r["channel"]`. `job` says both. The manifest's capabilities `group_agents`
and `message_group_agents` (1.24) are `actors` and `message_actors`, still read: the same capability, asked, granted
and refused alike.

The unbound `galaxia` has what belongs to the app as a whole: `instances.list()`, `data.folder()` (its own folder,
`<home>/apps/<name>/data`), `data.home()` (the home's folder: a home copied elsewhere is another), `settings.get()`,
`events.on(...)`, `galaxia.app` and `galaxia.label`, and `galaxia.has("<call>")` (whether this platform serves a
call). An instance's call asked of it raises `Invalid`, saying to use `galaxia.at(instance)` first.

A refusal raises `Refused`, `NotFound`, `Invalid` or `Gone`, each a `GalaxiaError` with a `kind`. `Busy` is a `Refused`
that may pass later: a message to an agent whose terminal is busy or has a dialog open. Retry those, and not the others:

```python
try:
    here.agents.send(agent, text)
except Busy:
    later(agent, text)
```

**Handlers.** Each registration is a decorator, and also a plain call (`galaxia.tools.handle("add", fn)`):

| Registration | Called as |
|---|---|
| `@galaxia.tools.handle(name)` | `fn(here, args, caller)` -> a ToolResult, text or JSON. `caller.agent` is the agent's; None for the user, from the panel, `caller.panel` its id. `caller.cancelled` (a `threading.Event`) is set once the platform cancels the call -- its agent's harness stopped waiting for it -- so a tool that waits looks at it and ends early |
| `@galaxia.agents.on_attached`, `on_detached` | `fn(here, agent)` |
| `@galaxia.instances.on_open` | `fn(here, args)` -> `{title?, data?}` |
| `@galaxia.instances.on_close`, `on_sleep` | `fn(here)` |
| `@galaxia.instances.on_folded` | `fn(here, was, title)` |
| `@galaxia.requests.get(path)`, `post(path)`, `route(method, path)` | `fn(here, data, **values)`: the panel's requests (below) |
| `@galaxia.requests.handle` | `fn(here or None, request)`: any request no route takes |
| `@galaxia.panels.on_open`, `on_close` | `fn(here, panel)`: a panel of the instance connected, or gone |
| `@galaxia.settings.on_change` | `fn(settings)`: the user changed the app's settings |
| `@galaxia.events.on(types)` | `fn(here, event)`: each event of each open instance, as it comes (below) |
| `@galaxia.schedules.on(name)` | `fn(due)` -> seconds until a retry, or None |
| `@galaxia.commands.handle(name)` | `fn(target)` -> its own answer (1.4: one of its `[[commands]]` the user picked, on `target`; "Contributions", below) |
| `@galaxia.edits.guard` | `fn(here, path, caller)` -> why the agent must not edit it, or None (capability `edit_guard`) |
| `@galaxia.native.on_link` | `fn(link)`: the desktop app's link (capability `native_view`) |
| `@galaxia.takes_over` | `fn(instance)` -> how much it wants an instance of an app it `replaces` |

**An app's own agents.** (DESIGN.md step 44) Every agent of an instance's group may use it -- call its tools, read what
it serves -- so an app never needs an agent attached to reach it, and the user adds none to it. The agents attached to
an instance are its own: those its `[[agents]]` made as it opened (1.17), or one `agents.start` started attached --
and (1.18) `agents.list` says so of each, its `own`. An app that keeps "its agent" finds it the first time it needs it,
then keeps its id (an answer's `channel`):

```python
def own_agent(here):
    """The instance's own agent: the one agents.list says is its own (1.18) -- on an older Lighthouse, which says no `own`,
    the one named as [[agents]] says, else its one attached agent (renamed by the user)."""
    rows = here.agents.list()
    if any("own" in r for r in rows):
        own = [r["channel"] for r in rows if r["own"]]
        return own[0] if own else None
    named = [r["channel"] for r in rows if r.get("name") == "Notepad"]
    return named[0] if named else rows[0]["channel"] if len(rows) == 1 else None
```

An app whose manifest says `galaxia = "1.18"` or newer needs only the first part. In its own tests, the fake marks an
agent its own as the platform does: `fake.attach(inst, "c1", own=True)` (one `agents.start` started is its own too).

`agents.send` to it (capability `message_agents`) starts it if it is not running. An instance opened before step 44 has
none made: start one then (`agents.start`, as before). `agents.send` to any other agent of the instance's group is
allowed with `message_agents` too, and `agents.attach` of one is answered without recording anything -- so an app
written before step 44, which attaches an agent before it messages it, still works; drop the attach in a new one.

**Jobs.** (1.19) Work the app does on its own -- sorting new mail, picking the day's papers -- need not go through the
agent the user talks to: run each on a new agent of the instance's own, which closes once its turn is over.
`here.agents.job(text, name=, model=, kind=, fields=, timeout=)` starts one with `text` (`agents.start`), waits until
its turn is over -- through its background tasks, a question to the user, model calls tried again -- then closes it
(`agents.close`), and says how it ended: `{"agent", "ended", "status"}`, `ended` one of "done", "timeout" (still at
work after `timeout` seconds: closed all the same), "failed" (it could not start, or was never heard from in a minute:
closed) and "gone" (the user closed it meanwhile). It blocks until then: call it from a thread of the app's own -- a
schedule's handler starting one, say -- never from a handler the platform waits on. What the job did comes back as the
app's tools it called (`mail_triage`, `paper_news_relevant`); its conversation stays in the list, closed. Each job is a
fresh agent, so put in its message all it needs -- the items, and what the app keeps of the user's preferences.
Capability `message_agents`.

```python
@galaxia.schedules.on("sort")
def sort(due):
    for instance in galaxia.instances.list():            # each instance open now
        here = galaxia.at(instance)
        threading.Thread(target=here.agents.job, args=(sort_message(here),), daemon=True,
                         kwargs={"name": "Sorting", "kind": "triage", "timeout": 600}).start()
```

`here.agents.close(agent)` closes one of the instance's own agents (one `agents.start` started, or of its
`[[agents]]`) as the list's × closes one; any other is refused. In tests the fake says a started agent is "starting"
until the test ends its turn -- `fake.platform.set_state(channel, status="idle", turn_over=True)` -- and lists what
`agents.close` closed in `fake.platform.agents_closed`.

**Telling agents.** `here.agents.tell(text)` puts `text` in the context of every agent attached to the instance (its
own: step 44), or
(`agent=`) of one, as a `context_stream` message from the stream `source` (the app's label by default), at
`timestamp` (now by default: a message's own time puts it at its place), with `id` if given (so one told again, a
message fetched twice, is stored once for an agent). Anything an
app puts in agents' context needs capability `context`: `tell`, and `events.insert` of a `context_stream` or an
`environment_update`, from the backend or the panel.

**Following events.** Rather than polling `events.read`, follow them:

```python
@galaxia.events.on(["notepad.added"])
def added(here, event):                    # each one so far, then each as it is stored, in each open instance
    ...

follower = here.events.on(["user_message"], seen, agent=agent, after=last_row)       # one instance's
follower.close()
```

Each follower keeps its own place (the last row it gave) and subscribes again from there when its stream ends. It stops
when its instance closes.

**Settings.** `galaxia.settings.get()` gives `{name: value}` for each `[[settings]]`: the user's value, else its
default (or, the first time, its `from_config` value). The Apps page shows them in the app's details and checks each
value against its type. When the user changes one, the backend's `settings.on_change` handler is called with all of
them, and so are the panels' (`galaxia.settings.onChange`).

**Panels.** `panels.on_open` and `panels.on_close` tell the backend as each panel of an instance connects and goes
(closed, reloaded, its page left). The panel's id is what its requests carry (`Request.panel`) and its tool calls
(`caller.panel`), so a backend can keep what each panel has open and forget it when the panel goes.

## Dock menu

Apps with a regular panel can add shortcuts to their Dock icon's right-click menu. Shortcuts also appear when
the app is pinned and closed. This example opens a fresh instance in a desktop window.

```toml
[[dock_actions]]
label = "New Window"
new = true
where = "window"
```

Each label must be unique within the app. Omit `new` to reuse an available instance. A fresh instance requires
`instances = "many"`. Omit `path` to open the app itself, or set it to a path such as `compose` that matches
the app's own `[[links]]`. A link path uses the same percent encoding as an `ag://` link. The default
destination is a Lighthouse tab. The web interface also uses a tab for `where = "window"`. These shortcuts
require Lighthouse protocol 1.22.

## Contributions

(1.4) An app can add to the shared screen without a panel -- as VS Code's `contributes` -- at Lighthouse's own places
(the interface's README, "Contributions": the points, what a command picked at each is given, and the facts a menu's
`when` may test). Each is shown to the user before the app is installed; none changes, hides or restyles another's.

```toml
[[commands]]                      # run by its backend, given what it was picked on
name = "tidy"
title = "Tidy the notes"
icon = "sparkle"                  # one of Lighthouse's icons, by name
                                  # palette = false: only in the menus that offer it

[[menus]]                         # the command offered in an actor's menu in the list, where `when` holds
command = "tidy"
on = "actor.row"                  # actor.row | actor.pane | task | tab | panel | notice
when = "status == 'idle' && !coordinator"

[[badges]]                        # a mark on agents' rows: badges.set
name = "notes"
title = "Notes about it"

[[status]]                        # an item of the top bar: status.set; pressed, its command runs
name = "kept"
title = "Notes kept"
command = "tidy"
```

```python
@galaxia.commands.handle("tidy")
def tidy(target):                       # {"point": "actor.row", "channel": ..., "group": ...}: what it was picked on
    galaxia.status.set("kept", text="4 notes", tip="kept today")                 # the app's own: no instance
    galaxia.at(instance).badges.set("notes", target["channel"], value="4")     # on an agent attached (or, asking
                                                                                # `group_agents`, any of the group's)
```

A command runs in the app's own process, given only what the user picked it on (the click is their consent); it is
listed in the command palette (⌘⇧Space, Ctrl+Shift+Space elsewhere) unless `palette = false`. An answer naming a place
in the app itself, `{"link": "ag://<app>/<path>"}` (one of its `[[links]]`), is opened there, as a click on that link
opens it: a command that asks the user something more shows its panel there. A badge is taken off
with no value; a status item hidden with no text. The panel has `galaxia.badges.set` and `galaxia.status.set` too.

## The panel's requests

The backend answers its panel's own requests with routes:

```python
from galaxia_app import Invalid

@galaxia.requests.get("notes/<n>")             # "<name>" a segment; "<rest...>" the rest of the path
def note(here, query, n):                      # GET: data is the query
    return {"n": int(n)}                       # sent as JSON

@galaxia.requests.post("remind")               # POST, PUT, ...: data is the JSON body
def remind(here, body, request):               # a `request` parameter: the Request too (query, panel, raw body)
    after = float(body.get("after", 5))
    if after < 0:
        raise Invalid("after: seconds")        # 400 {"error": "invalid", "message": "after: seconds"}
    return {"in": after}
```

A route returns JSON, or a `Response`. Raising `Invalid` answers 400, `Refused` 403, `NotFound` 404, `Busy` 409, and
any other `GalaxiaError` 500, each as `{"error": kind, "message": ...}`. A body that is not JSON is refused (400) before
the function runs, unless the route is `raw`: then it is given the body's bytes as they came (a picture, a file):

```python
@galaxia.requests.post("image", raw=True)       # the panel's galaxia.request("image", file): a Blob, sent as it is
def image(here, data):
    return keep(data)                              # data: bytes
```

`requests.handle(fn)` takes whatever no route does, as `fn(here, request)`.

The panel asks with `galaxia.request`, which names its instance and its panel, and gives back the JSON:

```js
const { notes } = await galaxia.request("count");
await galaxia.request("remind", { after: 5 });                   // a body: POST (or { method: "PUT" })
await galaxia.request("image", file);                            // a Blob, ArrayBuffer or typed array: its bytes
await galaxia.request("remind", { after: -1 }).catch((e) => e.kind);   // "invalid"; e.message, e.status
```

What the page loads by itself -- an `<img src>`, a link to download, a video -- can't go through `galaxia.request`.
`galaxia.url(path, query?)` gives the URL of the backend's `path` for the panel's own instance, in the form
`galaxia.request` asks it:

```js
img.src = galaxia.url(`file/${encodeURIComponent(name)}`);       // its route "file/<name>"
link.href = galaxia.url("export", { dl: 1 });                    // a query of its own, by name
```

Such a request names no panel (`Request.panel` is None). A page the backend serves whose own relative URLs must resolve
under its instance (a file shown in a frame with its images beside it, as lighthouse-fileedit's editor shows one) is served
at `/api/w/<group>/<instance>/<path>` instead, the same route.

**Answers that are not JSON:**

- `Response.file_at(path, media_type, filename, download=False)`: a file on disk the platform serves, with ranges, so
  a video can seek and a large PDF loads in parts. The bytes never go through the app's stdout. The platform serves
  only a regular file under the app's data folder, the instance's folder or the app's own folder (with `docs`, under a
  `root=` it names); anything else is refused with 403.
- `Response.stream(items)`: a stream of frames, each `(head, data)` -- a JSON object, and bytes or None -- or a head
  alone. Lighthouse frames them; the panel reads them with `galaxia.stream(path, query)`, an async iterator of
  `{head, data}` over its own connection to the platform, each frame a message between its calls' (no HTTP
  connection held for it: a browser keeps six to an origin):

  ```python
  @galaxia.requests.get("frames")
  def frames(here, query):
      return Response.stream(({"n": i}, render(i)) for i in range(10))
  ```
  ```js
  for await (const { head, data } of galaxia.stream("frames")) draw(head.n, data);   // data: a Uint8Array, or null
  ```
- `Response.events(items)`: server-sent events, each `(name, value)`. `Response.chunks(items)`: a body sent piece by
  piece.

## The panel

```html
<link rel="stylesheet" href="/_galaxia/kit.css">    <!-- the theme's colours, and agKit: for a panel that uses them -->
<script src="/_galaxia/kit.js"></script>
<script src="/_galaxia/galaxia.js"></script>
<script>
(async () => {
  const galaxia = await Galaxia.connect();             // bound to the instance the panel shows: galaxia.instance
  galaxia.events.on(["notepad.added"], draw);          // each one so far, then each as it comes; again after a restart
  galaxia.tools.handle("picked", () => picked || "the user has picked no note");
  galaxia.ui.onMessage((m) => show(m));                // what the backend's panels.tell sends
  galaxia.intents.on("open-file", (d) => open(d.path));
  galaxia.links.onOpen((form, values, part) => goTo(values.n));
  galaxia.settings.onChange((s) => remindAfter(s.remind_after));
  await galaxia.events.insert([{ type: "notepad.added", payload: { text }, properties: { by: "user" } }]);
  await galaxia.agents.tell(`added a note: ${text}`, { author: "the user" });
})();
</script>
```

The panel's object has the backend's calls under the same names (camelCase: `docs.clearZone`), and these of its own:

- `galaxia.request(path, body?, { method, query, keepalive })`, `galaxia.stream(path, query?)` and
  `galaxia.url(path, query?)`: its backend, above. `keepalive` lets a last request outlive the page (a save as the panel
  closes).
- `galaxia.events.on(types, fn, { agent, after })`: follows events, keeping its place, and subscribes again whenever
  the panel's connection opens again (the platform restarted, say). Returns `{ close(), position }`.
- `galaxia.agents.tell(text, { agent, source, author, timestamp, id })`: as the backend's.
- `galaxia.has(name)`: whether this platform serves a call here, named as the object has it (`"ui.nativePlace"`).
  The page says which `ui` calls it serves: the native views only in the desktop app, for an app asking `native_view`,
  and spelling only where the desktop app has it.
- `galaxia.settings.get()` and `galaxia.settings.onChange(fn)`.
- The page's own, under `galaxia.ui`: `selection`, `theme` and `actors` (each a stream that starts with the current
  value; `actors`, the group's agents as the platform's list shows them, needs capability `group_agents`), `focus`,
  `show`, `intent`, `link`, `close`, and `requestFocus` (ask the page to focus the panel's frame, since Firefox won't
  let a frame's own script take focus); and (1.3) `mode`, `compactHeight`, `setMode` and `popup` (below).

A call returns a promise, rejected with an Error carrying the refusal's `kind`. A stream supports `for await`,
`.on(fn)` and `.close()`.

**The panel library** is part of the contract, served on every app's origin and versioned with the protocol:

| Path | What |
|---|---|
| `/_galaxia/galaxia.js` | the panel kit: `Galaxia.connect()`. Its types: `/_galaxia/galaxia.d.ts` |
| `/_galaxia/kit.js` | `agKit`: `el(tag, attrs, ...kids)`, `ago(t)`, `patch(box, kids)`. Its types: `/_galaxia/kit.d.ts` |
| `/_galaxia/kit.css` | the platform's theme colours (`var(--ink)`, `var(--surface)`, ...), light and dark; a terminal's too (`--term-bg`, `--term-ink`, and its 16 colours and selection: `--ansi-black` ... `--ansi-bright-white`, `--ansi-selection`) |

Any other library (Markdown, a sanitizer, an editor) is the app's own: bundle it in the panel's folder, or have its
backend serve it (a library's Python package with its panel's code inside, as lighthouse-fileedit's: "An editor of the
shared files").

**Native views** (capability `native_view`; the Browser's tabs). In the desktop app a panel can keep a native web page
over part of itself: `galaxia.ui.nativePlace({target, x, y, w, h, covered})` says where, in the panel's coordinates,
as it moves (each frame), `covered` while something of the panel's own is over it; `nativePlace(null)` places none.
`galaxia.has("ui.nativePlace")` says whether it can. While something covers the page the desktop app sends a still
picture of it (`galaxia.ui.nativeStills`, items `{target, url}`): the panel draws it where the page is, under what
covers it, then says so (`galaxia.ui.nativeDrawn(target)`) and the page is hidden. Its backend gets the desktop app's
link (`native.on_link`): the pages' DevTools protocol, both ways.

### Minimized

The platform minimizes an app's panel as it minimizes an agent's pane, by the same rules: the panel's own button
(beside its ×), the bar above or below it dragged past its least, panels side by side always together, and never
where nothing whole would be left above or below to take the room. The panel is told its mode, what it is now first
and then each change:

```js
galaxia.ui.mode((mode) => document.body.classList.toggle("compact", mode === "compact"));   // "whole" | "compact"
```

- **With a small form of its own** (`[panel] compact = true`): minimized, the panel stays drawn, as tall as it asks.
  Say the height as the small form's content changes: `galaxia.ui.compactHeight(px)` returns the height it is given,
  clamped by the page (28 to 240). The page draws the way back and the panel's × to its right, so the small form keeps
  no corner clear. Notepad's shows how many notes it has and the latest two.
- **Without one**: the page shows a one-line bar in its place: the app's mark (its manifest's `mark`, else its
  initial), its name, and how many of its instance's notices are open. The frame is kept as it is, out of sight, so
  pressing the bar shows it whole again at once, its state and scroll as they were. It is told `"compact"` too.
- `galaxia.ui.setMode("whole" | "compact")` asks for either, as its button would: the layout's rules still apply,
  and it returns the mode the panel has now. A small form usually takes the user back with `setMode("whole")`.
- Where it can be minimized, the page draws its minimize button beside the ×, and the corner the panel keeps clear,
  `var(--ag-corner)`, grows to cover both (72px; 40px with the × alone). The kit sets it as the page says.

### Popups

A popup is the app's own page again (the same entry, on its own origin: one bundle) in a second frame, which the page
places outside the panel, over everything else, as a hover card or a drop-down. Name each in the manifest
(`[panel] popups = ["notes"]`) and open one from the panel:

```js
const card = await galaxia.ui.popup("notes", {
  anchor: { x, y, w, h },        // in the panel's own coordinates (none: the whole panel)
  place: "below",                // or "above"; the other side where that has more room
  width: [220, 320],             // a number, or [least, most]: as wide as the most, within the window
  height: [48, 420],             // as tall as the popup's page within these and the room
  close: "hover",                // besides Esc and a press away: once the pointer is off it and its anchor a moment
});
card.post({ notes });            // to the popup, over a MessagePort of their own (the page relays nothing)
card.onMessage((m) => pick(m.pick));
card.onPlace(({ side, w, h }) => {});   // placed, and again as it moves
card.onClose((why) => {});              // "esc" | "away" | "hover" | "closed" | "gone"
card.close();
```

In the popup's own page, `Galaxia.connect()` resolves once the page has opened it, with `galaxia.popup` set (null in
a panel):

```js
const galaxia = await Galaxia.connect();
if (galaxia.popup) {                                   // its name, and the panel that opened it at the other end
  galaxia.popup.onMessage((m) => draw(m.notes));       // those that came first are held for the first listener
  list.onclick = (i) => galaxia.popup.post({ pick: i });
}
```

- The page keeps a frame of the app's popup page loaded and waiting while a panel of the app is open, so a popup opens
  at once; keep its page light, and draw from what the panel sends.
- It is as tall as its body (margins included) within the range asked; let its body grow with its content.
- One popup is open at a time: another opened closes it, and so does its panel being minimized, closed or hidden.
- A popup has the page's `ui` calls that act on the page (`focus`, `show`, `intent`, `link`, the theme) and its
  backend's requests (`galaxia.request`, `stream`, `url`). It has no connection of its own, so it is never one of the
  instance's panels (no `panel_opened`, no panel tool calls): anything else, it asks the panel that opened it.
- In the desktop app, a popup is shown over a native page (the Browser's) only once that page is out of sight under its
  still picture.

### Dragging

(1.4) `galaxia.ui.drag(item, x, y)`, called while a press is held (on its pointerdown, or a move after it), drags
`item` out of the panel -- `{kind, label?, ...}`: `actor` {channel, group}, `file` {path}, `link` {href}, `text`
{text}, or the app's own `<app>.<what>` -- the page drawing its label under the pointer, and resolves with where it went
(`{dropped, on}`). `galaxia.ui.onDrop((item, x, y) => took)` takes what is dropped on the panel: another panel's drag,
or the page's own (an actor's row of the list); a panel with none is no place to drop. The page takes an actor (shown),
a link and a file (opened, as a click would).

## Capabilities

What an app may call beyond its own events, tools and panel, from `[capabilities]`. The platform checks every call
against them, from the backend and the panel alike (the interface's capability check: its README, "Capabilities"), and
shows them to the user before installing:

| Capability | Lets it |
|---|---|
| `context` | put what it says in the context of the agents that may use it: `agents.tell`, `events.insert` of `context_stream` / `environment_update` |
| `message_agents` | message, answer and stop the agents attached to it -- its own -- and (step 44) any agent of its instance's group; start one attached |
| `message_group_agents` | message any agent of the group (`"gatherer"`: its coordinator agent, started if it has none); start one not attached; `ui.show`. Before 1.24 `message_actors`, still read |
| `group_agents` | `agents.list(all=True)`, `agents.states(all=True)`, the state of an agent not attached; `ui.actors`. Before 1.24 `actors`, still read |
| `transcript` | read its attached agents' transcripts |
| `reads = [...]` | read event types besides its own and the context types |
| `notify` | `notices.*` |
| `docs` | `docs.*`, and serving a file under a root it names |
| `edit_guard` | refuse its agents' own edit tools on files it holds (`edits.guard`) |
| `native_view` | a native web view over its panel in the desktop app (`ui.native_*`, `native.on_link`) |
| `chat`, `home`, `organize`, `regroup`, `layout`, `config`, `manage_apps`, `notifications`, `contributions` | the system tier's (below): an app that comes with Lighthouse alone |

## The system tier

Besides this contract, Lighthouse has a system tier: calls only its own apps may make -- first party, shipped with
Lighthouse in its repository's `apps/` (Chat, the Sidebar, Settings, ...) -- with capabilities of their own (`chat`, `home`,
`organize`, `regroup`, `layout`, `config`, `manage_apps`, `notifications`; `contributions`: drawing other apps'
contributions at its places, and running a command picked there). `regroup` is `tree.regroup` alone -- agents and app
windows moved between groups, a group merged into another -- split from `organize` (every other change of the list)
so an app that needs only that, Chat's Details, is given nothing more. A first party app may also draw in one of the screen's own places,
`[panel] slot`: `side`, `overlay`, `corner`, `new_tab` (the interface's README, "Slots and dragging"). It is
versioned with Lighthouse itself and changes without notice, in any commit: its only callers are built and tested with
it, in the same repository. It is not part of the protocol: none of it is in a version's schema, in `calls.py`, or in
`galaxia.d.ts`. Any other app is refused each system call, whatever its manifest asks, and installing an app whose
manifest asks a system capability is refused, saying why. Lighthouse's own apps reach it through `galaxia_app.system`
(`system.at(here)`; a backend's own, bound to no instance, `system.of(galaxia)`, each call naming its agent's `group`,
as an app whose panels are bound to none makes them: Chat's) and the panel's `galaxia.system`, declared in
`galaxia-system.d.ts` beside `galaxia.d.ts`; a test makes its app first party by putting its folder in one that
`GALAXIA_FIRST_PARTY_APPS` names.

## An editor of the shared files

An app that shows a folder's files and edits them with the user and its agents need not write its own editor:
[lighthouse-fileedit](https://github.com/ai-lighthouse-project/lighthouse-fileedit) is one, a library of its own (not part of Lighthouse),
on the platform's primitives: the shared files (`docs`), the edit guard (`edit_guard`), files served
(`Response.file_at`). Its backend, `galaxia_fileedit.FileEdit(galaxia, ...)`, made in the app's `setup`, registers its
handlers on the object -- its panel's requests (`edit/...`), its agents' file tools, the guard on their own edit tools,
its mode -- and serves its panel's code from the app's own origin (its route `fileedit/...`: the panel's
`/api/fileedit/...`). An app depends on it at a pinned version (its pyproject's dependencies: a git URL with a tag) and
its panel imports its modules from there; the Files app and the LaTeX editor are built on it. Its README says how.

## Testing

- **Unit tests:** `galaxia_app.testing.FakeGalaxia(setup, folder=".")` gives `setup` an object backed by an in-memory
  Lighthouse, which checks every call as the platform does (against the app's manifest) and records what the app did:

  ```python
  import os, unittest
  from galaxia_app.testing import FakeGalaxia
  from notepad.backend import setup

  FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # where its app.toml is

  class NotepadTest(unittest.TestCase):
      def setUp(self):
          self.fake = FakeGalaxia(setup, folder=FOLDER)
          self.addCleanup(self.fake.close)
          self.inst = self.fake.open(folder=FOLDER)

      def test_add(self):
          self.assertEqual(self.fake.text(self.inst, "add", {"text": "milk"}, "c1"), "kept: milk")
          self.assertEqual(self.fake.events("notepad.added"), [{"text": "milk"}])
          self.fake.attach(self.inst, "c1")
          self.assertEqual(self.fake.request(self.inst, "GET", "count").json()["notes"], 1)
  ```

  The fake drives every handler (`open`, `attach`, `tool`, `request` -- `panel=` as a panel asked -- `panel_open`,
  `panel_close`, `set_settings`, `scheduled`, ...) and answers every call (`fake.home`, `fake.settings`, `fake.states`,
  ...; `FakeGalaxia(setup, data=..., home=...)` for the folders `setup` itself reads). 1.4: `fake.command(name,
  target)` runs a command as the user picks it (refused where its manifest does not offer it); `fake.badges` and
  `fake.status` are what the app set. `fake.reattach()` attaches the app again, as the platform does after a dropped
  stream to its process. Run the tests from the app's folder (`python -m unittest discover -s tests`), or from anywhere after
  `pip install -e .`.
- **Conformance:** `python -m galaxia_app.conformance --app . -- python -m notepad.backend`.
- **Against a real platform, and in a browser:** `galaxia.testing` (its README). `HomeBase` with
  `Platform(apps=["."])` runs Python tests (`d.panel_tool(...)` calls a tool its panel answers, as an agent; `Panel`
  plays a panel). `python -m galaxia.testing.serve --app .` with Lighthouse's Playwright helpers runs browser
  tests in Chromium, Firefox and WebKit; `holdCalls` holds the calls a panel makes, such as a message to an agent the
  test home can't deliver. Notepad's `e2e/` and `playwright.config.ts` are set up this way.

## Packaging

Lay the backend out as a Python package (`notepad/`), with a `pyproject.toml` naming the project and a manifest command
naming the module (`python -m notepad.backend`): its modules import by their package's name, in its process and in its
tests. List its dependencies in `pyproject.toml` (`[project] dependencies`; a `requirements.txt` works too). Leave
`galaxia_app` out: Lighthouse gives an app its own copy.

## Versions

The protocol is `<major>.<minor>`, currently 1.4. Within a major, versions only add: a call, an optional parameter, a
handler, or a key of an answer. The definition (`galaxia/platform/protocols/definition.json`)
says the version each call came in (`since`) and what each minor added (`added`), and `tests/galaxia_schema/<v>.json`
records each version, which the schema test holds the definition to.

- An app names the version it needs in its manifest (`galaxia = "1.3"`). An older platform refuses to install it,
  saying why.
- The two sides refuse each other when their majors differ.
- Where a call is newer than the app's minimum, check for it first: `galaxia.has("ui.requestFocus")` in the panel
  (its own camelCase name; the definition's, `ui.request_focus`, works too), `galaxia.has("agents.interrupt")` in the
  backend.

## Installing

- While developing, add the folder that contains the app to `GALAXIA_APPS_PATH` and restart the platform.
- To install it, run `lighthouse apps install <folder | git URL>`, or use Settings' Apps. Either one shows what the app may
  do and asks first, then copies it to `<home>/apps/<name>` (`<home>` Lighthouse's home, `~/.lighthouse`).
- Lighthouse comes with its own apps alone (`apps/`: Settings, the Launcher, ...). Its index
  (`galaxia/platform/index.toml`) lists the apps Settings' Apps offers -- `lighthouse apps install <name>` takes one
  of them by its name -- and a new home installs those marked `default` from git on its first run. An app of the index
  is a repository of its own (github.com/ai-lighthouse-project/lighthouse-<app>), set up as `galaxia/testing/README.md` says:
  its tests, its CI against Lighthouse, and its panel's lint.
- An app with dependencies gets its own environment at `<folder>/.venv` when installed, with `galaxia_app` (and the
  interface it is built on, `galaxia_interface`) and its dependencies in it; laid out as a package, its folder is installed in it too, as `pip install -e .` installs one.
- An app with no dependencies runs on Lighthouse's own Python.
- A TypeScript app needs nothing installed: its backend is one built file with its dependencies in it, run on the Node
  on PATH (`frontend/packages/app/README.md`, "Building, installing, running"); its `node_modules` are not copied.
