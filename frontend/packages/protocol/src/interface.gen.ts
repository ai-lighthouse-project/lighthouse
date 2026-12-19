// The interface's data (lighthouse/platform/protocols/) the protocol's readers read: the manifest's
// (manifest.ts), its schedules' (schedules.ts) and the contribution points' (contributions.ts) -- generated from it by
// frontend/packages/protocol/scripts/gen-interface.mjs: `pnpm gen:interface` writes it again, and `pnpm
// check:interface` fails when it is stale (as interface.test.ts does). Not edited by hand.

/** data/manifest.schema.json: app.toml's format, as JSON Schema. */
export const MANIFEST_SCHEMA = {
  $schema: "https://json-schema.org/draft/2020-12/schema",
  $id: "https://github.com/ai-lighthouse-project/lighthouse/lighthouse/platform/protocols/manifest.schema.json",
  title: "An app's manifest (app.toml)",
  description:
    "app.toml's format, as its TOML parses: its tables and keys, their types, enums and defaults. A key not here is refused, not read past. What no schema can say -- a check across keys or against the app's folder -- is a rule every implementation applies besides (README.md, \"The manifest\"), and vectors/manifest.json pins both. `default` is what a key absent means.",
  type: "object",
  required: ["name"],
  additionalProperties: false,
  properties: {
    name: {
      description:
        "The app's name: what its tools and event types start with, its panel's origin and its folder. `apps`, `platform`, `agents` and `actors` are the platform's own: the tools agents are given (apps_list, platform_ls, agents_send) and, `agents` (`actors` before the rename), links to agents (ag://agents/<id>)",
      $ref: "#/$defs/app_name",
      not: { enum: ["apps", "platform", "agents", "actors"] },
    },
    label: { type: "string", description: "What the user sees it called (default: its name)" },
    version: { type: "string", default: "0" },
    description: { type: "string", default: "" },
    instances: {
      description:
        "How many instances there are: one per group, one per folder, one per git checkout, one per git repository (its worktrees share it), or any number",
      enum: ["one", "per-folder", "per-checkout", "per-repository", "many"],
      default: "one",
    },
    access: {
      description:
        'Who may use an instance: the agents in its task, or every agent of its group (a coordinator agent: every instance of the groups it is over, either way); (1.13) "all": every agent, whatever its group or task -- its tools offered to and its instructions told to every agent -- an app that comes with Lighthouse\'s alone',
      enum: ["task", "group", "all"],
      default: "task",
    },
    exact_tool_names: {
      description:
        "(1.14) true: agents see each of its tools by its name as written, not <app>_<name> -- an app that comes with Lighthouse's alone (the platform's own tools, as an app: apps_list, actors_save); a name another app's tool has, one of the platform's own (lighthouse_exec, an agent call), or one starting with another app's name and _, is refused",
      type: "boolean",
      default: false,
    },
    offer: {
      description: 'The older name of `access`: "always" is "group", "attached" is "task"',
      enum: ["always", "attached"],
      deprecated: true,
    },
    on_task: {
      description:
        'What adding the app to an actor or a task does: "join" (put in the task, its agents attached), "folder" (opened at the actor\'s directory, beside the task), "no" (not added). Default: "join" for access "task", "no" for "group" -- which is in no task, so never "join"',
      enum: ["join", "folder", "no"],
    },
    instructions: { type: "string", description: "What agents are told of it", default: "" },
    instructions_file: {
      type: "string",
      description: "Its instructions in a file of its folder, in place of `instructions`",
    },
    agent: {
      description:
        "Whether it can be opened with an agent of its own, and that agent's name ({app}: its label; {folder}: the instance's folder's name)",
      type: "object",
      additionalProperties: false,
      properties: {
        offered: { type: "boolean", default: false },
        start: { type: "boolean", description: "The older name of `offered`", deprecated: true },
        name: { type: "string", default: "{app} · {folder}" },
      },
      not: { required: ["offered", "start"] },
    },
    agents: {
      description:
        "(1.17) The agents it has: one made for each as an instance of it opens -- the instance's own, named as it says ({app}: its label; {folder}: the instance's folder's name), started once something messages it -- besides the one `agent` offers",
      type: "array",
      items: { $ref: "#/$defs/own_agent" },
      default: [],
    },
    asked: {
      description:
        "What an agent was asked, when the app writes its messages: in a message holding `when`, the first group of `pattern` (a regular expression; a second group where in the app it came from, a third which item it is about), else `otherwise`",
      type: "object",
      additionalProperties: false,
      properties: {
        when: { type: "string", default: "" },
        pattern: { type: "string", format: "regex", default: "" },
        otherwise: { type: "string", default: "" },
      },
    },
    messages: {
      description:
        "(1.10) The messages of its own it sends its agents (not the user's words it carries): each a `kind` it names in what it sends (a context_stream note's `said`), drawn in Chat by its `shape` -- a notice, one quiet line: `line`, each {field} filled from the message's fields as plain text -- and opened, clicked, at `open` (an ag:// link, its {field}s filled too)",
      type: "array",
      items: { $ref: "#/$defs/message" },
      default: [],
    },
    mark: {
      type: "string",
      description: "An SVG in its folder: its mark on its menu entry, and on the agent it started",
    },
    backend: {
      description:
        "Where its backend runs: `command`, a process of its own speaking the protocol over its stdin and stdout (\"python\" first: the app's own environment's, else Lighthouse's); or `python`, a \"module:Class\" in the host's process. Neither: an app whose tools its panel answers",
      type: "object",
      additionalProperties: false,
      properties: {
        python: { type: "string", pattern: "^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$" },
        command: { type: "array", items: { type: "string" }, default: [] },
      },
      not: { required: ["python", "command"], properties: { command: { minItems: 1 } } },
    },
    panel: {
      type: "object",
      required: ["entry"],
      additionalProperties: false,
      properties: {
        entry: { type: "string", description: "Its page, a file of its folder" },
        compact: {
          type: "boolean",
          default: false,
          description: "(1.3) It draws a small form of its own when minimized (ui.mode, ui.compact_height)",
        },
        popups: {
          description: "(1.3) The popups it opens (ui.popup): each its entry's own page, in a frame of its own",
          type: "array",
          items: { $ref: "#/$defs/part" },
          uniqueItems: true,
          default: [],
        },
        slot: {
          description:
            '(1.4) Where it draws: "panel" (the default: a panel of a task, as any app\'s), or one of the screen\'s own places, each a first party app\'s alone, one app each but the overlay -- "side" (the column at the left: the Sidebar), "overlay" (over the whole screen while it is open, one of its apps at a time: Monitor, Groups), "corner" (the bottom right corner, as tall as it asks: Notifications), "new_tab" (a new tab\'s page: the Launcher), "agent" (every agent\'s pane, one panel a pane, bound to no instance: Chat)',
          enum: ["panel", "side", "overlay", "corner", "new_tab", "agent"],
          default: "panel",
        },
      },
    },
    tools: { type: "array", items: { $ref: "#/$defs/tool" }, default: [] },
    tools_file: {
      type: "string",
      description:
        "Tools written by a build: a JSON list of [[tools]]' tables, in a file of its folder, after those listed",
    },
    events: { type: "array", items: { $ref: "#/$defs/event" }, default: [] },
    pollers: { type: "array", items: { $ref: "#/$defs/poller" }, default: [] },
    context_source: { $ref: "#/$defs/context_source" },
    executor: {
      description:
        "(1.6) Its role as an executor: it serves agents' machine tools -- commands, files, search, ports (DESIGN.md, step 23). Its tools are offered to no agent by name: only the harnesses' translations call them, each to the executor of the agent's task, else the agent's own. It may insert `file_touched` (with the `context` capability) into its caller's channel. An empty table: the role is all it says",
      type: "object",
      additionalProperties: false,
      properties: {},
    },
    handles: { type: "array", items: { $ref: "#/$defs/handles" }, default: [] },
    links: { type: "array", items: { $ref: "#/$defs/link" }, default: [] },
    remote_links: {
      description:
        "(1.27) Where links clicked in the conversation of an agent on another Lighthouse open. Agent-first prefers the agent's Lighthouse and falls back to the reader's. Local-new opens a fresh instance on the reader's Lighthouse.",
      enum: ["agent-first", "local-new"],
    },
    dock_actions: { type: "array", items: { $ref: "#/$defs/dock_action" }, default: [] },
    schedules: { type: "array", items: { $ref: "#/$defs/schedule" }, default: [] },
    capabilities: { $ref: "#/$defs/capabilities" },
    replaces: {
      description:
        "Apps it takes the place of: an instance of one of them is taken over by this one, as its backend says",
      type: "array",
      items: { $ref: "#/$defs/app_name" },
      default: [],
    },
    lighthouse: {
      description:
        'The protocol version it needs, "<major>.<minor>" ("": none): refused by a Lighthouse speaking another major or an older minor',
      type: "string",
      pattern: "^([0-9]+\\.[0-9]+)?$",
    },
    folded: {
      type: "string",
      default: "",
      description:
        "What it does with a group's instance when that group is merged into another, one sentence ({from}, {to})",
    },
    settings: { type: "array", items: { $ref: "#/$defs/setting" }, default: [] },
    commands: { type: "array", items: { $ref: "#/$defs/command" }, default: [] },
    menus: { type: "array", items: { $ref: "#/$defs/menu" }, default: [] },
    badges: { type: "array", items: { $ref: "#/$defs/badge" }, default: [] },
    status: { type: "array", items: { $ref: "#/$defs/status_item" }, default: [] },
  },
  allOf: [
    { not: { required: ["access", "offer"] } },
    {
      not: {
        required: ["instructions", "instructions_file"],
        properties: { instructions: { minLength: 1 }, instructions_file: { minLength: 1 } },
      },
    },
    {
      if: {
        anyOf: [
          { required: ["access"], properties: { access: { const: "group" } } },
          { required: ["offer"], properties: { offer: { const: "always" } } },
        ],
      },
      then: { properties: { on_task: { not: { const: "join" } } } },
    },
    { if: { required: ["handles"], properties: { handles: { minItems: 1 } } }, then: { required: ["panel"] } },
    { if: { required: ["links"], properties: { links: { minItems: 1 } } }, then: { required: ["panel"] } },
    {
      if: { required: ["dock_actions"], properties: { dock_actions: { minItems: 1 } } },
      then: { required: ["panel"] },
    },
    {
      if: { required: ["schedules"], properties: { schedules: { minItems: 1 } } },
      then: {
        required: ["backend"],
        properties: {
          backend: {
            anyOf: [{ required: ["python"] }, { required: ["command"], properties: { command: { minItems: 1 } } }],
          },
        },
      },
    },
    {
      if: { required: ["commands"], properties: { commands: { minItems: 1 } } },
      then: {
        required: ["backend"],
        properties: {
          backend: {
            anyOf: [{ required: ["python"] }, { required: ["command"], properties: { command: { minItems: 1 } } }],
          },
        },
      },
    },
    {
      if: { required: ["replaces"], properties: { replaces: { minItems: 1 } } },
      then: {
        required: ["backend"],
        properties: {
          backend: {
            anyOf: [{ required: ["python"] }, { required: ["command"], properties: { command: { minItems: 1 } } }],
          },
        },
      },
    },
  ],
  $defs: {
    app_name: { type: "string", pattern: "^[a-z][a-z0-9_]{0,23}$" },
    part: {
      description:
        "A tool's own name, a popup's, a poller's, a setting's; the part of an event type's name after \"<app>.\"",
      type: "string",
      pattern: "^[a-z][a-z0-9_]*$",
    },
    property_name: { type: "string", pattern: "^[A-Za-z_][A-Za-z0-9_]*$" },
    config_key: { type: "string", pattern: "^([A-Za-z_][A-Za-z0-9_-]*\\.[A-Za-z_][A-Za-z0-9_-]*)?$" },
    tool: {
      description: "A tool agents call, as MCP describes one: agents see it as <app>_<name> (64 characters at most)",
      type: "object",
      required: ["name", "description"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        description: { type: "string" },
        input_schema: {
          description:
            "The JSON Schema of its arguments; `instance` is the host's (which instance, for an agent attached to more than one) -- a rule beyond this schema: (1.14) an app for every agent's, which has one, may take it as its own",
          type: "object",
          required: ["type"],
          properties: { type: { const: "object" }, properties: { type: "object" } },
          default: { type: "object", properties: {} },
        },
        handled_by: { enum: ["backend", "panel"], default: "backend" },
        respond: {
          description:
            "(1.13) false: a tool no app answers -- the platform checks a call's arguments against its input_schema and answers `reply` itself, and the app learns of each call from the caller's records. It needs no [backend] or [panel] and takes no `instance`",
          type: "boolean",
          default: true,
        },
        reply: {
          description: "(1.13) What the platform answers a call of a tool with no response (`respond` false)",
          type: "string",
          default: "Done.",
        },
        waits: {
          description:
            "(1.15) a tool that waits (an app that comes with Lighthouse's alone): the name of its number argument saying how many seconds it may wait -- the platform bounds one call at 600 s (another call waits on), gives it that long, and, as it stops, answers it cut short rather than cutting it off",
          type: "string",
        },
      },
    },
    event: {
      description:
        "An event type of its own, \"<app>.<what>\", as ag's EventType says one; the host's properties (app, instance, channel) are every app event's, not declared",
      type: "object",
      required: ["name"],
      additionalProperties: false,
      properties: {
        name: { type: "string", pattern: "^[a-z][a-z0-9_]{0,23}\\.[a-z][a-z0-9_]*$" },
        properties: {
          type: "array",
          default: [],
          items: {
            oneOf: [
              { $ref: "#/$defs/event_property_name" },
              {
                type: "object",
                required: ["name"],
                additionalProperties: false,
                properties: {
                  name: { $ref: "#/$defs/event_property_name" },
                  required: { type: "boolean", default: false },
                  identifies: { type: "boolean", default: false },
                },
              },
            ],
          },
        },
        description: { type: "string", default: "" },
      },
    },
    event_property_name: {
      allOf: [{ $ref: "#/$defs/property_name" }, { not: { enum: ["app", "instance", "channel"] } }],
    },
    context_source: {
      description:
        '(1.5) Its context source: a ContextSource subclass (lighthouse_app.context_source) in its folder, `entry` "module:Class", run by the agent layer and asked before each model call of a group it is on that has a conversation (`before_call`), given what the conversation says (`texts`, with the `transcript` capability), handed what agents do as it is stored (`watches`, the types its `reads` capability names); what it puts in, of the types it `outputs` (with the `context` capability). `default` "on": on in every group unless turned off (first party only)',
      type: "object",
      required: ["entry"],
      additionalProperties: false,
      properties: {
        entry: { type: "string", pattern: "^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$" },
        outputs: { type: "array", items: { type: "string" }, default: [] },
        before_call: { type: "boolean", default: true },
        texts: { type: "boolean", default: false },
        watches: { type: "array", items: { type: "string" }, default: [] },
        default: { enum: ["on", "off"], default: "off" },
      },
    },
    poller: {
      description:
        'One of its ag pollers: a class in a file of its folder (`file` + `class`), or an importable "module:Class" (`class` alone), with `args` ({cwd}, {gatherer}, {home} filled in)',
      type: "object",
      required: ["name", "class"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        file: { type: "string" },
        class: { type: "string" },
        args: { type: "object", default: {} },
      },
      if: { required: ["file"] },
      then: { properties: { class: { pattern: "^[A-Za-z_][A-Za-z0-9_]*$" } } },
      else: { properties: { class: { pattern: "^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$" } } },
    },
    handles: {
      description: "An intent it takes in its panel, and for open-file the media types it shows (none: any)",
      type: "object",
      required: ["intent"],
      additionalProperties: false,
      properties: {
        intent: {
          oneOf: [
            { const: "open-file", description: "path, line?, row_id?: a file to show" },
            { const: "open-url", description: "url: a web page to show" },
            { const: "explain-answer", description: "channel, turn: where an agent's answer came from" },
            { const: "use-history", description: "channel, rows: events of an agent's history picked by the user" },
            {
              const: "run",
              description: "path: run (build, preview) the project of this file or folder, and show what it makes",
            },
            {
              const: "locate",
              description: "path, line, column?: show where this place of a source is, in what was made from it",
            },
          ],
        },
        types: { type: "array", items: { type: "string", pattern: "^[a-z]+/([a-z0-9.+-]+|\\*)$" }, default: [] },
      },
      if: { required: ["types"], properties: { types: { minItems: 1 } } },
      then: { properties: { intent: { const: "open-file" } } },
    },
    dock_action: {
      type: "object",
      additionalProperties: false,
      required: ["label"],
      properties: {
        label: { type: "string", minLength: 1 },
        path: { type: "string", default: "" },
        new: { type: "boolean", default: false },
        where: { enum: ["tab", "window"], default: "tab" },
      },
    },
    link: {
      description:
        'A form of the ag://<app>/<path> links its panel opens: segments split by "/", each a word (letters, digits, . _ ~ -), a <name> (one segment), or a last <name...> (the rest of the path)',
      type: "object",
      required: ["form"],
      additionalProperties: false,
      properties: {
        form: {
          type: "string",
          pattern:
            "^(?:(?:[A-Za-z0-9._~-]+|<[a-z][a-z0-9_]{0,31}>)(?:/(?:[A-Za-z0-9._~-]+|<[a-z][a-z0-9_]{0,31}>))*(?:/<[a-z][a-z0-9_]{0,31}\\.\\.\\.>)?|<[a-z][a-z0-9_]{0,31}\\.\\.\\.>)$",
        },
        about: { type: "string", maxLength: 400, default: "" },
        paths: {
          description: 'A file\'s path an agent writes with no app named opens here: for "file/<path...>" alone',
          type: "boolean",
          default: false,
        },
      },
      if: { required: ["paths"], properties: { paths: { const: true } } },
      then: { properties: { form: { const: "file/<path...>" } } },
    },
    schedule: {
      description:
        "Work its backend does on its own: at times of day (`at`) or `every` so long from each midnight, on `days` (none: every day), in `timezone` (none: this computer's); a missed run run once on waking (`catch_up`)",
      type: "object",
      required: ["name"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        at: { oneOf: [{ $ref: "#/$defs/time_of_day" }, { type: "array", items: { $ref: "#/$defs/time_of_day" } }] },
        every: { type: "string", pattern: "^[0-9]+\\s*[smh]$", description: '"90s", "30m", "6h": 1 minute at least' },
        days: {
          type: "array",
          items: {
            type: "string",
            pattern: "^([Mm][Oo][Nn]|[Tt][Uu][Ee]|[Ww][Ee][Dd]|[Tt][Hh][Uu]|[Ff][Rr][Ii]|[Ss][Aa][Tt]|[Ss][Uu][Nn])",
          },
          default: [],
        },
        timezone: { type: "string", description: "An IANA time zone's name", default: "" },
        catch_up: { type: "boolean", default: true },
      },
      oneOf: [
        { required: ["at"], properties: { at: { $ref: "#/$defs/some_times" } }, not: { required: ["every"] } },
        { required: ["every"], not: { required: ["at"], properties: { at: { $ref: "#/$defs/some_times" } } } },
      ],
    },
    time_of_day: { type: "string", pattern: "^([01][0-9]|2[0-3]):[0-5][0-9]$" },
    capabilities: {
      description:
        "What it may ask of the host beyond its own events, tools and panel, each shown to the user before it is granted (capabilities.json: their words; `chat`, `home`, `organize`, `regroup`, `layout`, `config`, `manage_apps`, `notifications`, `coordinate` and `contributions`, the system tier's, a first party app's alone)",
      type: "object",
      additionalProperties: false,
      properties: {
        native_view: { type: "boolean", default: false },
        message_agents: { type: "boolean", default: false },
        transcript: { type: "boolean", default: false },
        edit_guard: { type: "boolean", default: false },
        reads: { type: "array", items: { type: "string" }, default: [] },
        uses: {
          type: "array",
          items: { $ref: "#/$defs/app_name" },
          default: [],
          description: "(1.32) the other apps of its group its backend uses as itself (apps.use, apps.call), by name",
        },
        files: { type: "boolean", default: false },
        commands: { type: "boolean", default: false },
        docs: { type: "boolean", default: false },
        actors: {
          type: "boolean",
          default: false,
          description: "The name before of `group_agents` (1.24), read too",
          deprecated: true,
        },
        notify: { type: "boolean", default: false },
        message_actors: {
          type: "boolean",
          default: false,
          description: "The name before of `message_group_agents` (1.24), read too",
          deprecated: true,
        },
        context: { type: "boolean", default: false },
        processes: { type: "boolean", default: false },
        machines: { type: "boolean", default: false },
        agent_files: { type: "boolean", default: false },
        chat: { type: "boolean", default: false },
        home: { type: "boolean", default: false },
        organize: { type: "boolean", default: false },
        regroup: { type: "boolean", default: false },
        layout: { type: "boolean", default: false },
        config: { type: "boolean", default: false },
        manage_apps: { type: "boolean", default: false },
        notifications: { type: "boolean", default: false },
        coordinate: { type: "boolean", default: false },
        contributions: { type: "boolean", default: false },
        group_agents: {
          type: "boolean",
          default: false,
          description: "(1.24) Its group's agents seen as the list shows them (`actors`, its name before)",
        },
        message_group_agents: {
          type: "boolean",
          default: false,
          description: "(1.24) Messages to any agent of its group, as the user (`message_actors`, its name before)",
        },
      },
    },
    setting: {
      description:
        "(1.2) What the user sets for it on the Apps page: text, a path, on or off, or one of its `choices`; `default` until the user sets one -- or the home's config.toml key `from_config` names, the first time",
      type: "object",
      required: ["name"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        label: { type: "string", description: "Default: its name" },
        type: { enum: ["string", "path", "boolean", "choice"], default: "string" },
        default: { description: 'Default: "", false, or a choice\'s first' },
        description: { type: "string", default: "" },
        choices: { type: "array", items: { type: "string" }, default: [] },
        from_config: { $ref: "#/$defs/config_key" },
      },
      allOf: [
        {
          if: { required: ["type"], properties: { type: { const: "choice" } } },
          then: { required: ["choices"], properties: { choices: { minItems: 1 } } },
          else: { properties: { choices: { maxItems: 0 } } },
        },
        {
          if: { properties: { type: { enum: ["string", "path"] } } },
          then: { properties: { default: { type: "string", maxLength: 4000, pattern: "^[^\\u0000]*$" } } },
        },
        {
          if: { required: ["type"], properties: { type: { const: "boolean" } } },
          then: { properties: { default: { type: "boolean" } } },
        },
        {
          if: { required: ["type"], properties: { type: { const: "choice" } } },
          then: { properties: { default: { type: "string" } } },
        },
      ],
    },
    some_times: { anyOf: [{ type: "string" }, { type: "array", minItems: 1 }] },
    icon: {
      description:
        '(1.4) One of Lighthouse\'s icons, by name (README.md, "Contributions", lists them); one the page has not got is drawn as none',
      type: "string",
      pattern: "^[a-z][a-z0-9-]{0,31}$",
    },
    own_agent: {
      description: "(1.17) One of its [[agents]]",
      type: "object",
      additionalProperties: false,
      properties: {
        name: {
          type: "string",
          default: "{app} · {folder}",
          description: "Its name ({app}: the app's label; {folder}: the instance's folder's name)",
        },
      },
    },
    message: {
      description: "(1.10) A message of its own it sends its agents, as Chat draws it",
      type: "object",
      required: ["kind", "shape"],
      additionalProperties: false,
      properties: {
        kind: { $ref: "#/$defs/part", description: "What it names the message by, in what it sends (`said`'s kind)" },
        shape: {
          type: "string",
          enum: ["notice", "yours", "inline"],
          description:
            "How Chat draws it: notice, one quiet line with the app's mark, opened to the words the agent was given; (1.11) yours, the user's own words it carries (its `words` field, else the words the agent was given) as the user's message, `line` its source above them; inline, never in the conversation -- the app draws it where it belongs",
        },
        by_user: {
          type: "boolean",
          default: false,
          description:
            "(1.11) Its words are the user's own, carried by the app: the message counts as the user's (a turn the user started) -- a yours message's must be true",
        },
        wakes: {
          type: "boolean",
          default: false,
          description:
            "(1.12) A note of this kind (a context_stream whose `said` names it) wakes its agent: the message that starts its next turn where its turn is over, else carried by its next model call and followed to its turn's end -- needs the capability message_agents",
        },
        shared: {
          type: "string",
          enum: ["line", "none"],
          description:
            "(1.16) What the group's other agents are shown of it, in their contexts (their requests made in parallel, the user's earlier requests, the related tasks): line, a request the user made in the app, shown as its line (filled from its fields) -- and the words the user typed whole, its `words` field, where it carries them -- never the data it carries; none, the app's own work, never shown. Not given: as before 1.16. A message carrying the user's own words (by_user) takes none of it",
        },
        kept: {
          type: "string",
          enum: ["line"],
          description:
            "(1.16) line: once the turn it started is over, its agent's own history keeps its line (and the user's own words, its `words` field, whole) and the agent's answer, not the rest of its words and the work done on them (each turn of it stands alone: the app keeps what it needs). Not given: kept whole. A message carrying the user's own words (by_user) takes none of it",
        },
        line: {
          type: "string",
          maxLength: 200,
          default: "",
          description:
            "The notice's line, or a yours message's source: each {field} filled from the message's fields as plain text, never markup (\"\": the words' first line; a yours message's: the app's label)",
        },
        open: {
          type: "string",
          pattern: "^(ag://.*)?$",
          default: "",
          description: 'Where a click on it goes: an ag:// link, each {field} filled ("": nowhere)',
        },
      },
    },
    command: {
      description:
        "(1.4) A command it adds to the shared screen: run in its own process by its backend's `command` handler (commands.handle), with what the user picked it on; listed in the command palette (`palette`), offered at the contribution points its [[menus]] name",
      type: "object",
      required: ["name", "title"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        title: { type: "string", minLength: 1, maxLength: 80, description: "What the user reads it as" },
        icon: { $ref: "#/$defs/icon" },
        palette: {
          type: "boolean",
          default: true,
          description: "Listed in the command palette (false: only where its [[menus]] offer it)",
        },
      },
    },
    menu: {
      description:
        '(1.4) One of its [[commands]] offered in a menu at one of Lighthouse\'s contribution points (data/contributions.json), where `when` holds of what the menu is on (its facts; "": always)',
      type: "object",
      required: ["command", "on"],
      additionalProperties: false,
      properties: {
        command: { $ref: "#/$defs/part" },
        on: { enum: ["actor.row", "actor.pane", "task", "tab", "panel", "notice"] },
        when: { type: "string", maxLength: 400, default: "" },
      },
    },
    badge: {
      description: "(1.4) A mark it puts on actors' rows, its value set by badges.set (none set: none drawn)",
      type: "object",
      required: ["name", "title"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        title: { type: "string", minLength: 1, maxLength: 80, description: "What it is, as the user is told" },
        icon: { $ref: "#/$defs/icon" },
      },
    },
    status_item: {
      description:
        "(1.4) An item it shows in the top bar, its text set by status.set (none set: not shown); pressed, `command` runs (one of its [[commands]])",
      type: "object",
      required: ["name", "title"],
      additionalProperties: false,
      properties: {
        name: { $ref: "#/$defs/part" },
        title: { type: "string", minLength: 1, maxLength: 80, description: "What it is, as the user is told" },
        icon: { $ref: "#/$defs/icon" },
        command: { $ref: "#/$defs/part" },
      },
    },
  },
} as const;

