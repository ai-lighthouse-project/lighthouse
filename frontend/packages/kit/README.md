# @lighthouse/kit: the panel kit

What every app's panel is built with, served by Lighthouse to each panel on its own origin at `/_lighthouse/` (DESIGN.md,
"Apps: the contract"), and a fake Lighthouse for a panel's unit tests.

| File                                        | What it is                                                                                                                                                                                                                                                                              |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/lighthouse.js`                         | the `lighthouse` object a panel connects with (`await Lighthouse.connect()`), built on the protocol's core (`@lighthouse/protocol`: the definition's calls, the connection, streams, bytes) and bundled by `build.mjs` into `/_lighthouse/lighthouse.js`; its doc comment is its manual |
| `lighthouse.d.ts`, `lighthouse-system.d.ts` | its declarations, public and the system tier's (`lighthouse.system`, Lighthouse's own apps' alone), generated from the interface's definition by `scripts/gen-kit.mjs` (`pnpm gen:kit`; `pnpm check:kit` fails when they are stale)                                                     |
| `src/kit.js`, `kit.d.ts`                    | `agKit`, the panel library (`/_lighthouse/kit.js`)                                                                                                                                                                                                                                      |
| `kit.css`                                   | the theme's colours, made from `@lighthouse/tokens` by `build.mjs`                                                                                                                                                                                                                      |
| `src/testing.ts`                            | `FakeLighthouse`, below (`@lighthouse/kit/testing`)                                                                                                                                                                                                                                     |
| `src/snapshot.ts`                           | a first party panel in a snapshot (`@lighthouse/kit/snapshot`'s `snapshotConnect`): no server, so the panel's snapshot build connects to a `FakeLighthouse` fed the snapshot's home, what it asks of the page asked of the snapshot's page (its `SnapshotHost`) -- the Sidebar's        |

`node build.mjs` builds what is served into `lighthouse/platform/panel_kit/` (the page's build runs it). The page's
own client (the compositor's `core/lighthouse/lighthouse.ts`) is built from the same tables and connection as `lighthouse.js`.

## FakeLighthouse: a panel's unit tests

`FakeLighthouse` is an in-memory `lighthouse`: the same calls and types a panel's object has -- the public contract's and the
system tier's, built from the definition's tables as `lighthouse.js`'s are -- for the unit tests of a panel's code and of
a feature of the page written against the interface (the page's features move into frames one by one: ported first,
DESIGN.md's plan, step 3). The Python one, for an app's backend, is `lighthouse_app.testing.FakeLighthouse`.

```ts
import { FakeLighthouse } from "@lighthouse/kit/testing";

const fake = new FakeLighthouse({
  manifest: { name: "notes", label: "Notes", capabilities: { notify: true }, events: [{ name: "notes.added" }] },
  attached: ["c1"],
});
const lighthouse = fake.lighthouse; // what the panel's code is given: typed LighthouseFirstParty
fake.answers["agents.list"] = [{ channel: "c1", name: "Ada" }]; // a call's answer: a value,
fake.answers["agents.state"] = ({ channel }) => ({ status: "running" }); // or fn(args) -> it (thrown: refused)
await runThePanel(lighthouse);
fake.made("notices.send"); // [{title, text, ...}]: each call's args, in order
fake.calls; // [{call, args}]: every call, as the definition names it
fake.refused; // [{call, kind, message}]: what the platform would have refused
```

**Each call is checked as the platform checks it**: the protocol's capability check (`@lighthouse/protocol`'s
`check`), which the interface's test vectors (`lighthouse/platform/protocols/vectors/capabilities.json`)
pin as they pin the server's -- the manifest's capabilities, the agents attached, the call's arguments and types, the
system tier refused to an app not first party. A refused call rejects with a `LighthouseError` of its kind (`refused`,
`invalid`, `not_found`), as it would in a panel. Its options:

| Option       |                                                                                                                                                                                                                                           |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `manifest`   | the app's app.toml as data (`name`, `label`, `capabilities`, `events`). None: Lighthouse's own app asking every system capability, first party. `null`: every call allowed, its arguments still checked                                   |
| `firstParty` | whether the app comes with Lighthouse: the system tier's need                                                                                                                                                                             |
| `instance`   | the instance its panel shows (`lighthouse.instance`: app, label, group "g", id "i1", ...); `null` for none -- the page's own client is bound to no instance                                                                               |
| `attached`   | the channels of the agents attached to it (`agents.attach` and `detach` change `fake.attached`)                                                                                                                                           |
| `calls`      | the calls served, as the platform's hello lists them (`lighthouse.has`); any other refused as none here (`not_found`). Default: every public call a panel makes, and the system tier's of the system capabilities it asks, if first party |
| `answers`    | each call's answer, by its definition name; also `fake.answers[...] = ...` as the test goes                                                                                                                                               |

**Answers by default**, where the test gives none: `agents.attached` the agents attached; `agents.state` an idle
agent; `events.insert` kept in `fake.rows`, which `events.read` and `events.subscribe` give back (so `lighthouse.events.on`
works); `notices.send` an id; `settings.get` `fake.settings`; the system tier's `config.look` the look as asked (else
"system", "acting"), `notify.leave` "default"; any other call what its definition says it answers, empty (`null`,
`{}`, `[]`, `""`, `0`, `false`). `lighthouse.request(path)` rejects unless `fake.answers.request` answers it
(fn({path, body, options})).

**Streams** are the test's to push into: each stream a call opens is kept, its args recorded.

```ts
const s = lighthouse.system.agents.terminal("c1", 80, 24, { open: true }); // as the panel opens it
fake.stream("agents.terminal").args; // {channel: "c1", cols: 80, rows: 24, open: true}: the newest open
fake.push("agents.terminal", { data: bytes, at: 3, reset: true }); // an item to each open stream of the call
fake.stream("agents.terminal").end(failure("gone", "...")); // ended by Lighthouse's side (failed, or not)
fake.streams("agents.terminal")[0].closed; // true once either side ended it
fake.onStream("agents.view", (s) => s.push(view)); // each as it opens
```

A stream's answer (`answers[call]`) is its first item, or fn(args, stream), which pushes its items itself; `ui.theme`,
`ui.selection`, `ui.mode` and the system tier's `layout.watch` (nothing shown, the page in front) give what is now
first, as the page does.

**Handlers** the panel registers are driven as Lighthouse calls them: `fake.tool(name, args, caller)` (its result,
`{content, isError}`), `fake.intent(kind, data)`, `fake.link(form, values, part)`, `fake.noticeOpened(where, id)`,
`fake.setSettings(values)` (kept, and `settings.onChange` told), `fake.dropOn(item, x, y)` (1.4: something dropped
on the panel -- its `ui.onDrop` handler's answer, whether it took it). `lighthouse.ui.followPress` is the kit's own, as it
is (the panel's window's pointer events); `fake.released()` (1.4) is the page's word that the button went up where the
frame never heard it, which ends every press it follows.

**The connection** goes as a platform restarting takes it: `fake.drop()` ends each open stream "gone" and fails every
call so; `fake.reopen()` opens it again, and what waits for that is told (`events.on` subscribed again from its
place). A panel's (or a ported feature's) reconnecting is tested so.

The fake runs wherever the panel's tests do (Vitest, jsdom or Node): `@lighthouse/kit/testing` from this workspace.
