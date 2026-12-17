# @lighthouse/app: an app's backend in TypeScript

What an app's backend written in TypeScript (or JavaScript) is made with, as `lighthouse_app` is a Python one's
(`lighthouse/sdk/README.md`, the guide this one follows: the manifest, the panel, capabilities, the system tier
and versions are the same for both, and said there). The backend is a plain Node program that talks to Lighthouse over its
stdin and stdout, the protocol the interface specifies (`lighthouse/platform/protocols/README.md`), on the protocol's core
the panel kit and the page share (`@lighthouse/protocol`).

The example is Memo, Lighthouse's test app for it (`tests/apps/memo/`): Notepad's backend, ported. Copy its layout to
start an app.

```
memo/
  app.toml                the manifest: [backend] command = ["node", "dist/backend.mjs"]
  package.json            its dependencies (@lighthouse/app among them) and its build
  build.mjs               src/main.ts and all it imports bundled into dist/backend.mjs
  src/backend.ts          setup(lighthouse): what it answers
  src/main.ts             the program: connect, setup, run
  src/backend.test.ts     its unit tests (FakeLighthouse)
  panel/index.html        the panel, as any app's
  dist/backend.mjs        what is built: what runs
```

## The backend

```ts
// src/backend.ts
import path from "node:path";
import { ToolResult, type Lighthouse } from "@lighthouse/app";

export function setup(lighthouse: Lighthouse): void {
  // a test calls it with FakeLighthouse's object
  lighthouse.instances.onOpen((here) => ({ title: path.basename(here.instance.folder || "") || "Memo" }));

  lighthouse.tools.handle("add", async (here, args, caller) => {
    // here = lighthouse.at(the instance the call is on)
    await here.events.insert([
      { type: "memo.added", payload: { text: args.text }, properties: { by: caller.channel || "user" } },
    ]);
    await here.panels.tell({ said: "kept" }); // to every open panel of the instance
    return "kept"; // text, JSON, a ToolResult, or ToolResult.error(...)
  });

  lighthouse.agents.onAttached(async (here, channel) => {
    await here.agents.tell("The memo holds: ...", { channel }); // into that agent's context
  });

  lighthouse.requests.get("count", async (here) => ({
    // its panel's lighthouse.request("count")
    notes: (await here.events.read(["memo.added"])).length,
  }));
}
```

```ts
// src/main.ts: what its manifest's command runs, built
import { connect } from "@lighthouse/app";
import { setup } from "./backend.ts";

const lighthouse = await connect(); // the hello; every later connect() gives the same object
setup(lighthouse);
await lighthouse.run(); // served until the platform closes the connection
// what follows run() is the program's cleanup
```

The platform starts it when it is first needed, in the app's folder, and restarts it if it dies. A handler's call
that arrives before `lighthouse.run()` waits for it, so everything `setup` registers is there first. Handlers may be async;
each call is answered on its own, so a call made while another waits (the app asking Lighthouse while Lighthouse waits for its
tool's answer) is answered meanwhile. Once `run()` resolves, let go of what keeps the process alive (a server, an
interval: `unref()` a timer that should not) so it ends; the platform ends it 5 s after closing its stdin otherwise.

A backend the platform holds through a supervisor (step 23) may be attached again mid-session, after a dropped stream
to it: the SDK takes the platform's reattach hello itself (the interface's README, "The wire") -- each call waiting
rejects with `Gone`, each stream ends, and the app's handlers and state go on as they were; its first hello says it
takes one (`reattach: true`).

Its stdout belongs to the protocol. Importing `@lighthouse/app` in a process the platform started takes stdin and stdout
for the protocol at once: from then on `console.log` -- yours, a library's, a child process's given the process's
stdout -- goes to its log (`<home>/apps/memo/log`). Its child processes inherit neither the connection nor
the platform's mark (`LIGHTHOUSE_APP`): a child that imports `@lighthouse/app` is not an app, and its `connect()` rejects
with a `LighthouseError` of kind `not_started` (test an app with `FakeLighthouse`). A test harness's fixed clock reaches it as
a Python app's (`LIGHTHOUSE_CLOCK_BEHIND`: `Date.now()` and `new Date()` held back).

