# Lighthouse's first party apps

The apps Lighthouse ships with itself (DESIGN.md, "The end: Lighthouse as a platform, a compositor and apps"): Chat, the
Sidebar, Monitor, Groups, the Launcher, Notifications and Settings, as each moves out of the page. Here now:

- `chat/` -- Chat: every agent's pane (its panel in `chat/panel/`, its backend in `chat/backend/`).
- `settings/` -- Settings: ag's settings (config.toml), the page's look, the app manager and the machines Lighthouse
  reaches (adding and removing one: the machines service's work, lighthouse/core/machines), in a panel the page opens from
  its logo's menu (its manifest's [[links]]: a place in it), the home's own instance.
- `monitor/` -- the Monitor: every actor's latest turn, full screen, in the overlay slot (its panel in
  `monitor/panel/`), the home's own instance.
- `notifications/` -- Notifications: what wants the reader, popped up in the screen's corner (its panel in
  `notifications/panel/`), the home's own instance.
- `groups/` -- Groups: Manage groups -- who shares context with whom; merging, splitting, moving groups -- in the
  overlay slot (its panel in `groups/panel/`), the home's own instance.
- `launcher/` -- the Launcher: a new tab's page (a message box for a new actor, where it starts, the apps to open in the
  tab instead), in the new_tab slot (its panel in `launcher/panel/`), the home's own instance.
- `sidebar/` -- the Sidebar: the list of actors, or the rail, in the side slot (its panel in `sidebar/panel/`), the
  home's own instance; drawn in the list's column where the page asks for it (`?sidebar`; step 11, before its switch).
- `executor/` -- the Executor: agents' commands and file tools as an app's tools, on the machine its backend runs on
  (DESIGN.md, "Step 23", 4; its backend Python, `executor/`). Not found by any home yet: its manifest is
  `app.pending.toml` until phase 23.4 wires it in (renamed `app.toml` then), so no list shows it and nothing starts it.

Each is a folder of its own, `apps/<name>/`, as any app is: its manifest (`app.toml`), its panel, and -- Chat -- its
backend. A panel is a package of the front end's workspace (`apps/<name>/panel/`, pnpm-workspace.yaml): its source in
`src/`, built (vite) into `dist/` -- which its manifest's `[panel] entry` names, built with the page
(build.mjs's `panels()`), never committed -- linted, typechecked and tested with the
workspace, on the workspace's packages alone (@lighthouse/kit, ui, tokens, protocol). Lighthouse finds them last
(the installer's finding.py: none is taken over by an app of the same name); none can be uninstalled; the page keeps
them out of its menus of apps and its list's rows (the listing's `first_party`), and agents are told of one only if it
gives them something (a tool, instructions: tool_gateway.py's `on`). What sets them apart is where they are, nothing in them: an app read from its folder here is *first party*
(the installer's `finding.SHIPPED` and `first_party`, which lighthouse_interface's `capabilities.first_party` decides), the only
kind that may ask a capability of the system tier (`chat`, `home`, `organize`, `regroup`, `layout`, `config`,
`manage_apps`, `notifications`, `contributions`) -- versioned with Lighthouse itself, so built and tested in this repository -- or draw in
one of the screen's own places, its `[panel] slot` (`side`, `overlay`, `corner`, `new_tab`, `agent`: every agent's
pane, Chat's). Every home has them (the installer's `finding.SHIPPED`, on its search path), and none can be
uninstalled; those of the screen's own places are kept out of what the reader opens and what agents are given (the app
host's `offered`).

An app any home may install or not belongs in a repository of its own (github.com/ai-lighthouse-project/lighthouse-<app>), listed by
Lighthouse's index (`lighthouse/platform/index.toml`), never here. A test that needs a first party app puts its
folder in one `LIGHTHOUSE_FIRST_PARTY_APPS` names, never here.

A wheel ships this folder inside the package (`lighthouse/platform/apps/`, setup.py's build), where the
installer finds it once installed.

An app here whose backend is written in TypeScript keeps it as a package of the front end's workspace,
`apps/<name>/backend/` (listed in pnpm-workspace.yaml; laid out as tests/apps/memo is), its manifest's command `node
backend/dist/backend.mjs`. Its `build` runs with the page's (build.mjs, at the repository's root): `lighthouse` in
a checkout builds it when it is missing or older than its source, and a wheel's build before it copies this folder in --
so the wheel carries it built, and its `node_modules` stay behind. Chat's is the first (apps/chat/backend). So with a
panel built (Vite, as the page is): `apps/<name>/panel/`, a package too, built into its `dist/`, which its manifest's
`[panel] entry` names -- with the page (page_build.py's `panels`), and for the browser tests (frontend/compositor's
scripts/e2e.mjs) -- Chat's (apps/chat/panel), the Monitor's (apps/monitor/panel) and Groups' (apps/groups/panel). Its packages are the workspace's
(@lighthouse/kit, ui, tokens, protocol), never the page's own modules.
