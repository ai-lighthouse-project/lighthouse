# Testing an app against Lighthouse

What an app's own repository uses to test itself against an installed Lighthouse: a home of a test's own, a platform
on it with the app installed, and the same home served for Playwright with Lighthouse's helpers. The test app
`tests/apps/notepad` is set up this way; copy its `package.json`, `playwright.config.ts`, `tsconfig.json`,
`.gitignore` and `e2e/` to start.

The platform is a black box: Lighthouse's server runs in a process of its own, and a test reaches it only as anything
else does -- over HTTP (the page's routes, the app's own origin), an app panel's connection, and, for what no such
route gives, its control routes (below). Nothing of the server's is in the test's process, so any server -- the
platform's own build, or another (`LIGHTHOUSE_TEST_SERVER`, below) -- passes or fails the same tests.

## 1. Install Lighthouse

In the app repository's own environment (a venv), Lighthouse (its platform runs on Node 22.13 or newer, which must be on
the PATH):

```sh
python -m venv .venv
.venv/bin/pip install "lighthouse @ git+https://github.com/ai-lighthouse-project/lighthouse"   # or: pip install -e ../Lighthouse
```

That installs `lighthouse_app` (what the app is written with, and `lighthouse_interface`, the contract it is built on) and
`lighthouse.testing` (this harness).