/** data/capabilities.json: what an app may ask in its manifest's [capabilities], each as the user is told it. */
export const CAPABILITIES_DATA = {
  $comment:
    "What an app may ask in its manifest's [capabilities], by name: its value (`boolean`, or `array`: the event types `reads` names), its tier (`public`, or `system`: Lighthouse's own apps' alone -- installing refuses any other asking it, and each of its calls is refused to any other), the version it came in, and what the user is shown before granting it (`says`; `says_each` with the values given). Which calls need which is the definition's (definition.json's `capability`), and the rules beyond it README.md's, \"Capabilities\", pinned by vectors/capabilities.json.",
  capabilities: {
    native_view: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "a native web view over its panel, in the desktop app",
    },
    message_agents: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "sending messages to the agents attached to it, answering their questions and stopping their turns, as the user, and starting an agent of its own with a message",
    },
    transcript: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "reading what the agents attached to it say and do (their transcript, as the platform shows it)",
    },
    edit_guard: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "refusing its agents' own edit tools on files it says it has open",
    },
    reads: {
      value: "array",
      tier: "public",
      since: "1.0",
      says: "these event types of the gatherer besides its own: its agents' (tool_call, tool_output, ...)",
      says_each: "reading these events of the gatherer: {reads}",
    },
    uses: {
      value: "array",
      tier: "public",
      since: "1.32",
      says: "using these other apps of its group as itself: opening one and calling its tools, as an agent of the group may (apps.use, apps.call)",
      says_each: "using these apps of its group as itself: {uses}",
    },
    files: { value: "boolean", tier: "public", since: "1.0", says: "reading files in its agents' folders" },
    commands: { value: "boolean", tier: "public", since: "1.0", says: "running commands" },
    docs: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "the host's files shared live as they are edited (every page, and the file on disk, one more editor of each), and an agent's changes to a file",
    },
    actors: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "seeing its group's agents as the list shows them: their names, avatars, folders and what they are doing",
    },
    notify: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "sending you notifications: in the platform's list and as pop-ups, and on this computer if you allow it",
    },
    message_actors: {
      value: "boolean",
      tier: "public",
      since: "1.0",
      says: "sending messages to any agent of its group, answering what one asks, starting a new one with a message, and showing one -- as the user, from its panel, as Chat does",
    },
    context: {
      value: "boolean",
      tier: "public",
      since: "1.2",
      says: "putting what it says in the context of the agents that may use it -- or, naming none, of every agent of its group -- as a message in their conversation (context_stream, environment_update)",
    },
    processes: {
      value: "boolean",
      tier: "public",
      since: "1.6",
      says: "running processes of its own under its machine's supervisor, which run on while it restarts",
    },
    machines: {
      value: "boolean",
      tier: "public",
      since: "1.6",
      says: "adding and removing the machines Lighthouse reaches (each by a command it runs here, as ssh does), and reaching their ports from here",
    },
    agent_files: {
      value: "boolean",
      tier: "public",
      since: "1.6",
      says: "reading and changing its agents' files, wherever each agent's executor runs",
    },
    chat: {
      value: "boolean",
      tier: "system",
      says: "showing any agent's conversation, terminal and history, and doing there all you do in its pane -- messaging it, answering it, stopping it, typing into its terminal, renaming, closing and discarding it, moving where it runs its commands, running the gatherer's model over its history -- as you (only an app that comes with Lighthouse may ask it)",
    },
    home: {
      value: "boolean",
      tier: "system",
      says: "seeing the whole home as the platform's list shows it -- every group, its agents and what each is doing, its apps open, their notifications, what you keep of them -- and marking what you have looked at (only an app that comes with Lighthouse may ask it)",
    },
    organize: {
      value: "boolean",
      tier: "system",
      says: "arranging the home as you do in the platform's list -- starting agents and coordinators, saving them; making, naming, moving and closing folders and tasks; making and naming groups, and setting the group a folder gives what starts in it (and, asked, what is in it now); opening, naming and closing apps -- as you (only an app that comes with Lighthouse may ask it)",
    },
    regroup: {
      value: "boolean",
      tier: "system",
      says: "moving agents and app windows from one group to another -- who shares context with whom -- as you do in an agent's Details (merging a whole group into another also needs `organize`) -- as you (only an app that comes with Lighthouse may ask it)",
    },
    layout: {
      value: "boolean",
      tier: "system",
      says: "seeing what the platform's screen shows -- its tabs, the agents' panes and apps' panels in sight -- and showing or closing them there, as you do (only an app that comes with Lighthouse may ask it)",
    },
    config: {
      value: "boolean",
      tier: "system",
      says: "reading and changing Lighthouse's settings -- its config.toml: the Gatherer's model, what a new group gets, the file itself -- and the platform's look (only an app that comes with Lighthouse may ask it)",
    },
    manage_apps: {
      value: "boolean",
      tier: "system",
      says: "installing, updating and uninstalling apps, changing each app's settings, and answering agents' requests to install or uninstall one, as you (only an app that comes with Lighthouse may ask it)",
    },
    notifications: {
      value: "boolean",
      tier: "system",
      says: "the platform's notifications: dismissing any app's, opening what one is about, notifying you on this computer if you allow it, and its short notes in the page (only an app that comes with Lighthouse may ask it)",
    },
    coordinate: {
      value: "boolean",
      tier: "system",
      says: "answering agents' own tools for them -- what apps they may use, the list as they see it, filing and saving agents, a tool or a message to another agent as theirs, telling them when another agent is done -- each for the agent whose call it answers, and only while it does, or as a grant made in that call lets it (only an app that comes with Lighthouse may ask it)",
    },
    contributions: {
      value: "boolean",
      tier: "system",
      says: "drawing what other apps add to the screen at its own places -- their commands, menu items, badges and top bar items -- and running a command where you pick it (only an app that comes with Lighthouse may ask it)",
    },
  },
  names: {
    $comment:
      '(1.24) A capability\'s name now, for the key it has had since its `since` (its name before, still read): a manifest gives either -- both, only with the same value -- and it is the same capability, asked, granted and refused alike (DESIGN.md, "Agent, not actor").',
    group_agents: "actors",
    message_group_agents: "message_actors",
  },
} as const;