**An app Lighthouse did not start** (DESIGN.md, step 28). The same program, run by you -- from a terminal, as a desktop
app's backend, on another machine -- connects to the Lighthouse it finds and works as an installed app does: its tools
reach agents, its instance is listed, it records events and messages agents.

```ts
const lighthouse = await connect({ group: "research" }); // its manifest: ./app.toml (or `manifest`)
```

- **Where Lighthouse is:** `url`, else `LIGHTHOUSE_URL`, else the home's `run/address.json` (`$LIGHTHOUSE_HOME`'s if set, else
  `~/.lighthouse`'s), read again each time it connects.
- **Who it is:** its folder's `app.toml` (`manifest`: the data, a file or a folder; or `LIGHTHOUSE_MANIFEST`), its group
  (`group`, `LIGHTHOUSE_GROUP`), the folder of the list its window is filed in as it first opens (`place`,
  `LIGHTHOUSE_PLACE`), and (1.8) whether it has a window of its own (`window`) and how Lighthouse starts it (`launch: true`:
  as this process was started).
- **Lost, it connects again,** waiting longer each time, its instance the same and its handlers kept. Meanwhile its
  calls reject with `Gone`, `lighthouse.connected` is false, and `lighthouse.events.on` followers wait. `lighthouse.close()`
  ends it, and `run()` returns. Until then the process runs on, connected or not.
