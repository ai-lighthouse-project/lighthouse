// What the platform's routes answer, as generated from the Python server's OpenAPI schema (its models.py) until step
// 15.12a deleted that server: kept by hand since, until the platform's own TypeScript types take their place (DESIGN.md,
// "Step 15", choice 5). The page names these types through ./types.ts.
export type paths = Record<string, never>;
export type webhooks = Record<string, never>;
export interface components {
  schemas: {
    /**
     * Actor
     * @description An actor, as the list shows it: the agent layer's record of it (AgentAPI's AgentRecord: its events and calls, its
     *     session if the platform has one, its status), with its avatar (avatars.py's `attach`), and, a coordinator agent's,
     *     the node of the list it is over (folders/home.py); an app's own agent given its role as the page reads it
     *     (own_agents.py).
     */
    Actor: {
      channel: string;
      events: number;
      created: number | null;
      last_event: number | null;
      reads: number;
      last_read: number | null;
      cwd: string | null;
      tasks: number;
      est_tokens: number | null;
      real_tokens: number | null;
      limit_tokens: number | null;
      sent_tokens: number | null;
      pid?: number | null;
      alive?: boolean | null;
      since?: number | null;
      holder?: components["schemas"]["Holder"];
      harness: string | null;
      last_user_message: string | null;
      /** @description (step 30, AgentAPI 10.15) who that message is from: its delivery's Sender; null: the user's own */
      last_user_by?: components["schemas"]["Sender"] | null;
      recap: components["schemas"]["Recap"] | null;
      name: components["schemas"]["Name"] | null;
      last: number | null;
      building: boolean;
      said_at?: number | null;
      session?: components["schemas"]["Session"];
      role?: string;
      answer?: components["schemas"]["AnswerNow"];
      status: string;
      state: components["schemas"]["StateWords"];
      turn_over: boolean;
      stopped: components["schemas"]["StoppedNow"] | null;
      failing: components["schemas"]["FailingNow"] | null;
      asking: components["schemas"]["AskView"] | null;
      background: components["schemas"]["TaskRunning"][];
      running: boolean;
      taken_back: components["schemas"]["TakenBackNow"] | null;
      chattable: boolean;
      /** @description its latest activity in its newest turn with a message of the user's own in it (AgentRecord's `user_turn_last`, 10.11; null: none ever was): what Finished is measured by -- an agent answering another agent's message is never finished for the reader */
      user_turn_last?: number | null;
      avatar: string | null;
      avatar_hue: string | null;
      /** @description how its picture moves (its SVG's own word for it) */
      avatar_motion: string | null;
      /** @description what it says before its first message */
      avatar_hello: string | null;
      /** @description a coordinator agent's node of the list (folders/tree.py): "all", "groups:<id>", "folder:<id>"; none, its group's */
      over?: string;
      /** @description (step 26) a coordinator agent that is a lead -- an actor made the coordinator agent of its subagents' folder while it ran (relationships/leads.ts): true, drawn at its folder's top as any coordinator agent */
      lead?: boolean;
      /** @description (step 26) the agent that started it, where one did (AgentAPI's AgentRecord's `started_by`) */
      started_by?: string;
      /** @description (step 26) started as a subagent of that agent's (AgentRecord's `subagent`): true -- its turns opened by its starter, never finished for the reader (`user_turn_last`) */
      subagent?: boolean;
      /** @description (step 26) on a subagent the reader touched -- messaged, answered, renamed, saved, moved (relationships/marks/touched.ts, in_home.ts): true */
      touched?: boolean;
      /** @description (AgentAPI 11.1, step 43 I3) the Lighthouse instance of the server it runs on, where another than this one: absent for this one's, and always in a whole home */
      instance?: components["schemas"]["AgentInstance"];
    };
    /**
     * AgentInstance
     * @description (AgentAPI 11.1, step 43 I3) Where an agent of another Lighthouse instance of the server runs: only that instance
     *     holds and drives it.
     */
    AgentInstance: {
      /** @description the instance's name */
      name: string;
      /** @description its folder */
      home: string;
      /** @description false: the server's router says it is not running (past its grace), and the agent is listed idle; true: it is; null: not known */
      up?: boolean | null;
    };
    /**
     * AgentOffer
     * @description An app's `[agent]`: whether it can be opened with an agent of its own, and the name that agent is given.
     */
    AgentOffer: {
      offered: boolean;
      name: string;
    };
    /**
     * AnswerNow
     * @description The last answer typed from the page to what an agent asked, with what its harness made of it: its result for the
     *     call (clipped; None: none yet) and whether that holds what was picked (None: not known yet).
     */
    AnswerNow: {
      call: string | null;
      summary: string | null;
      expect: unknown[];
      at: number | null;
      closed?: number;
      result: string | null;
      recorded: boolean | null;
    };
    /**
     * AnswerShown
     * @description The last answer typed from the page to what an agent asked, as the runtime says it (the model's Answered's
     *     `said`): the call answered, the answer in a few words, what its harness's result for the call will hold, when; and
     *     once a permission's dialog was seen closed, when.
     */
    AnswerShown: {
      call: string | null;
      summary: string | null;
      expect: unknown[];
      at: number | null;
      closed?: number;
    };
    /**
     * AppData
     * @description Where an app keeps its data, how much, and whether it is there.
     */
    AppData: {
      path: string;
      bytes: number;
      there: boolean;
    };
    /**
     * AppListed
     * @description An app found, as the host lists it (/api/apps): its manifest (lighthouse_interface's `to_dict`), its panel's origin
     *     and folder, whether the reader opens it with an agent of its own, why its backend failed (None: it didn't), and what
     *     "+" on an actor or a task does with it as chosen.
     */
    AppListed: {
      name: string;
      label: string;
      version: string;
      description: string;
      instances: string;
      access: string;
      /** @enum {string} */
      on_task: "join" | "folder" | "no";
      instructions: string;
      agent: components["schemas"]["AgentOffer"];
      mark: boolean;
      panel: string | null;
      compact?: boolean;
      popups?: string[];
      /** @enum {string} */
      slot?: "panel" | "side" | "overlay" | "corner" | "new_tab" | "agent";
      commands?: components["schemas"]["CommandListed"][];
      menus?: components["schemas"]["MenuListed"][];
      badges?: components["schemas"]["BadgeListed"][];
      status?: components["schemas"]["StatusListed"][];
      tools: components["schemas"]["ToolListed"][];
      handles: components["schemas"]["Handles"][];
      links: components["schemas"]["LinkForm"][];
      capabilities: components["schemas"]["Capabilities"];
      folded?: string;
      /** @description (1.6) it has the [executor] role: its tools run agents' machine tools */
      executor?: boolean;
      origin: string;
      folder: string | null;
      opens_with_agent: boolean;
      /**
       * @description whether it comes with Lighthouse: may make the system tier's calls its manifest asks for; the page keeps it out of
       *     its menus of apps and its list's rows (Settings: opened by the page's own controls)
       */
      first_party?: boolean;
      failed: string | null;
    };
    /**
     * AppNotices
     * @description An app instance's open notifications (the platform's `open_notices`): `last`, when the newest came.
     */
    AppNotices: {
      app: string | null;
      notices: components["schemas"]["Notice"][];
      last: number | null;
    };
    /**
     * AppRequest
     * @description An agent's asking to install, update or uninstall an app (app_requests.py), waiting for the user.
     */
    AppRequest: {
      id: string;
      actor: string;
      gatherer: string | null;
      /** @enum {string} */
      op: "install" | "update" | "uninstall";
      args: {
        [key: string]: unknown;
      };
      about: components["schemas"]["CatalogApp"];
      state: string;
      said: string;
      at: number;
    };
    /**
     * AppSetting
     * @description One of an app's own settings, as its manifest declares it ([[settings]], protocol 1.2), with its value now.
     */
    AppSetting: {
      name: string;
      label: string;
      /** @enum {string} */
      type: "string" | "path" | "boolean" | "choice";
      default: unknown;
      description: string;
      choices: string[];
      value: unknown;
    };
    /**
     * AskOption
     * @description An option of a question, as its harness recorded it.
     */
    AskOption: {
      label: string | null;
      description: string | null;
    };
    /**
     * AskQuestion
     * @description A question of an ask: its title, words, whether several options may be picked, the options.
     */
    AskQuestion: {
      id: unknown;
      header: string | null;
      question: string | null;
      multiSelect: boolean;
      options: components["schemas"]["AskOption"][];
    };
    /**
     * AskSays
     * @description How a reader answers what a harness asks: its words, the ways to take a plan.
     */
    AskSays: {
      plan_verb: string;
      plan_choices: components["schemas"]["PlanChoice"][];
      plan_change: components["schemas"]["PlanChange"];
      own_answer: string;
    };
    /**
     * AskView
     * @description What an agent waits on the user for, for the page (knowledge's status.py `ask_view`, `shown_ask`): a question or questions, a plan to approve, a permission before a tool runs (the call as its harness shows it), or a dialog only its terminal's screen shows (a menu as it starts, or a permission no hook reported), with its options as the screen lists them. Its fields: `id`: what an answer names it by: a permission's own key, else the call's; `kind`: question, plan, permission, dialog; `harness`: whose dialog answers it; `async`: asked as it goes on working: its turn does not wait on the answer; `at`: when it asked; `questions`: a question's; `plan`: a plan's; `tool`: a permission's call: its tool, what it is for, its input and how its harness shows the call; `agent`: the subagent asking; None: the session; `title`: a dialog's: its title, lines and options, the one its cursor is on; a menu shown as it starts; the options its harness ends after to update itself.
     */
    AskView: {
      id: string | null;
      kind: string;
      harness: string | null;
      async: boolean;
      at: number | null;
      call: string | null;
      questions?: components["schemas"]["AskQuestion"][];
      plan?: string | null;
      tool?: string;
      said?: string;
      input?: {
        [key: string]: unknown;
      };
      view?: {
        [key: string]: unknown;
      };
      agent?: unknown;
      title?: string;
      lines?: string[];
      options?: string[];
      cursor?: number | null;
      menu?: boolean;
      restarts?: number[];
      /** @description a panel made on the fly for a screen no rule of its harness knows (the runtime's panels.py): its `options` as the model read them, `details` a line about each, `field` the label of words it asks for (`secret`: not shown as typed); neither options nor field: asked, but too much for a panel */
      panel?: boolean;
      details?: string[];
      field?: string | null;
      secret?: boolean;
    };
    /**
     * BadgeListed
     * @description (1.4) One of an app's [[badges]].
     */
    BadgeListed: {
      name: string;
      title: string;
      icon: string;
    };
    /**
     * Capabilities
     * @description What an app may do beyond its own panel and tools (its manifest's `[capabilities]`).
     */
    Capabilities: {
      native_view: boolean;
      reads: string[];
      files: boolean;
      commands: boolean;
      message_agents: boolean;
      transcript: boolean;
      edit_guard: boolean;
      docs: boolean;
      actors: boolean;
      notify: boolean;
      message_actors: boolean;
      /** @description (1.2) what it says put in its agents' context (events.insert of context_stream, environment_update) */
      context?: boolean;
      /** @description the system tier's: an agent's pane -- any agent of the home, as the user: a first party app's alone */
      chat?: boolean;
      /** @description the system tier's too, as each below: the whole home read and followed */
      home?: boolean;
      /** @description the home arranged: groups, folders, tasks, actors started, apps opened and closed */
      organize?: boolean;
      /** @description what the page shows, seen and changed */
      layout?: boolean;
      /** @description ag's settings (config.toml) and the page's look */
      config?: boolean;
      /** @description the apps installed: the app manager */
      manage_apps?: boolean;
      /** @description the platform's notifications, said and settled */
      notifications?: boolean;
      /** @description the system tier's: other apps' contributions drawn at its places, a command picked there run (1.4) */
      contributions?: boolean;
    };
    /**
     * CatalogApp
     * @description An app as the Apps page lists it, or as an agent's request names it: installed (`InstalledApp`), one of Lighthouse's
     *     index (`IndexApp`), staged (`Staged`).
     */
    CatalogApp: {
      name: string;
      label: string;
      description?: string;
      /** @description where it is: "home" (installed), "path" (LIGHTHOUSE_APPS_PATH), "index" (Lighthouse's, to install), "staged" */
      origin?: string;
      kind?: string;
      source?: string;
      version?: string;
      mark?: boolean;
      commit?: string;
      installed_at?: unknown;
      /** @description who may use its instances: "task" (the agents in its task) or "group" (every agent of the group) */
      access?: string;
      /** @description it can be opened with an agent of its own (its manifest's [agent] offered) */
      with_agent?: boolean;
      /** @description opened, it starts with an agent of its own: the reader's choice (app_settings.py) */
      opens_with_agent?: boolean;
      instances?: string;
      /**
       * @description what "+" on an actor or a task does with it, as chosen; its manifest's own; and those it can take
       * @enum {string}
       */
      on_task?: "join" | "folder" | "no";
      /** @enum {string} */
      on_task_own?: "join" | "folder" | "no";
      on_task_can?: ("join" | "folder" | "no")[];
      tools?: string[];
      /** @description what its tools' descriptions cost an agent */
      tokens?: number;
      can?: string[];
      /** @description (1.4) what it adds to the shared screen, in the user's words: its commands and where, its badges, its status */
      adds?: string[];
      own_process?: boolean;
      panel?: boolean;
      schedules?: string[];
      /** @description its windows open: {gatherer: how many} */
      open?: {
        [key: string]: number;
      };
      data?: components["schemas"]["AppData"];
      failed?: string | null;
      needs?: string;
      /** @description its own settings (installed: each with its value), the Apps page's to set */
      settings?: components["schemas"]["AppSetting"][];
      /** @description one of the index's a home installs on its first run (the installer's first_run.py) */
      default?: boolean;
      /** @description of the index's: "" (to install), or -- the first run's, or its retry's -- "waiting", "installing", "failed" */
      state?: string;
      /** @description why it failed to install: no network, no access to its repository, ... */
      error?: string;
    };
    /**
     * CommandListed
     * @description (1.4) One of an app's [[commands]].
     */
    CommandListed: {
      name: string;
      title: string;
      icon: string;
      palette: boolean;
    };
    /**
     * FailingNow
     * @description Its model calls failing, retried (the reducer's `trouble`): since when, how often, the latest's error, whether it
     *     is retried.
     */
    FailingNow: {
      at: number;
      first: number;
      attempts: number;
      status: unknown;
      error: string | null;
      retrying: boolean;
    };
    /**
     * Folder
     * @description A folder of a gatherer's (folders/in_groups.py), or of the gatherers' (folders/of_groups.py).
     */
    Folder: {
      id: number;
      parent: number | null;
      name: string;
      /** @description closed (folders/in_groups.py's `close`): when, as an ISO time */
      closed?: string | null;
    };
    /**
     * Folders
     * @description A tree of folders: the folders, and where each item is filed (an actor by its channel, an app by its item, a
     *     gatherer by its name).
     */
    Folders: {
      folders: components["schemas"]["Folder"][];
      filed: {
        [key: string]: number;
      };
    };
    /**
     * Gatherer
     * @description A gatherer, or group, and its actors, newest created first.
     */
    Gatherer: {
      name: string;
      policy: string | null;
      agents: components["schemas"]["Actor"][];
      last: number | null;
      /** @description when it was made: its first event, else its config's time */
      created: number | null;
      /** @description its apps' open notifications, by instance */
      apps?: {
        [key: string]: components["schemas"]["AppNotices"];
      };
      /** @description an actor on its own: a group of one (groups.py's `alone`) */
      alone?: boolean;
      /** @description when what it holds last changed */
      changed?: number;
      /** @description its database could not be read */
      error?: string;
      /** @description the avatar the next actor started in it is given (avatars.ts's `next_avatar`); none: no pictures */
      next_avatar?: string | null;
      /** @description (step 35) the reader's title for it, shown in place of its name; none: its name */
      title?: string;
      /** @description (step 35) the folder its box became at the untie ("folder:<n>"): history only, to carry a browser's
       *     folded state over once; none for the start group, one on its own, one made since */
      became?: string;
    };
    /**
     * Handles
     * @description An intent an app handles, for these types.
     */
    Handles: {
      intent: string;
      types: string[];
    };
    /**
     * HarnessInfo
     * @description What the page shows of a harness (its plugin's info): its label and mark, what it can do, how it words a stop or
     *     a question, where it keeps memory, what History saves for it.
     */
    HarnessInfo: {
      label: string;
      /** @description an SVG */
      mark: string | null;
      /** @description a session can be started on it from here */
      runs: boolean;
      /** @description harnesses that can take over this one's Lighthouse channel */
      switch_targets?: string[];
      fullscreen: boolean;
      stopped: components["schemas"]["StoppedSays"];
      ask_says: components["schemas"]["AskSays"];
      /** @description a terminal opened again asks again what it asked before */
      asks_shown_again: boolean;
      reply_block: components["schemas"]["ReplyBlock"] | null;
      /** @description a run of it can be given an MCP server's tools */
      mcp: boolean;
      memory_folder: string | null;
      saves: {
        [key: string]: components["schemas"]["SaveKind"];
      };
    };
    /**
     * Holder
     * @description The process that has its session open (ag's launcher, its calls).
     */
    Holder: {
      pid: number;
      by: string | null;
      /** @description the platform's own terminal, or a process under it */
      platform?: boolean;
    };
    /**
     * Home
     * @description The home (/api/home, and the stream's `home`): every gatherer and its actors, what the reader keeps of them, what
     *     each harness is; and what a new session starts from here (`Server.read_home`). A snapshot's home (`lighthouse
     *     --out`: data.snapshot) is data.home()'s alone: none of read_home's fields (`app_groups` on).
     */
    Home: {
      home: string;
      /** @description the home's one database (ag home merge) */
      merged: boolean;
      /** @description the avatar an actor started on its own is given (avatars.ts's `next_avatar_alone`: its group of one
       *     new); none: no pictures */
      next_avatar_alone?: string | null;
      now: number;
      running_seconds: number;
      gatherers: components["schemas"]["Gatherer"][];
      hook_servers: components["schemas"]["HookServer"][];
      /** @description {gatherer: {channel: when saved}} */
      saved: {
        [key: string]: {
          [key: string]: string;
        };
      };
      /** @description the list's tree (relationships/tree/nodes.ts's `listOf`): every folder and task, and the top with a hidden mark */
      nodes: components["schemas"]["ListNode"][];
      /** @description {item: the node it is under}: an actor by its channel, an app window as "app:<id>"; none, the list's top */
      items: {
        [key: string]: string;
      };
      /** @description {gatherer: {channel: last}}; None, never kept */
      seen: {
        [key: string]: {
          [key: string]: number;
        };
      } | null;
      harness_info: {
        [key: string]: components["schemas"]["HarnessInfo"];
      };
      /** @description the harness taken for an actor recorded before ag recorded its harness */
      harness_default: string;
      /** @description the group each open app is in, by its instance's id */
      app_groups: {
        [key: string]: string;
      };
      /** @description every open app instance, by its id, with the agents attached to it (what home.watch follows) */
      instances?: {
        [key: string]: components["schemas"]["OpenInstance"];
      };
      /** @description (step 23) the machines, the home's (`local`) first, then each the machines service lists -- only where one is listed */
      machines?: components["schemas"]["MachineSeen"][];
      cwd: string;
      permission_modes: string[];
      terminals: boolean;
      /** @description the harnesses a new session can run on here */
      harnesses: string[];
      /** @description (step 25) the harness a new agent starts on where it names none: [start] harness, else Claude Code, where each runs ("": none runs) */
      start_harness?: string;
      /** @description (step 35) the group what starts at the list's top gets: [start] group ("default" where none is set; "." one per terminal session) */
      start_group?: string;
      /** @description (step 35, S2) once the list has waited past the platform start's minute of tries to be made plain folders: "waiting", why (which group could not be read) and the platform's log that says so. None: not waiting */
      list_update?: {
        state: "waiting";
        why?: string;
        log?: string;
      };
      home_dir: string;
      app_requests: components["schemas"]["AppRequest"][];
      /** @description one more each time the apps installed change (app_host.py's `version`): the page reads them again */
      apps_version?: number;
    };
    /**
     * HookServer
     * @description A hook server ag started that still runs.
     */
    HookServer: {
      port: number | null;
      pid: number | null;
      upstream: string | null;
    };
    /**
     * LinkForm
     * @description The paths of `ag://<app>/...` links an app's panel opens (lighthouse_interface's links.py); `paths`, a file's path
     *     an agent writes with no app named opens in it.
     */
    LinkForm: {
      form: string;
      about: string;
      paths?: boolean;
    };
    /**
     * ListNode
     * @description A node of the list's tree: "folder:<n>", "task:<n>", "group:<name>", or "all", the list's top.
     */
    ListNode: {
      id: string;
      /** @enum {string} */
      kind: "folder" | "task" | "all";
      /** @description the node it is in; null, the list's top */
      parent: string | null;
      /** @description a folder's or task's name */
      name: string;
      /** @description "hidden" | "shown"; null, as its activity has it */
      hidden: string | null;
      /** @description when a folder was closed, as an ISO time; null, open */
      closed: string | null;
      /**
       * @description (step 35) its own group setting, where it has one -- the group what starts in it gets: a group's
       *     name, or "self:" (on its own); none: unset (a folder's, its parent's; a group's, its own)
       */
      group?: string;
      /**
       * @description (step 35) a folder's kept place among the folders beside it (the untie's, for a group's box made a
       *     folder and the folders beside it), never changed after: those with one first, by it; then the rest by name
       */
      pos?: number;
    };
    /**
     * MenuListed
     * @description (1.4) One of an app's [[menus]]: its command offered at a contribution point, where `when` holds.
     */
    MenuListed: {
      command: string;
      on: string;
      when: string;
    };
    /**
     * Name
     * @description An agent's name (knowledge's agents.py `names_of`): the reader's (`by` "user"), else its harness's own, or the
     *     platform's.
     */
    Name: {
      text: string;
      by: string | null;
    };
    /**
     * Notice
     * @description A notification an app sent, not settled since (app_notices.py).
     */
    Notice: {
      id: string;
      key: string | null;
      title: string | null;
      text: string | null;
      /** @description where it pops up: some of "ag", "system"; none, only listed */
      show: string[] | null;
      /** @description where in the app it is about, handed to its panel when opened */
      where: unknown;
      at: number | null;
    };
    /**
     * OpenInstance
     * @description An open instance as the home lists it (`instances`): the instance, and the agents attached to it.
     */
    OpenInstance: {
      id: string;
      app: string;
      gatherer: string;
      folder: string | null;
      title: string;
      data: {
        [key: string]: unknown;
      };
      name: string;
      attached: string[];
      /** @description (step 23) the machine it runs on, where it is not the home's (`local`) */
      machine?: string;
      /** @description (step 25) the one agent's whose own it is (its channel): an agent's own executor */
      agent?: string;
      /** @description (step 43, I5b) the Lighthouse instance of this server that opened it, and alone runs it, where it is another: its name, its folder, whether it is up (false: not running; null: not known) */
      elsewhere?: {
        name: string;
        home: string;
        up: boolean | null;
      };
    };
    /**
     * MachineSeen
     * @description (step 23) A machine as machines.list says it: its name, how it is reached, Lighthouse's folder there, and its state now ("reachable", "connecting", "unreachable": since when, why).
     */
    MachineSeen: {
      name: string;
      /** @description (step 27) what the page calls it: the home's own, what its home names it (the name it was started as on another machine, "This Mac", or its host's name); another, its name */
      label?: string;
      reach: string[];
      home: string;
      state: string;
      since: number | null;
      why: string | null;
      there: string | null;
      /** @description (machines 1.6) a client of this home -- one that joined it: an agent's run can be placed on it (32.3d1) */
      client?: true;
      /** @description (machines 1.7, step 34) added, and not used by this home as a client: nothing is placed there till the user starts a client there; absent: used */
      used?: false;
      /** @description (machines 1.8, step 34c) a client with no window onto this home's page: no agent's run is placed there; absent: one with a window */
      window?: false;
    };
    /**
     * PlanChange
     * @description How a reader asks for a change to the plan.
     */
    PlanChange: {
      label: string;
      title: string | null;
    };
    /**
     * PlanChoice
     * @description A way to take a plan its harness proposed.
     */
    PlanChoice: {
      id: string;
      label: string;
      title: string | null;
      primary: boolean;
    };
    /**
     * Recap
     * @description What its harness said it did while the user was away (its recap), cut to a line.
     */
    Recap: {
      text: string;
      at: number | null;
    };
    /**
     * ReplyBlock
     * @description A block its model writes in a reply that its terminal draws apart (a proposed plan, say).
     */
    ReplyBlock: {
      open: string;
      close: string;
      title: string;
    };
    /**
     * SaveKind
     * @description What History can save where a harness reads it, of one kind: where, and whether the user may save it (true), else
     *     why not.
     */
    SaveKind: {
      where: string;
      /** @description true, or why the user saves it elsewhere */
      user: unknown;
    };
    /**
     * Sender
     * @description Who a message an agent was given is from, where another agent sent it or a watch's news told it (lighthouse/agents/model/sender.py): `from` "actor", "coordinator" or "update" (a watch's news); the sender's `id` (a coordinator agent's None where it named none; news: the actor watched), an actor's `name`, a coordinator agent's `over` (its scope's label), news' `how` and `watch`, the message's own words (`text`). As the runtime recorded it as it delivered the message; one delivered before step 22.4b, as its envelope says.
     */
    Sender: {
      from: string;
      id: string | null;
      name: string | null;
      over?: string | null;
      how?: string;
      watch?: number;
      kind?: string | null;
      fields?: { [key: string]: unknown };
      by_user?: boolean;
      text: string;
    };
    /**
     * SentShown
     * @description A message sent from Chat, as the runtime keeps it until its harness has it: its send's id, words, when -- and,
     *     one another agent sent or a watch's news, who it is from.
     */
    SentShown: {
      cid: string | null;
      text: string;
      at: number;
      /** @description who it is from: another agent's message, or a watch's news (none: the user's) */
      sender?: components["schemas"]["Sender"];
    };
    /**
     * Session
     * @description A session the platform started (the agent layer's `session`), as the home's rows give it: with, a coordinator
     *     agent's, the part of the list it is over (folders/kept.py's `overs`; folders/home.py), the platform's.
     */
    Session: {
      session_id: string;
      gatherer: string;
      harness: string;
      cwd: string;
      permission_mode: string;
      created_at: string;
      turns: number;
      status: string;
      last_error: string | null;
      kept: number;
      model: string | null;
      started_as: string | null;
      ended: number;
      role: string | null;
      harness_id: string | null;
      queued?: string[];
      terminal?: boolean;
      answer?: components["schemas"]["AnswerShown"] | null;
      typed?: number | null;
      stopped_at?: number | null;
      shown?: components["schemas"]["Shown"] | null;
      box?: string | null;
      fullscreen?: boolean;
      pid?: number | null;
      since?: number | null;
      sent?: components["schemas"]["SentShown"][];
      over?: string | null;
      /** @description (32.3c2, AgentAPI 10.21) the client its runs run on; none: the home's */
      machine?: string | null;
    };
    /**
     * Shown
     * @description A dialog an agent's terminal shows that no hook reported (its driver's, as seen): its title, question, lines,
     *     options, the one its cursor is on, whether it is a menu shown as it starts, since when, and the options its harness
     *     ends after to update itself.
     */
    Shown: {
      title?: string | null;
      question?: string | null;
      lines?: string[];
      options?: string[];
      cursor?: number | null;
      menu?: boolean;
      since?: number | null;
      restarts?: number[];
      /** @description a panel made on the fly for a screen no rule of its harness knows (the runtime's panels.py): its `options` as the model read them, `details` a line about each, `field` the label of words it asks for (`secret`: not shown as typed); neither options nor field: asked, but too much for a panel */
      panel?: boolean;
      details?: string[];
      field?: string | null;
      secret?: boolean;
    };
    /**
     * StateWords
     * @description The state's own words of what an agent's status came of (knowledge's status.py `with_state`): its StatusCode, how
     *     its turn was cut off, when its newest call was hung up on, how its record says its turn stopped, and two facts of
     *     its harness.
     */
    StateWords: {
      code: components["schemas"]["StatusCode"];
      /** @description "esc", "closed" */
      cut_off: string | null;
      cut: number | null;
      stop: components["schemas"]["TurnStop"] | null;
      /** @description its harness puts a message Esc stopped before any answer back in its box */
      takes_back: boolean;
      /** @description the messages its harness holds for its turn's end go with its process */
      queue_ends: boolean;
    };
    /**
     * StatusCode
     * @description What an agent is doing. Only what the agent layer knows: whether the person has seen a finished turn (Finished)
     *     or kept the agent for later (Saved) is the application layer's to add.
     * @enum {string}
     */
    StatusCode: "starting" | "running" | "background" | "asking" | "idle" | "stopped" | "failed" | "error" | "closed";
    /**
     * StatusListed
     * @description (1.4) One of an app's [[status]] items.
     */
    StatusListed: {
      name: string;
      title: string;
      icon: string;
      command: string;
    };
    /**
     * StoppedNow
     * @description How a turn stopped short (knowledge's status.py `with_state`): interrupted (Esc), on an error it gave up on --
     *     when, its words, its HTTP status -- or cut off at a time alone.
     */
    StoppedNow: {
      /** @description interrupted, error */
      kind: string;
      at: number | null;
      text?: string | null;
      /** @description the error's HTTP status, or its harness's word for it */
      status?: unknown;
    };
    /**
     * StoppedSays
     * @description A harness's words for a turn stopped short: the mark before them, an interruption, an error (with its HTTP
     *     status, `{status}`, when known), and other reasons, by their names.
     */
    StoppedSays: {
      lead: string;
      interrupted: string;
      error: string;
      error_status?: string;
      reasons?: {
        [key: string]: string;
      };
    };
    /**
     * TakenBackNow
     * @description The message its harness put back in its box, stopped (Esc) before any of its answer came: its words, when, and
     *     when ag read the call before.
     */
    TakenBackNow: {
      text: string;
      at: number;
      since: number | null;
    };
    /** Task */
    Task: {
      id: number;
      name: string | null;
    };
    /**
     * TaskRunning
     * @description A task its harness runs in the background (the reducer's), with its last sign of life.
     */
    TaskRunning: {
      id: string;
      kind: string | null;
      label: string | null;
      started: number | null;
      output: string | null;
      event: number | null;
      event_at: number | null;
      written: number | null;
      active: number | null;
      /** whether the agent waits on it to go on with its work (true), or left it running once its work is done
       * (false: a server); null: its call did not say */
      waited_on?: boolean | null;
    };
    /**
     * Tasks
     * @description A gatherer's tasks (tasks.py), oldest first, and the task each item is in.
     */
    Tasks: {
      tasks: components["schemas"]["Task"][];
      tasked: {
        [key: string]: number;
      };
    };
    /**
     * ToolListed
     * @description A tool an app gives agents, and what handles its calls (its backend, or its panel).
     */
    ToolListed: {
      name: string;
      description: string;
      input_schema: {
        [key: string]: unknown;
      };
      handled_by: string;
    };
    /**
     * TurnStop
     * @description How its harness's record says the turn stopped, where that ended it (the reducer's `stop`): how, when, its error
     *     and HTTP status.
     */
    TurnStop: {
      how: string;
      at: number | null;
      error: string | null;
      status: unknown;
    };
  };
  responses: never;
  parameters: never;
  requestBodies: never;
  headers: never;
  pathItems: never;
}
export type $defs = Record<string, never>;
export type operations = Record<string, never>;