/** data/contributions.json: (1.4) Lighthouse's contribution points: each one's target and the facts a `when` there tests. */
export const CONTRIBUTIONS_DATA = {
  $comment:
    "Lighthouse's contribution points (protocol 1.4): the places an app's manifest may add to without a panel of its own -- a fixed list, documented here and in README.md (\"Contributions\"); apps define none of their own. Each point: whether a [[menus]] entry may name it (`menu`), who draws it (`drawn_by`), what a command picked there is given (`target`: its keys and their types, besides `point`; the handler is told only these), and the facts its [[menus]] entries' `when` may test (`facts`: each a type, and what it is). The palette and the top bar's status run commands too, but no [[menus]] entry names them: the palette lists every command whose `palette` is true, and a status item runs the command it names.",
  points: {
    "actor.row": {
      menu: true,
      drawn_by: "the Sidebar (the page's own list, until the Sidebar is an app)",
      doc: 'an actor\'s row in the list: its menu ("⋯"); its badges ([[badges]]) are drawn there too',
      target: { channel: "string", group: "string" },
      facts: {
        status: [
          "string",
          'what the actor is doing, as the list says it: "idle", "running", "asking", "error", "building", "background", "finished", "closed", "starting"',
        ],
        harness: ["string", 'the harness it runs on: "claude", "codex", ...'],
        coordinator: ["boolean", "it is a group's coordinator agent"],
        attached: ["boolean", "it is attached to an instance of the app the item is the contribution of"],
      },
    },
    "actor.pane": {
      menu: true,
      drawn_by: "Chat",
      doc: "an actor's pane: its menu",
      target: { channel: "string", group: "string" },
      facts: {
        status: ["string", "as actor.row's"],
        harness: ["string", "as actor.row's"],
        coordinator: ["boolean", "as actor.row's"],
        attached: ["boolean", "as actor.row's"],
      },
    },
    task: {
      menu: true,
      drawn_by: "the Sidebar",
      doc: "a task of the list (actors and apps working together): its menu",
      target: { group: "string", task: "string", actors: "array" },
      facts: {
        actors: ["integer", "how many actors are in it"],
        apps: ["integer", "how many apps' instances are in it"],
      },
    },
    tab: {
      menu: true,
      drawn_by: "the compositor",
      doc: "a tab of the screen's tab bar: its menu (a right click on it)",
      target: { tab: "string", actors: "array", panels: "array" },
      facts: {
        actors: ["integer", "how many actors' panes it shows"],
        panels: ["integer", "how many apps' panels it shows"],
      },
    },
    panel: {
      menu: true,
      drawn_by: "the compositor",
      doc: "an app's panel, any app's: its frame's menu (\"⋯\" over its top right corner)",
      target: { app: "string", instance: "string", group: "string" },
      facts: {
        app: ["string", "the name of the app whose panel it is"],
        own: ["boolean", "the panel is the contributing app's own"],
      },
    },
    notice: {
      menu: true,
      drawn_by: "Notifications",
      doc: "a notification an app sent the user: its actions",
      target: { app: "string", instance: "string", notice: "string" },
      facts: {
        app: ["string", "the name of the app that sent it"],
        own: ["boolean", "it is the contributing app's own"],
      },
    },
    palette: {
      menu: false,
      drawn_by: "the compositor",
      doc: "the command palette: every command whose `palette` is true, picked by its title",
      target: {},
      facts: {},
    },
    status: {
      menu: false,
      drawn_by: "the compositor",
      doc: "an item of the top bar ([[status]]): pressed, the command it names",
      target: { item: "string" },
      facts: {},
    },
  },
} as const;