- **Its `[[schedules]]` run on its own clock** (the platform runs none of a connected app's), and a `Response.fileAt`
  is sent as its bytes, since Lighthouse may be on another machine.
- **Its `[panel]` opens in Lighthouse's page** (protocol 1.9) as an installed app's does: the library answers the
  platform's `panel_file` from its panel's folder (the `[panel] entry`'s, beside its app.toml; nothing outside it).

**Calls.** `lighthouse.at(instance)` (`here`) has every call of the definition for that instance, named `<part>.<what>` as
the panel's are (camelCase: `here.docs.clearZone`), typed from the definition (`src/calls.gen.ts`, generated by `pnpm
gen:app`; `pnpm check:app` fails when it is stale): its required parameters in order, its optional ones in an object
after them, a promise of its answer -- or, for a call a stream answers, a `LighthouseStream` (`for await`, `.on(fn)`,
`.close()`):

```ts
await here.agents.send(channel, "hi");
const rows = await here.events.read(["memo.added"], { after: 10, limit: 50 });
await here.notices.send("Done", { text: "the build passed", show: ["ag", "system"] });
for await (const { channel, state } of here.agents.states()) draw(channel, state);
```

The unbound `lighthouse` has what belongs to the app as a whole: `instances.list()`, `data.folder()`, `data.home()`,
`settings.get()`, `events.on(...)`, `lighthouse.app`, `lighthouse.label`, `lighthouse.protocol` and `lighthouse.has("<call>")`.
`lighthouse.at(id)` (an instance's id, rather than one of `instances.list()`'s) is a promise of it, looked up.

A refusal rejects with a `LighthouseError` of its kind, each a class: `Refused`, `NotFound`, `Invalid`, `Gone`; `Busy` is
a `Refused` that may pass later (an agent's terminal busy). Retry those, and not the others:

```ts
import { Busy } from "@lighthouse/app";
try {
  await here.agents.send(channel, text);
} catch (e) {
  if (e instanceof Busy) later(channel, text);
  else throw e;
}
```

**Handlers.** Each registration is a call on the unbound object, giving back the function:

| Registration                                                                                   | Called as                                                                                                                                                           |
| ---------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `lighthouse.tools.handle(name, fn)`                                                            | `fn(here, args, caller)` -> a ToolResult, text or JSON (nothing: "done"). `caller.channel` is the agent's; null for the user, from the panel, `caller.panel` its id |
| `lighthouse.agents.onAttached(fn)`, `onDetached`                                               | `fn(here, channel)`                                                                                                                                                 |
| `lighthouse.instances.onOpen(fn)`                                                              | `fn(here, args)` -> `{title?, data?}`                                                                                                                               |
| `lighthouse.instances.onClose(fn)`, `onSleep`                                                  | `fn(here)`                                                                                                                                                          |
| `lighthouse.instances.onFolded(fn)`                                                            | `fn(here, was, title)`                                                                                                                                              |
| `lighthouse.requests.get(path, fn)`, `post(path, fn, {raw})`, `route(method, path, fn, {raw})` | `fn(here, data, values, request)`: the panel's requests (below)                                                                                                     |
| `lighthouse.requests.handle(fn)`                                                               | `fn(here or null, request)`: any request no route takes                                                                                                             |
| `lighthouse.panels.onOpen(fn)`, `onClose`                                                      | `fn(here, panel)`                                                                                                                                                   |
| `lighthouse.settings.onChange(fn)`                                                             | `fn(settings)`                                                                                                                                                      |
| `lighthouse.events.on(types, fn, {channel, after})`                                            | `fn(here, event)`: each event of each open instance, as it comes; `here.events.on(...)` one instance's                                                              |
| `lighthouse.schedules.on(name, fn)`                                                            | `fn(due)` -> seconds until a retry, or nothing                                                                                                                      |
| `lighthouse.commands.handle(name, fn)`                                                         | `fn(target)` -> its own answer (1.4: a `[[commands]]` the user picked, on `target`)                                                                                 |
| `lighthouse.edits.guard(fn)`                                                                   | `fn(here, path, caller)` -> why the agent must not edit it, or nothing (capability `edit_guard`)                                                                    |
| `lighthouse.native.onLink(fn)`                                                                 | `fn(link)` -> what takes each message from the desktop app (capability `native_view`)                                                                               |
| `lighthouse.takesOver(fn)`                                                                     | `fn(instance)` -> how much it wants an instance of an app it `replaces`                                                                                             |

A handler that throws a `LighthouseError` answers with its kind (a tool's reaches its agent as an error result); any other
error too, as kind "error", its stack in the app's log.

**Telling agents.** `here.agents.tell(text, { channel, source, author, timestamp, id })`, as the Python guide says:
capability `context`.

**Jobs.** (1.19) `await here.agents.job(text, { name, model, kind, fields, timeout })` runs work the app does on its own
on a new agent of the instance's own, as the Python guide says: started, waited for until its turn is over, closed ->
`{ channel, ended, status }`, `ended` "done", "timeout" (`timeout` in seconds), "failed" or "gone".
`here.agents.close(channel)` closes one of the instance's own agents; any other is refused. Capability
`message_agents`. The fake says a started agent is "starting" until the test ends its turn (`fake.setState(channel,
{ status: "idle", turn_over: true })`) and lists what was closed in `fake.agentsClosed`.

## The panel's requests

Routes, one function a method and path, JSON in and out:

```ts
import { Invalid, Response } from "@lighthouse/app";

lighthouse.requests.get("notes/<n>", (here, query, { n }) => ({ n: Number(n) })); // "<name>" a segment; "<rest...>" the rest
lighthouse.requests.post("remind", (here, body: { after?: number }, values, request) => {
  // POST: the JSON body
  if (typeof body.after !== "number" || body.after < 0) throw new Invalid("after: seconds"); // 400 {"error": "invalid", ...}
  return { in: body.after, panel: request.panel };
});
lighthouse.requests.post("image", (here, data: Uint8Array) => keep(data), { raw: true }); // the body's bytes as they came
```

A route returns JSON, or a `Response`. Throwing `Invalid` answers 400, `Refused` 403, `NotFound` 404, `Busy` 409, and
any other `LighthouseError` 500, each as `{"error": kind, "message"}`; a body that is not JSON (and not `raw`) is 400 before
the function runs. Answers that are not JSON:

- `Response.fileAt(path, { mediaType, filename, download, root })`: a file on disk the platform serves itself, ranges
  and all, from the folders the app may serve.
- `Response.stream(items)`: frames, each `[head, data]` (a JSON object, and a `Uint8Array` or null), `{head, data}`, or
  a head alone; `items` any iterable or async iterable (a generator). The panel reads them with `lighthouse.stream(path)`.
- `Response.events(items)`: server-sent events, each `[name, value]`. `Response.chunks(items)`: a body piece by piece.
- `Response.json(value, status)`, `Response.text(text)`, `Response.error(kind, message)`.

## Testing

- **Unit tests:** `@lighthouse/app/testing`'s `FakeLighthouse` connects the app, in the test's process, to an in-memory
  platform that answers every call of the definition, checks each against the app's manifest as the platform does
  (the protocol's capability check, which the interface's test vectors pin), and records what the app did -- over the
  protocol itself, through a pair of pipes:

  ```ts
  import { FakeLighthouse } from "@lighthouse/app/testing";
  import { setup } from "./backend.ts";

  const fake = await FakeLighthouse.start(setup, { folder: FOLDER }); // its app.toml: what it may call
  const inst = await fake.open({ folder: FOLDER });
  assert.equal(await fake.text(inst, "add", { text: "milk" }, "c1"), "kept: milk");
  assert.deepEqual(fake.events("memo.added"), [{ text: "milk" }]);
  await fake.attach(inst, "c1"); // its agents.onAttached told
  await fake.attach(inst, "c2", true); // (1.18) one the app made: agents.list says it is its own
  assert.deepEqual(await fake.json(inst, "GET", "count"), [200, { notes: 1 }]);
  const panel = await fake.panelOpen(inst); // its panels.onOpen: the panel's id
  await fake.request(inst, "POST", "remind", { body: { after: 5 }, panel }); // a Response; a stream's `items`
  await fake.setSettings({ remind_after: "30" }); // its settings.onChange told
  await fake.close();
  ```

  It drives every handler (`open`, `close`, `sleep`, `folded`, `attach`, `detach`, `tool`, `text`, `request`, `json`,
  `guard`, `scheduled`, `takesOver`, `native`, `panelOpen`, `panelClose`, `setSettings`, `endSubscriptions`, `reattach`, 1.4's
  `command`) and
  records and answers as the Python one does (`rows`, `told`, `notices`, `sent`, `calls`, `refused`; `states`,
  `settings`, `answers`; the system tier's agent's pane, `fake.pane`, for one of Lighthouse's own apps). Its options:
  `folder` or `manifest` (`manifestOf(data)`), `data`, `home`, `docs`, `calls`.

- **Conformance:** `python -m lighthouse_app.conformance --app . -- node dist/backend.mjs`.
- **Against a real platform, and in a browser:** as any app (the Python guide's "Testing"): `lighthouse.testing`
  runs its manifest's command. Lighthouse's own: `tests/test_app_node.py` and `frontend/compositor/e2e/app-node.spec.ts`.

## Building, installing, running

A TypeScript app's backend runs as **one built file**: its build bundles its program and everything it imports --
`@lighthouse/app` and any other dependency -- into one ES module for Node, and its manifest's command runs that file:
`command = ["node", "dist/backend.mjs"]`, in the app's folder, on the Node found on PATH (22 or newer). Memo's
`build.mjs` is a dozen lines of rolldown; any bundler that targets Node will do.

So installing a TypeScript app installs nothing for it -- no `npm install`, no install scripts, no network: the folder
copied (its `node_modules`, if any, left behind: they are its build's) holds all it runs on. An app's repository keeps
its built file in it (or a release does) for that reason. A dependency that cannot be bundled -- a native addon -- is
not supported yet. A Python app gets its own environment as it is installed (the Python guide's "Installing"); a
TypeScript one needs none.

The SDK speaks the protocol's major, checked in the hellos; a newer minor's call is checked with `lighthouse.has(...)`.
For now it is a package of Lighthouse's workspace (`workspace:*` for an app in this repository); an app outside it builds
against a checkout of it.

## The system tier

One of Lighthouse's own apps (first party: shipped in its `apps/`) reaches the system tier through
`@lighthouse/app/system`, typed apart so no other app's types show it:

```ts
import { system } from "@lighthouse/app/system";
const pane = system.at(here);
for await (const item of pane.agents.view(channel)) draw(item);
```

Its backend makes them bound to no instance too -- `system.of(lighthouse)`, each call naming its agent's `group` -- as
an app whose panels are bound to none (Chat's: every agent's pane) must. Any other app is refused each call, as the
Python guide says.