Its old name, `application_layer.testing` (before Lighthouse's step 15.12b moved it to `lighthouse/testing/`), works for a
release more, as a forwarder: the same names and modules (`from application_layer.testing.panel import Panel`), and
its commands (`python -m application_layer.testing.serve ...`). It goes in step 15.13: use `lighthouse.testing`.

## 2. Python tests

Three levels, from the fastest:

- **Unit tests, no platform.** `lighthouse_app.testing.FakeLighthouse` gives the app's `setup(lighthouse)` an object of an
  in-memory Lighthouse, in the test's process, that checks each call against the app's manifest, as the platform does,
  and records what it did. Notepad's own, `tests/apps/notepad/tests/test_notepad.py`, are such tests: run from the
  app's folder (`python -m unittest discover -s tests`), or anywhere after `pip install -e .`.

  ```python
  from lighthouse_app.testing import FakeLighthouse
  from notepad.backend import setup

  with FakeLighthouse(setup, folder=".") as fake:
      inst = fake.open(folder="/tmp/x")
      fake.attach(inst, "c1")                                  # its on_attached handler told
      fake.tool(inst, "add", {"text": "milk"}, caller="c1")
      assert fake.events("notepad.added") == [{"text": "milk"}]
      assert fake.request(inst, "GET", "count").json()["notes"] == 1
      panel = fake.panel_open(inst)                            # its panels.on_open: the panel's id
      fake.request(inst, "POST", "remind", {"after": 5}, panel=panel)   # as that panel asked (Request.panel)
      fake.set_settings(remind_after="30")                     # as the Apps page sets them: its on_change told
  ```

  `fake.request(...)` answers a Response (`.json()`; a stream's items as they come: frames as `(head, data)`);
  `fake.end_subscriptions()` ends every events.subscribe stream, as a platform going does (what follows them, events.on,
  subscribes again); what the fake answers is set on it: `fake.home`, `fake.settings`, `fake.states`, `fake.panels` --
  and, for a `setup` that asks them as it starts, given to it: `FakeLighthouse(setup, folder=".", data=..., home=...)`.

- **Conformance.** The app's own process, checked against the protocol:
  `python -m lighthouse_app.conformance --app . -- python -m notepad.backend`.

- **Against a real platform.** `HomeBase` gives each test a home of its own, removed after -- a Lighthouse home,
  `self.home`, with ag's in it, `self.ag_home` (its `ag/`), LIGHTHOUSE_HOME the test's while it runs -- with
  group `g`, a Codex actor `c1` and a Claude Code actor `c2`, its model's CLIs a name on no PATH (home.py's `NO_MODEL_CLI`: what the Gatherer's
  model would do -- History's task builds, records -- fails at once, as on a machine with neither CLI; never the
  user's own `claude` or `codex`). `Platform(apps=[...])` starts a platform on it, a process of its own, with the
  app folders given installed and no other but Lighthouse's own (`apps/`: Settings, Chat, the Launcher; its index is read as
  none: nothing reaches the apps' repositories); it is stopped, with its apps' processes, before the home goes
  (`.within(self)`), or by `close()` -- and in any case once the test's process is gone.

  ```python
  import os
  from lighthouse.testing import Platform, HomeBase, Panel

  class NotepadTest(HomeBase):
      def setUp(self):
          super().setUp()
          self.d = Platform(apps=[os.getcwd()]).within(self)       # stopped before the home goes

      def test_a_note_kept_is_exported(self):
          inst = self.d.open("notepad", "g", self.tmp.name)            # as the page opens one
          self.d.tool("notepad", inst, "add", {"text": "milk"}, caller=None)   # the user's call, from its panel
          status, body, _ = self.d.app_ask("notepad", inst, "GET", "export")   # its backend, on its own origin
          assert (status, body) == (200, b"- milk\n")

      def test_a_tool_its_panel_answers(self):
          inst = self.d.open("notepad", "g", self.tmp.name, channel="c1")   # in c1's task: c1 may use it
          with Panel(self.d, "notepad", inst) as p:
              p.handle("panel_tool", lambda args: "the user picked: milk")  # as its panel answers one
              with p.serving():                                        # (read in a thread while the call waits)
                  got = self.d.panel_tool("notepad", inst, "picked", {}, caller="c1")
          assert got["content"][0]["text"] == "the user picked: milk"
  ```

  What a `Platform` gives, each an HTTP call:

  | | |
  |---|---|
  | `d.ask(method, path, body)`, `d.get(path)`, `d.post(path, body)` | the platform's own routes, as its page asks them |
  | `d.stream(path)` | one of its streams of server-sent events, read as they come (`next(name)`, `close()`) |
  | `d.origin(app)` | the app's own origin, `http://127.0.0.1:<its port>` |
  | `d.open(app, group, folder, channel)` | an instance opened, as the page opens one: lighthouse_app's `Instance` |
  | `d.instances(group, app)`, `d.agents_of(inst)` | the open instances, and the agents attached to one |
  | `d.app_ask(app, inst, method, path, body)`, `d.app_get(...)` | its backend's `/api/<path>`, on its own origin |
  | `d.tool(app, inst, tool, args, caller="c1")` | its tool, called as agent `caller` -- one that may use the instance -- as the tool gateway calls it; `caller=None`: the user, from its panel (`panel=`: that panel's id) |
  | `d.panel_tool(app, inst, tool, args, caller, wait)` | a tool its panel answers, asked of its open panels (a `Panel` of the test's answers it) |
  | `d.set_settings(app, **values)` | its settings, set as the Apps page sets them: its backend and its panels told |
  | `d.in_task(inst, "c1")` | agent c1 put with the instance as an app puts its own agent (`/_test/attach`; the page's Attach is gone since DESIGN.md step 44): attached, so c1 -- known by its channel alone -- may use it |
  | `d.events(app, inst, types, channel)` | its events, as it may read them, its records written first |
  | `d.guard(group, channel, path)` | what its edit guard says to an agent about to change `path` with its own tools (None: nothing) |
  | `d.backend_pid(app)` | its backend's process id, the backend started if it was not |
  | `d.data_folder(app)` | its data folder, made, as `lighthouse.data.folder()` answers it: `<home>/apps/<app>/data`. `self.data_folder(app)` (HomeBase's) is where it is, for a test that puts files there before a platform starts |
  | `s = d.schedules()` | its `[[schedules]]`, as the platform runs them, at the test home's clock: `s.tick(at)` runs each one due at `at` -> their names (`"<app>/<schedule>"`), `s.state[name]["last"]` what came of one (`ok`, ...). Its first tick only notes the time; each runs from its next time on |
  | `d.adopt_actors(rows)` | actors an older version of the app started -- sessions as the agent layer lists them, `{session_id, gatherer, cwd, role}`, the role `{"<app>": "<instance id>"}` -- attached to that instance, as the platform does as it starts |
  | `d.desktop_token()` | what the desktop app connects to its link (`/api/desktop`) with, for a test that plays it |

  `Platform(..., live_updates=True)`: its streams woken by each change of the home, not by their keep-alive alone;
  `clock_behind=S`: its clock, and its apps', held S seconds behind the computer's. The server's environment is the
  test's, so what a test sets in `os.environ` before it starts (an app's fake outside service, its clock:
  `LIGHTHOUSE_CLOCK_BEHIND`) reaches the app's process; what it said on its output is shown once it stops (`d.log`).

  `lighthouse.testing` also has `Panel(d, app, inst)` (its panel's own connection, by hand: the calls the
  panel makes, as the panel -- `p.call("requests.stream", {"path": ...})`, then `p.item(stream)`; `p.call("ui.on_message")`
  a stream of what its backend tells its panels; `p.handle(name, fn)` answers the platform's calls of a handler,
  `p.asked("settings_changed")` gives the next one's args, `p.id` and `p.headers` are what its requests carry; and
  `Panel.page(d)`, the page's own connection, the compositor's, as the page's `lighthouse` calls the system tier),
  `installed(folders)` (an `LIGHTHOUSE_APPS_PATH` for them), `write_app` and `until`.

  Before 2026-11-25 the platform ran in the test's process, and `d.host` was its apps' host. It is gone; each of its
  calls has its way in above: `host.call` -> `d.tool`; `host.attach` -> `d.in_task`; `host.agents_of`,
  `host.instances_of`, `host.instance` -> `d.agents_of`, `d.instances`; `host.flush` and `host.read` -> `d.events`;
  `host.guard` -> `d.guard`; `host.data_folder` -> `d.data_folder`; `host.backend(app).process.pid` ->
  `d.backend_pid`; `host.adopt` -> `d.adopt_actors`; `host.subscribe` (a panel open) -> a `Panel`, and what its
  backend tells it a `ui.on_message` stream; `host.apps[app].manifest` -> lighthouse_app's `manifest.load(folder)`; a live
  document's state -> the app's own routes (a live document is its editor app's own: lighthouse-fileedit's).

### The server, and its control routes

The harness runs the server under test as `lighthouse start` runs a platform: the test's home's supervisor
(lighthouse/core/supervisor/), started by the harness and ended with it, runs the home's log service, its agent service
(its agents and their terminals) and, as the home's web service, the server -- Lighthouse's platform (the TypeScript one,
its bundle on Node 22.13 or newer: built first, in a checkout, where it is missing), or the command
`LIGHTHOUSE_TEST_SERVER` says (shell words) -- followed by its flags:

    --home <the test's home (Lighthouse's)> --host 127.0.0.1 --port 0 --no-open --agents supervised --no-build
    --no-first-run (or --first-run) --no-live-updates (or --live-updates) --ready-file <a file> --test-control
    [--clock-behind S]

It waits for the server to write its address (`http://127.0.0.1:<port>`) to the ready file. It stops it through the
supervisor (a SIGTERM: its apps' processes stopped, then it ends; killed after 30 s), then closes the supervisor's
standard input, which ends everything else. The server ends once the supervisor is gone (its lifeline,
`LIGHTHOUSE_SUPERVISOR_PID`), and its end ends everything. Its environment is the test's: `LIGHTHOUSE_HOME` (the test's
home), `LIGHTHOUSE_APPS_PATH` (the apps installed), `LIGHTHOUSE_APPS_INDEX` (empty: no index, unless the test names one);
`Platform(first_run=True)` makes the home's first run as `lighthouse start` does, the index's defaults installed in the
background (a test of the installer's: test_app_installer.py).
The browser tests' `serve` starts it the same way, with `--port N --clock-behind S`; the desktop app's tests serve the
homes they make with `serve --home H --as-is` (not built, on the computer's clock).

What no route answers -- an agent's pane (a message sent, a question answered, a terminal), the home arranged, an app
started with its agent -- a test asks the system tier, on the page's own connection (`d.system()`: system.py's
`System`; `python -m lighthouse.testing.system --port N <call> [JSON]` from another language).

What no route of the page's, an app's or an agent's gives, the server answers on its control routes -- only when
started with `--test-control` (never otherwise: a platform of anyone's answers each "not found"), and only to this
machine by name, as every route. They are the harness's contract with any server it tests
(the platform's `lighthouse/platform/src/apps/test_control.ts`):

| | |
|---|---|
| `POST /_test/call {app, gatherer, instance, tool, args, caller?, panel?, folder?, harness?, wait?}` | a tool called as the tool gateway calls one for agent `caller` of the group -- no session of the server's needed -- or, `caller` null, by the user from its panel -> MCP's result. `wait`: seconds a tool its panel answers waits for a panel to be open |
| `POST /_test/flush {}` | the apps' records handed to be written so far, written |
| `POST /_test/backend {app}` | its backend started, if it was not -> `{pid}` (null: in the server's own process) |
| `POST /_test/attach {gatherer, instance, channel}` | the agent put with the instance as an app puts its own agent, attached (`d.in_task`) |
| `POST /_test/adopt {rows}` | actors an older version of an app started, attached to their instances, as the server does as it starts |
| `POST /_test/schedules {groups, now}` | the apps' schedules, looked at by the test alone from now on, afresh |
| `POST /_test/schedules/tick {at, now?}` | one look at time `at`, each run due then done -> `{ran}` |
| `GET /_test/schedules` | `{state}`: what it keeps of each schedule |

The rest a test reads from the home, whose layout is the server's contract too: an app's data folder
(`<home>/apps/<app>/data`) and the desktop app's token (`<home>/desktop-token`).

## Panel lint

An app's panel -- its `panel/index.html`'s scripts, sharing one scope, and its ES modules, each import checked against
what the module it names exports, the panel kit's among them, as this Lighthouse serves them -- linted with ESLint's
recommended rules: `python -m lighthouse.testing.lint_panels` in the app's folder (`--app FOLDER` for another).
It runs Node on `lint_panels.mjs`, which loads ESLint from the app's own `node_modules`: `eslint`, `@eslint/js` and
`globals` as dev dependencies, at the versions Lighthouse's frontend has.

A library whose panel code the app's backend serves (lighthouse-fileedit's, at `/api/fileedit/`) is followed where it is
installed: `--served URL=FOLDER` (`--served "/api/fileedit/=$(python -c 'import lighthouse_fileedit;
print(lighthouse_fileedit.PANEL)')"`), its modules checked for what the panel imports of them; and, in the library's own
repository, `--modules FOLDER` lints its modules themselves, each an ES module of a page with the panel kit.

## 3. Browser tests (Playwright)

Lighthouse serves its test home for Playwright, with the app installed (the server a process of its own, as above):

```sh
python -m lighthouse.testing.serve --app . --port 27900
```

The port is one of the app's own below 32768: the ports a system hands out itself (Linux's 32768-60999, macOS's and
Windows' 49152-65535) can be taken first, by a port the platform takes for an app's panel or a connection's own
(Mail's CI, 2026-12-10: its second platform's 47942 in use, on Linux). Each app has its own, so that their tests run
at once: Notepad (tests/apps/notepad) 27900, Notes 27910-27912, Slack 27920, Paper news 27930, Mail 27941-27942,
Calendar 27950-27952, Browser 27960, DocWriter 27970, Files 27980, LaTeX 27990, Terminal 28000 -- a new app another.
`LIGHTHOUSE_E2E_PORT` sets it for a run (the selection's runner gives a free one).

The home: group `demo`, a Claude Code actor the list shows as "Parser fixes" and a Codex actor shown by its last
request, stored at a fixed time, and the platform's clock an hour after (`AT`, `NOW`) -- its apps' processes' too
(`LIGHTHOUSE_CLOCK_BEHIND`, lighthouse_app's `held_clock`) -- so every run draws the same page.

Lighthouse's Playwright helpers come with it (`lighthouse/testing/e2e/`). `python -m
lighthouse.testing.e2e_path --link e2e/lighthouse` makes `e2e/lighthouse` a link to them, whichever Lighthouse is
installed; they load Playwright from the app's own `node_modules`. The steps:

1. `package.json`: `@playwright/test` as a dev dependency, at the version Lighthouse's `frontend/compositor/package.json` has. Then
   `npm install` and `npx playwright install chromium firefox webkit`.
2. `playwright.config.ts`: link the helpers as the config loads, and start the platform as its `webServer`:

   ```ts
   const PYTHON = process.env.LIGHTHOUSE_PYTHON || "python3";
   const PORT = Number(process.env.LIGHTHOUSE_E2E_PORT || 28100); // the app's own, below 32768 (above)
   execFileSync(PYTHON, ["-m", "lighthouse.testing.e2e_path", "--link", "e2e/lighthouse"]);
   export default defineConfig({
     testDir: "e2e",
     workers: 1,
     projects: [/* chromium, firefox, webkit */],
     webServer: { command: `${PYTHON} -m lighthouse.testing.serve --app . --port ${PORT}`,
                  url: `http://127.0.0.1:${PORT}/api/home`,
                  // stopped, not killed: it ends its platform and removes its home
                  gracefulShutdown: { signal: "SIGTERM", timeout: 60_000 } },
     // (optional: env: { LIGHTHOUSE_SERVE_SAY_LOGS: "1" } -- the end of its home's logs said on its output as it stops)
     use: { baseURL: `http://127.0.0.1:${PORT}` },
   });
   ```

3. `tsconfig.json`: `"preserveSymlinks": true`, so the type checker finds Playwright for the linked helpers.
4. `.gitignore`: `e2e/lighthouse`.
5. Specs import the helpers from the link:

   ```ts
   import { appFrame, appOrigin, expect, test } from "./lighthouse/test";
   import { CLAUDE, GATHERER, openActor } from "./lighthouse/home";
   ```

   `test` fails a test whose page threw, and closes the apps a test opened after it. `test.ts` also has `appOrigin`,
   `appFrame`, `closePanel`, `panelMenu`, `attachTo`, `fakePanelSocket`, `skipIn` and `fixmeIn`
   (a test that can't run in an engine, or a bug known there), `oneProcess` (called at a spec file's top: its tests in
   a Chrome that keeps every frame in the page's process, for tests whose own pointer crosses from one frame to another
   -- a row of the Sidebar's hovered, then its card -- which Playwright's pointer does not do across Chrome's processes,
   one an app), `caretAt`, `modKey`, `desktopApp` (the desktop app
   played in the page, for a panel's native pages: where the page asks them kept, a still picture sent, those drawn),
   and `holdCalls` (the calls a panel makes over its own connection, held by the test: what would message or start an
   actor -- the test home's actors have no terminal to type into -- answered by it, or refused, `throw new
   Refusal("busy", ...)`; the platform's answers to others changed on their way back):

   ```ts
   const held = await holdCalls(page, { "agents.send": (args) => ({ channel: args.channel }) });   // before it opens
   // ... the panel sends ...
   expect(held.map((c) => c.args.text)).toEqual(["hello"]);
   ```

   And the page's own connection (its WebSocket, `/_lighthouse/ws`: the system tier's calls, which the compositor makes)
   routed through the test, once for a page, from its start (`connection.ts`'s `pageRouted`, which `test` sets before
   the test runs and `fakePanelSocket` adds to too: two routes of one WebSocket do not combine) -- so a helper called
   once the page is open takes the connection it has open: `pageHomeAs` (the home the page follows, `home.watch`, and
   reads now, `home.read`, as the test makes it -- `{ still: true }`: held still from its first, as a load reads it,
   the platform's changes not handed on), `opensAs` (the page's opens of an app's instance, `apps.open`: answered by
   the test, passed on with arguments of its own, or as they came) and `appsListedAs` (its lists of the apps found and
   of a group's instances, `apps.list`, changed on their way back) -- or, for any other call, `pageRouted(page)`'s
   `calls`, `changes` and `replies`. The page reads no route of its own for these (`/api/home`, `/api/stream`,
   `/api/apps`): a test that faked them fakes the calls.

   ```ts
   await opensAs(page, (args, go) => {
     if (args.app !== "files" || args.folder) return false;               // passed on as it came
     go.pass({ ...args, folder: repo });                                  // passed on with a folder of the test's
     return true;
   });
   ```

   `home.ts` has the home's actors, `open` and `openActor`. `app-panels.ts` has `alone` (an app opened with no agent of
   its own) and `pickTheme` (the page's theme picked as the user picks it, in Settings: Lighthouse's own app).

   `tree.ts` fakes the list's tree -- one tree from the list's top, whatever group each thing in it is in: the home's
   `nodes` (folders, tasks, and the top's hidden mark) and `items` (the node each actor, by its channel, and each app
   window, as `app:<instance id>`, is under; none, the list's top). A test home's group is a folder of its name holding
   its actors: `sidebar.ts`'s `folderLine(page, GATHERER)` is its line, its "+" what starts things there. Its builders
   change a home, or a group's `apps.list` answer, in place: `inTask` (a task and what is in it), `inFolder` (a folder
   and what is filed in it, its own `group` for what starts in it) and `withNodes` (any nodes and items). `treeAs` puts
   the tree where the page reads it, before the page opens. The page reads it from the home it follows and from each
   group's `apps.list`, and keeps whichever was read later (by its `now`), so `treeAs` changes both. `treeNow` gives the
   tree as a change of it answers (`nodes`, `items`, `now`), for a test that answers a `tree.*` call itself; `treeCall`
   makes one on the platform as its page does (`tree.make`, `tree.move`, ...), for a test that arranges the real tree:

   ```ts
   import { appItem, inTask, treeAs } from "./lighthouse/tree";
   await treeAs(page, (tree) => inTask(tree, 99, [channel, appItem(instance)]));   // the two one task
   ```

6. Run: `LIGHTHOUSE_PYTHON=.venv/bin/python npx playwright test` (one engine: `--project=firefox`).

## In the app repository's CI

The app repositories' workflows (`.github/workflows/tests.yml` in each: Notes', the Browser's, ...) check Lighthouse out
beside the app, at `../lighthouse`, and set it up before the app's own steps -- on Python 3.11 or newer and Node 22 with
corepack enabled (pnpm):

```sh
pip install -e ../lighthouse                    # Lighthouse from its checkout (no extra: the platform is the TypeScript one)
(cd ../lighthouse && node build.mjs)            # the platform, its page, the panel kit and the shipped apps, built (the
                                             # workspace's packages installed from its lockfile first): what tests serve
pip install -e .
pnpm install --frozen-lockfile
pnpm exec playwright install --with-deps chromium firefox webkit
```

then the checks above: the Python tests, the conformance check, the panel lint (`python -m lighthouse.testing.lint_panels`)
and the browser tests (`LIGHTHOUSE_PYTHON=python pnpm e2e`). (Lighthouse installed from its repository's URL, as a wheel, has
the build in it: setup.py runs build.mjs as the wheel is made, where Node and pnpm are.) Lighthouse runs its own example
app's browser tests the same way: tests/apps/notepad, a package of its pnpm workspace for its Playwright alone (the
browser job's app-e2e step; DESIGN.md, "Testing").

## Running suites at once

Tests read the built panels in place (`apps/<name>/panel/dist`, served from the checkout). A build of a shipped app's
panel empties its `dist` first (apps/settings/panel's vite config has `emptyOutDir: true`), so a build that runs while
another suite reads the panels breaks that suite: Settings is read as broken (`panel/dist/index.html: no such file`),
and a recording taken then holds that. Build first, then run. Run Lighthouse's `python -m platform_conformance --record`
alone, with no other suite and no build running, and read its diff before committing it.

## What it does not cover

- An app that reaches the outside world (a web API) fakes it in its own tests. Its backend runs in a process of its own,
  so it reads where its fake is from its environment, which the platform passes on: Slack's names a fake Slack client
  (`SLACK_FAKE=<a .py file or module>:<class>`), Paper news's a file of arXiv's pages (`PAPER_NEWS_ARXIV`); each app's
  `playwright.config.ts` sets its own before the platform starts.
