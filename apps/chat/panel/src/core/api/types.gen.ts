// What the platform's routes answer, as generated from the Python server's OpenAPI schema (its models.py) until step
// 15.12a deleted that server: kept by hand since, until the platform's own TypeScript types take their place (DESIGN.md,
// "Step 15", choice 5). The page names these types through ./types.ts.
export interface paths {
  "/manifest.webmanifest": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Manifest
     * @description The page as an app (its web app manifest, which index.html links): its name and the icons a browser installs it
     *     with -- Chrome's "Install", Safari's "Add to Dock" -- and shows in the Dock or the task bar; opened in a window of
     *     its own at this platform's page.
     */
    get: operations["manifest_manifest_webmanifest_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/icons/{name}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * App Icon
     * @description One of the app's icons (icons/<name>, a PNG): those the manifest names, and Safari's (apple-touch-icon.png).
     */
    get: operations["app_icon_icons__name__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * The Page
     * @description The page: static/index.html, the vendored scripts in it (server.py's `page()`); or, not built yet, how to build
     *     it.
     */
    get: operations["the_page__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/index.html": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * The Page
     * @description The page: static/index.html, the vendored scripts in it (server.py's `page()`); or, not built yet, how to build
     *     it.
     */
    get: operations["the_page_index_html_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/assets/{name}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Assets
     * @description What the page's build made (static/assets/): its script and styles, kept by the browser for good (named by
     *     their content).
     */
    get: operations["assets_assets__name__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/vendor/{name}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Vendored
     * @description A vendored script or stylesheet the page has inside it (marked, DOMPurify, xterm.js and its add-ons), on its
     *     own, for the page in development (frontend/'s `vite`).
     */
    get: operations["vendored_vendor__name__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/avatars/{name}.svg": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Avatar
     * @description An avatar's picture (application_layer/server/avatars/<kind>/<name>.svg); ?bare=1: without its circle, the character alone
     *     (the Chat view's, at work). Kept by the browser a while (the list is drawn again often), its scripts never run
     *     even opened on its own: a picture put in the folder by hand is the reader's, not ours.
     */
    get: operations["avatar_avatars__name__svg_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/home": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * The Home
     * @description data.home(), each actor with its avatar (avatars.py's `assign`): read now, a page's first (its stream's after it,
     *     shared).
     */
    get: operations["the_home_api_home_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/saved": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Save
     * @description {gatherer, channel, saved}: the actor saved for later, or no longer (saved.py) -> every one saved
     *     (apps/organize.py).
     */
    post: operations["save_api_saved_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/groups/manage": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Manage Groups
     * @description `lighthouse groups` (lighthouse/cli/groups.py): the home's groups read, or changed by name, each change said first -- and only
     *     said, `dry_run` (folders/manage.py) -> {said: [lines], done, ...}.
     */
    post: operations["manage_groups_api_groups_manage_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/tasks": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Task
     * @description {gatherer, do, ...}: the gatherer's tasks changed (tasks.py) -> {tasks: every gatherer's, now, task?, attached?}:
     *     add, out, rename (apps/organize.py's `task_change` says each).
     */
    post: operations["task_api_tasks_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/seen": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Look
     * @description {seen: [[gatherer, channel, last], ...]}: those actors looked at, each with its `last` (seen.py) -> every one
     *     seen. Not rung: a home costs every stream a read of every gatherer; the page that looked has it, the others with
     *     their next home (KEEPALIVE at most).
     */
    post: operations["look_api_seen_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/stream": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Stream
     * @description Server-sent events, until the page goes: `home` (data.home()) and, with `gatherer` and `channel`, `agent`
     *     (data.agent(G, C)) at once -- each sent as soon as it is read -- then again each time they change. What Chat shows
     *     of an actor's conversation is not here: Chat's backend makes it (`chat/<agent>/watch`, apps/chat).
     *
     *     Woken by the platform's hub (hub.py), which the agent layer's changes ring -- ag's notifications or its fallback check
     *     (its knowledge/feed.py), as AgentAPI's `rings` brings them -- what the harness's own record of a session says (the
     *     user writing to it as it works, a question answered in its terminal, Esc) among them, as ag's hook records it --
     *     and every KEEPALIVE seconds a comment, or `home` if the time alone changed it (Running/Idle). `also` (JSON
     *     [[G2, C2], ...]): the page's other actors, its other panes, each sent the same way as `actor` {gatherer, channel,
     *     agent}: one stream for all a page shows, as a browser keeps few open. `agent` false (`agent=0`): no `agent`, nor an
     *     actor's -- the page follows each agent's detail through its `lighthouse` (agents.view: the Details view's), not read
     *     twice: the home alone, no `actor` (the page's own).
     */
    get: operations["stream_api_stream_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/files/changes": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Changes
     * @description Chat's backend's changes of the actor's to the file P since S (seconds; chat/<C>/changes).
     */
    get: operations["changes_api_files_changes_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/sessions": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Start
     * @description {gatherer, cwd?, permission_mode?, harness?, model?, alone?}: a new session -> the session (apps/organize.py's
     *     `start`, which agents.create is answered by too).
     */
    post: operations["start_api_sessions_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/discard": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Discard
     * @description {session_id}: one that never started -- no process of it running, no conversation of it in its gatherer
     *     (agents.py's `has_conversation`: an app's notes to an agent it started, which no model call has carried, are none) --
     *     forgotten: listed nowhere, nothing of it kept (sessions.py's `discard`) -> {}.
     */
    post: operations["discard_api_discard_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Listed
     * @description The apps found (each its manifest, its panel's origin), those whose manifest can't be read (`broken`), and --
     *     for gatherer G -- its open instances, the agents attached to each, and its tasks (tasks.py: which an app is in, read
     *     with them), with when they were read (`now`, as the home's: the page takes no tasks read before those it has).
     */
    get: operations["apps_listed_api_apps_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/open": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Open
     * @description The app's instance for the gatherer (and folder, for an app with one per folder or checkout): the open one, or
     *     a new one -- `reuse`, for an app with any number, one open at that folder and in no task, if there is one. With
     *     `channel`, that agent attached to it when they come to be in one task -- the app, in no task, put in the agent's;
     *     the agent, in none, in the app's (task_links.py's `link`) -- unless adding the app to an actor doesn't put it in a
     *     task (app_policy.py: "folder", "no"): then only opened.
     */
    post: operations["apps_open_api_apps_open_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/close": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Close
     * @description The instance closed: its agents detached, its backend told; out of its task (apps/organize.py's, apps.close's
     *     too).
     */
    post: operations["apps_close_api_apps_close_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/rename": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Rename
     * @description The instance named by the user (app_host.py's `rename`; "" takes the name back) -> the instance.
     */
    post: operations["apps_rename_api_apps_rename_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/attach": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Attach
     * @description An agent (its channel) attached to the instance by the reader: put in the app's task, so attached to its other
     *     apps too (task_links.py's `link`, `move`) -- the app in none, the app put in the agent's.
     */
    post: operations["apps_attach_api_apps_attach_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/detach": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Detach
     * @description An agent detached from the instance by the reader: in the app's task, taken out of it (task_links.py's
     *     `unlink`), so detached from its other apps too.
     */
    post: operations["apps_detach_api_apps_detach_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/events": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Events
     * @description The instance's events of TYPES (comma-separated) after row AFTER, as the app may read them.
     */
    get: operations["apps_events_api_apps_events_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/notify": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Notify
     * @description A notification of the instance's to the user, as its backend sends one (app_backend.py's Host.notify), checked as its
     *     backend's is -> {id}: the browser tests' way of sending one (a panel sends its own over its connection).
     */
    post: operations["apps_notify_api_apps_notify_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/notices/settle": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Notice Settle
     * @description An instance's open notification (`which`: its id, or its key) settled: `by` "user", dismissed from the list or a
     *     pop-up; "app", cleared as its app clears one (`app` then names it, and it may clear only its own).
     */
    post: operations["apps_notice_settle_api_apps_notices_settle_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/call": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Call
     * @description A tool of the app called by the user, as from its panel (a panel calls one over its connection; Lighthouse's tests
     *     call one so): the backend's answer, as MCP gives one.
     */
    post: operations["apps_call_api_apps_call_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/mcp/{actor}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Mcp
     * @description The apps' MCP server for an actor (tool_gateway.py): its gatherer's apps' tools, their instructions, and each
     *     call to the instance the actor is attached to.
     */
    post: operations["apps_mcp_mcp__actor__post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/agent": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Agent
     * @description What `lighthouse apps` lists for an actor: its gatherer's apps, their tools and instructions, and its instances.
     */
    post: operations["apps_agent_api_apps_agent_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/apps/mark/{name}.svg": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Mark
     * @description An app's mark (its manifest's `mark`), from the platform's own origin: the badge on an agent it started.
     */
    get: operations["apps_mark_apps_mark__name__svg_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/guard": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Guard
     * @description {path}: an agent of `gatherer` (`channel`) about to change `path` with its harness's own edit tools, asked by
     *     its guard (the agent layer's, edit_guard.py) -> {deny: why} when an app it is attached to refuses it (an app asking
     *     `edit_guard`).
     */
    post: operations["apps_guard_api_apps_guard_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/agent/call": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Agent Call
     * @description A tool called by an actor through `lighthouse apps call`: MCP's result, as its MCP server would give it.
     */
    post: operations["apps_agent_call_api_apps_agent_call_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/catalog": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Catalog
     * @description Every app installed (what it gives agents and costs them, what it may do, where it came from, its windows open,
     *     its data), the folders that couldn't load, and the apps that can be installed.
     */
    get: operations["apps_catalog_api_apps_catalog_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/stage": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Stage
     * @description A folder or git URL copied aside and its app.toml checked: what it is, its staging id, and -- one installed of
     *     that name -- what an update changes.
     */
    post: operations["apps_stage_api_apps_stage_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/install": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Install
     * @description The staged app (`id`) installed -- `update`: in place of the one installed. On in every group at once.
     */
    post: operations["apps_install_api_apps_install_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/discard": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Discard
     * @description A staged app removed, not installed.
     */
    post: operations["apps_discard_api_apps_discard_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/uninstall": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Uninstall
     * @description The app uninstalled: its windows close, its backend stops, agents lose its tools at their next start; its data
     *     kept unless `data`.
     */
    post: operations["apps_uninstall_api_apps_uninstall_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/settings": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    get?: never;
    put?: never;
    /**
     * Apps Settings
     * @description {app, agent?, on_task?}: the reader's choices of the app, from now on -- `agent`, started with an agent of its
     *     own when opened from a menu, or on its own (only for an app that can have one); `on_task`, what "+" on an actor or
     *     a task does with it (app_policy.py: one it can take; its manifest's own, no choice kept). Each checked before
     *     either is kept.
     */
    post: operations["apps_settings_api_apps_settings_post"];
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/requests": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Requests
     * @description The agents' requests waiting for the user (app_requests.py).
     */
    get: operations["apps_requests_api_apps_requests_get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
  "/api/apps/requests/{rid}": {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    /**
     * Apps Request
     * @description One request, as its agent's `lighthouse apps` waits on it.
     */
    get: operations["apps_request_api_apps_requests__rid__get"];
    put?: never;
    post?: never;
    delete?: never;
    options?: never;
    head?: never;
    patch?: never;
    trace?: never;
  };
}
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
      /** @description (step 30) its own list of what it plans to do, as its task tools left it */
      todos?: components["schemas"]["TodoItem"][];
      /** @description (step 30) when its list last changed */
      todos_at?: number | null;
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
      /** @description (AgentAPI 11.1, step 43 I3) the Lighthouse instance of the server it runs on, where another than this one: absent for this one's, and always in a whole home */
      instance?: components["schemas"]["AgentInstance"];
    };
    /**
     * AgentDetail
     * @description One agent over time (`detail`; knowledge's reads.py `agent`): its calls and their sizes, what is pending, what
     *     the user typed, its tasks, builds and checks, ag's own model calls for it, what all its calls sent.
     */
    AgentDetail: {
      gatherer: string;
      channel: string;
      harness: string | null;
      reads: components["schemas"]["ReadSizes"][];
      pending: components["schemas"]["Item"][];
      typed: components["schemas"]["TypedText"][];
      /** @description what the channel has since its latest call: the next call will carry it */
      after_read: components["schemas"]["Item"][];
      tasks: components["schemas"]["AgentTask"][];
      builds: components["schemas"]["BuildRun"][];
      checks: components["schemas"]["TaskCheck"][];
      rebuilds: number;
      llm: components["schemas"]["Llm"];
      usage: components["schemas"]["Usage"];
      llm_attributed_by_time: number;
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
     * AgentHistory
     * @description An agent's own events from a row (`agent_history`); `more` counts the rest.
     */
    AgentHistory: {
      first_row: number;
      last_row: number | null;
      items: components["schemas"]["HistoryItem"][];
      more: number;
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
     * AgentTask
     * @description A task ag made of the agent's history.
     */
    AgentTask: {
      index: number;
      name: string;
      description: string | null;
      first_row: number;
      last_row: number;
      tokens: number | null;
      started: number | null;
      ended: number | null;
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
     * Apps
     * @description The apps found (those of a slot of the screen's own among them, each its `slot`: Chat's "agent"), those whose
     *     manifest can't be read, and -- for a gatherer -- its open instances, the agents attached to each, and its tasks, with
     *     when they were read (`now`).
     */
    Apps: {
      apps: components["schemas"]["AppListed"][];
      broken: components["schemas"]["BrokenFolder"][];
      instances: components["schemas"]["Instance"][];
      attached: {
        [key: string]: string[];
      };
      /** @description the list's tree, read with them (the home's `nodes`, `items`) */
      nodes?: components["schemas"]["ListNode"][];
      items?: {
        [key: string]: string;
      };
      now?: number;
    };
    /**
     * Artifact
     * @description (AgentAPI 10.13) What an agent made for the user to look at, as Chat's view keeps it (@lighthouse/turns'
     *     artifacts.ts; found in its messages by the agent layer's finders, knowledge/history/artifacts.py): its kind, which
     *     picks how Chat shows it (chat/artifacts/registry.ts), its key, title, what was done to it (its first action kept),
     *     its version, what showing it needs; when it was last said, the event that said it, and its turn.
     */
    Artifact: {
      /** @description "page" (a published claude.ai page), "doc" (a Claude Doc), "html" (a page drawn live in a reply), ... */
      kind: string;
      key: string;
      title: string;
      /** @description "made", "changed" or "deleted" */
      action: string;
      version: string | null;
      /** @description a page's or a doc's {url}; an html page's {index}, its place among its reply's live blocks */
      show: {
        [key: string]: unknown;
      };
      at: number | null;
      row: number | null;
      n?: number | null;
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
     * Block
     * @description What a call did to a file (files.py's blocks), by `t`: the lines it read (`lines`, from `start`: None, not
     *     known), matches it found (`hits`: `rows`), a change (`diff`: `old` replaced by `new` at `at` -- None, not found --
     *     with the known lines `above` and `below`; `write`, `append`: its `lines`), what a command printed (`output`), an
     *     image its result holds (`image`: `row_id`, `id`), a note (`text`); `cut`, how many more lines there were.
     */
    Block: {
      t: string;
      lines?: string[];
      start?: number | null;
      cut?: number;
      rows?: [number, string][];
      at?: number | null;
      old?: string[];
      new?: string[];
      above?: [number, string][];
      below?: [number, string][];
      created?: boolean;
      row_id?: number;
      id?: string;
      text?: string;
    };
    /**
     * Broken
     * @description An app whose manifest can't be read.
     */
    Broken: {
      folder: string;
      name: string;
      error: string;
      origin: string;
    };
    /** BrokenFolder */
    BrokenFolder: {
      folder: string;
      error: string;
    };
    /**
     * BuildRun
     * @description A build of the agent's history (an analysis): why it started, how long it took, how it ended.
     */
    BuildRun: {
      build_id: number;
      status: string;
      started: number | null;
      finished: number | null;
      through_row: number | null;
      error: string | null;
      reason: string | null;
    };
    /**
     * CallRun
     * @description A turn's latest call, while nothing readable followed it (files.py's `last`).
     */
    CallRun: {
      text: string;
      call: unknown;
      running: boolean;
      error: boolean;
      output: string;
      exit?: number | string | null;
      took?: string | null;
      id: string | null;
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
     * Catalog
     * @description The Apps page (/api/apps/catalog): every app installed, those it can install, and those it can't read.
     */
    Catalog: {
      installed: components["schemas"]["InstalledApp"][];
      available: components["schemas"]["IndexApp"][];
      found: components["schemas"]["Found"];
      broken: components["schemas"]["Broken"][];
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
     * Changes
     * @description What an update changes that the user should see.
     */
    Changes: {
      version: string[];
      tools_added: string[];
      tools_gone: string[];
      can_added: string[];
      own_process: boolean;
    };
    /**
     * ChatView
     * @description What Chat shows of an actor's conversation, as Chat's backend makes it of the agent's events (apps/chat/backend:
     *     view/chat.ts; GET /api/chat).
     */
    ChatView: {
      /**
       * @description of its turns, those asked for -- the latest (files.py's WINDOW), unless others are: the first `turns_from`, of
       *     `turns_count`
       */
      turns: components["schemas"]["Turn"][];
      turns_from?: number;
      turns_count?: number;
      /** @description an earlier turn asked for being read (step 36): the turn, how many turns the read has come back over, of how many */
      reading?: { from: number; done: number; total: number } | null;
      opening: components["schemas"]["Opening"] | null;
      current: components["schemas"]["Current"];
      waiting: components["schemas"]["Waits"][];
      /** @description the message Esc took back, before any of its answer came */
      taken_back: components["schemas"]["TakenBack"] | null;
      /** @description the messages the actor's runtime took and never gave it, and why (AgentAPI 10.36's AgentNow `unsent`) */
      unsent?: components["schemas"]["Unsent"][];
      /** @description what the messages held for the actor wait for, once they have waited a while: its tools, by name (AgentNow `waiting_for`) */
      waiting_for?: string | null;
      /** @description its run was started without Lighthouse's tools, the server away: its harness's own alone until it is started again */
      native_only?: boolean;
      version: unknown[];
      /** @description what the agent made for the user to look at in all its turns, the latest said first */
      artifacts?: components["schemas"]["Artifact"][];
    };
    /**
     * Command
     * @description A call of a turn, as its commands list it (files.py's `commands`): with the files it touched, and what it did to
     *     each (git's, as it ran, apart); a skill the user loaded with its /name, a call of its own (`loaded`).
     */
    Command: {
      text: string;
      call: unknown;
      running: boolean;
      error: boolean;
      output: string;
      exit?: number | string | null;
      took?: string | null;
      files: string[];
      loaded?: boolean;
      did?: {
        [key: string]: string[];
      };
      git?: {
        [key: string]: string[];
      };
      changed?: [number, number] | null;
      /** @description how much of it the list holds (the agent layer's turn_files, step 36): its kind alone (`shape`), its
       *     folded row, or -- left out -- all of it */
      have?: "kind" | "line";
      shape?: string | null;
      /** @description which lighthouse_exec program it is of (the agent layer's calls.py `opened`): the program's id, its place
       *     there and how many calls it made, its row's line (its description), whether it failed -- its first whole, also
       *     its code and what it printed (null: not known, one a Codex script ran) */
      program?: {
        id: string | null;
        n: number;
        of: number;
        text: string;
        error: boolean;
        running?: boolean;
        code?: string;
        output?: string | null;
      };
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
     * Current
     * @description The latest turn's state (Chat's view's `current`): a turn opening, at work, asking the user, done, stopped short
     *     (`stopped`: how), or no turn yet; the turn it is ("opening": the opening); what it does, and its calls failing.
     */
    Current: {
      /** @enum {string} */
      state: "opening" | "working" | "asking" | "done" | "stopped" | "idle";
      turn: number | "opening" | null;
      doing: components["schemas"]["Doing"] | null;
      failing: components["schemas"]["FailingNow"] | null;
      asking: components["schemas"]["AskView"] | null;
      stopped: components["schemas"]["Stopped"] | null;
    };
    /**
     * DescribedApp
     * @description An app as its manifest describes it (app_catalog.py's `described`): its words, what agents get of it, what it may
     *     do, where it came from.
     */
    DescribedApp: {
      name: string;
      label: string;
      description: string;
      origin: string;
      kind: string;
      source: string;
      version: string;
      mark: boolean;
      commit: string;
      installed_at: unknown;
      access: string;
      with_agent: boolean;
      opens_with_agent: boolean;
      instances: string;
      /** @enum {string} */
      on_task: "join" | "folder" | "no";
      /** @enum {string} */
      on_task_own: "join" | "folder" | "no";
      on_task_can: ("join" | "folder" | "no")[];
      tools: string[];
      tokens: number;
      can: string[];
      adds: string[];
      own_process: boolean;
      panel: boolean;
      schedules: string[];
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
     * Doing
     * @description What the agent does now: a call, or thinking.
     */
    Doing: {
      kind: string;
      id?: string | null;
      text?: string;
    };
    /**
     * EventInParts
     * @description One event in parts, as the transcript shows it (`event_parts`; knowledge's parts.py `event_parts`).
     */
    EventInParts: {
      row_id: number;
      type: string;
      parts: components["schemas"]["Part"][];
    };
    /**
     * Failed
     * @description A route's answer when it has none to give: its gatherer has no database yet, nothing is stored, or the read
     *     failed (the stream's `agent` and `chat`).
     */
    Failed: {
      error: string;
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
     * Files
     * @description An actor's turns, and the one shown (`turn`, its index; the latest, unless one is picked) with its files and
     *     commands (/api/files).
     */
    Files: {
      /** @description the latest of its turns (files.py's WINDOW): the first `turns_from`, of `turns_count` */
      turns: components["schemas"]["Turn"][];
      turns_from?: number;
      turns_count?: number;
      turn: number | null;
      /** @description its files: the head Chat asks for first leaves them out (fetched as the panel wants them) */
      files?: components["schemas"]["TurnFile"][];
      commands: components["schemas"]["Command"][];
      /** @description how many commands the turn made */
      count?: number;
      home: string;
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
     * Found
     * @description The apps the server found added, gone or changed as it read their folders again.
     */
    Found: {
      added: string[];
      gone: string[];
      changed: string[];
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
     * HistoryItem
     * @description An event of an agent's own history (knowledge's reads.py `history`): its type (`name`), size, time and text
     *     (`clipped`: how much more there is); after its newest, what is pending, as a context lists it.
     */
    HistoryItem: {
      row_id: number | null;
      name: string;
      tokens: number;
      at: number | null;
      clipped: number;
      text: string;
      position?: number | null;
      group?: string;
      made_id?: number | null;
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
      cwd: string;
      permission_modes: string[];
      terminals: boolean;
      /** @description the harnesses a new session can run on here */
      harnesses: string[];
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
     * HomeChange
     * @description A record of the home changed (lighthouse/platform/src/overview/patch.ts), named by its kind and id -- the keys on the way to it
     *     from the home: an agent's, its group's name and its channel -- with `set` and `unset` (some of its own fields, new
     *     or changed, and gone), `put` (the record whole) or `delete`.
     */
    HomeChange: {
      kind: string;
      id: (string | number)[];
      /** @description its own fields, new or changed; a field that holds records, their keys in order */
      set?: {
        [key: string]: unknown;
      };
      unset?: string[];
      put?: unknown;
      delete?: boolean;
    };
    /**
     * HomePatch
     * @description The stream's `home-patch`: the changes that make the home of version `base` -- the stream's `home`, which has
     *     its `v`, or its last `home-patch` -- the home of version `v`.
     */
    HomePatch: {
      v: number;
      base: number;
      changes: components["schemas"]["HomeChange"][];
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
     * IndexApp
     * @description An app of Lighthouse's index, to install from git: being installed by the home's first run, or failed there (why);
     *     its data, kept from before, if it has any.
     */
    IndexApp: {
      name: string;
      label: string;
      description: string;
      origin: string;
      kind: string;
      source: string;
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
      data: components["schemas"]["AppData"];
      failed?: string | null;
      needs: string;
      /** @description its own settings (installed: each with its value), the Apps page's to set */
      settings?: components["schemas"]["AppSetting"][];
      default: boolean;
      state: string;
      error: string;
    };
    /**
     * InstalledApp
     * @description An app installed: with its windows open, its data, and why its backend failed (None: it didn't).
     */
    InstalledApp: {
      name: string;
      label: string;
      description: string;
      origin: string;
      kind: string;
      source: string;
      version: string;
      mark: boolean;
      commit: string;
      installed_at: unknown;
      access: string;
      with_agent: boolean;
      opens_with_agent: boolean;
      instances: string;
      /** @enum {string} */
      on_task: "join" | "folder" | "no";
      /** @enum {string} */
      on_task_own: "join" | "folder" | "no";
      on_task_can: ("join" | "folder" | "no")[];
      tools: string[];
      tokens: number;
      can: string[];
      adds: string[];
      own_process: boolean;
      panel: boolean;
      schedules: string[];
      open: {
        [key: string]: number;
      };
      data: components["schemas"]["AppData"];
      failed: string | null;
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
     * Instance
     * @description An app's open instance (app_backend.py's `Instance`): `name`, the user's ("": not named), shown over its `title`.
     */
    Instance: {
      id: string;
      app: string;
      gatherer: string;
      folder: string | null;
      title: string;
      data: {
        [key: string]: unknown;
      };
      name: string;
    };
    /**
     * Item
     * @description An item of a context (knowledge's reads.py `context`), or one the next call will carry: an event, ag's made item,
     *     a preamble's part -- its kind's group, its size and text (`clipped`: how much more there is).
     */
    Item: {
      position: number | null;
      group: string;
      name: string;
      tokens: number;
      row_id: number | null;
      made_id: number | null;
      at: number | null;
      clipped: number;
      text: string;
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
     * Llm
     * @description ag's own model calls for the agent, by what they were for.
     */
    Llm: {
      by_purpose: components["schemas"]["LlmRow"][];
      total: components["schemas"]["LlmTotal"];
      calls: components["schemas"]["LlmCall"][];
    };
    /**
     * LlmCall
     * @description One of ag's own model calls for the agent.
     */
    LlmCall: {
      purpose: string | null;
      started: number | null;
      seconds: number | null;
      tokens_in: number;
      tokens_out: number;
    };
    /**
     * LlmRow
     * @description ag's own model calls for the agent, for one purpose.
     */
    LlmRow: {
      purpose: string;
      calls: number;
      tokens_in: number;
      tokens_out: number;
      seconds: number;
      errors: number;
      cost: number;
      unpriced: number;
      models: string[];
    };
    /**
     * LlmTotal
     * @description ag's own model calls for the agent, all told.
     */
    LlmTotal: {
      calls: number;
      tokens_in: number;
      tokens_out: number;
      errors: number;
      cost: number;
      unpriced: number;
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
       * @description (step 35) a folder's own group setting, where it has one -- the group what starts in it gets: a
       *     group's name, or "self:" (on its own); none: unset, its parent's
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
    };
    /**
     * Opening
     * @description A turn sent and not stored yet (Chat's view's `opening`: its backend's, apps/chat/backend): its message, the send it is, when it was sent, whether
     *     the session has it (`seen`), not had for long (`unseen`), and stopped before its harness recorded anything.
     */
    Opening: {
      text: string;
      cid: string | null;
      began: number;
      seen: boolean;
      unseen: boolean;
      stopped?: components["schemas"]["Stopped"] | null;
      sender?: components["schemas"]["Sender"];
    };
    /**
     * Part
     * @description A part of an event, as its harness's rules read it, whatever harness wrote it (knowledge's parts.py `parts`), by
     *     `kind`: "text" (`role`: user, assistant, system), "thinking" ("" when encrypted), "call" (`id`, `name`, `input`;
     *     what it does and how it is shown, as its harness's rules read it: `action`, `view`; a script's `calls`), "result"
     *     (its call's `id`, `error`, `text`; its harness's lines about the run taken off, `shown`, and what they said: `exit`,
     *     `took`), "note" (`name`, `text`; what its harness's rules read of it: `said`) -- and what the agent layer's reading
     *     of it says beside, where asked (`events`): a call's `label`, a shell command's `writes`, a result's `spawned`, a
     *     skill's call that loaded it, a message another agent sent or a watch's news who it is from (`sender`, on its first
     *     part of the user's words).
     */
    Part: {
      kind: string;
      role?: string;
      text?: string;
      /** @description an agent's text's: the type it gave it (persistent_message, progress_update), its marker off `text` */
      message_type?: string | null;
      id?: string | null;
      name?: string | null;
      input?: unknown;
      action?: unknown;
      view?: {
        [key: string]: unknown;
      };
      calls?: components["schemas"]["ToolCall"][];
      error?: boolean;
      shown?: unknown;
      exit?: unknown;
      took?: unknown;
      said?: components["schemas"]["PartSaid"];
      label?: string;
      /**
       * @description a shell command's: the files it says it changes (lighthouse/utils/files' `says_writes`), read from no directory --
       *     each as the command names it, a relative one from where it runs; none where it says none
       */
      writes?: string[];
      spawned?: components["schemas"]["Spawned"];
      loaded_by?: string;
      files?: {
        [key: string]: unknown;
      };
      sender?: components["schemas"]["Sender"];
    };
    /**
     * PartSaid
     * @description What its harness's rules read of a note: its kind, and the detail of it.
     */
    PartSaid: {
      kind: string;
      detail: {
        [key: string]: unknown;
      };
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
     * ReadItems
     * @description The context a call sent (`read`; knowledge's reads.py `context`), in order; what the harness sent besides its
     *     messages (`preamble`).
     */
    ReadItems: {
      read_id: number;
      cut: unknown;
      at: number | null;
      basis: unknown;
      real_tokens: number | null;
      tokens: number;
      preamble: components["schemas"]["Item"][];
      not_counted: number | null;
      items: components["schemas"]["Item"][];
    };
    /**
     * ReadSizes
     * @description A model call ag answered (a read) and its sizes.
     */
    ReadSizes: {
      read_id: number;
      at: number | null;
      row_id: number | null;
      basis: unknown;
      recorded_tokens: number | null;
      est_tokens: number | null;
      real_tokens: number | null;
      limit_tokens: number | null;
      sent_tokens: number | null;
      preamble_tokens: number | null;
      /** @description the tasks begun by then */
      tasks: number;
      rebuild: boolean;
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
     * Reply
     * @description A message of the agent's in a turn (files.py's `replies`): what it said, a run of its thinking, or a note of its
     *     harness's (a subagent's report handed back, another session's message).
     */
    Reply: {
      kind: string;
      text?: string;
      /** @description the live preview this saved reply replaces */
      preview?: string;
      /** @description thinking's runs; none readable when encrypted */
      texts?: string[];
      /** @description a report's task, or the session a message came from; a subagent's name as it was started */
      name?: string | null;
      /** @description a subagent's (kind "subagent": an actor its turn started): the actor's id */
      id?: string;
      /** @description a report's (kind "report") whose subagent a turn not read yet started (step 36): said so */
      earlier?: boolean;
      /** @description an artifact's (kind "artifact": a page it published, its card where its call came back) */
      artifact?: components["schemas"]["Artifact"];
      /** @description (step 30) an app's note given as the agent worked (kind "app_note"), or another agent's message or a
       *     notice written while the turn ran or starting the agent working again after it (kind "received"): who it is from */
      sender?: components["schemas"]["Sender"];
      /** @description an agent's message's (kind "text"): the type it gave it -- persistent_message (always shown) or
       *     progress_update (folded once past); none where it gave none (message_types.py) */
      message_type?: string | null;
      /** @description an agent's message's (kind "text") that an answer of its ended with, no tool called after it: its reply then,
       *     shown whole where it came though the turn went on (@lighthouse/turns' heads.ts) */
      ends_turn?: boolean;
      /** @description a message not the user's (`received`) that started the agent working again after the turn, not written as it ran */
      anew?: boolean;
      /** @description a message the agent sent another actor (kind "sent"), where it sent it */
      sent?: components["schemas"]["SentMessage"];
      /** @description how many of the turn's calls came before it */
      after: number;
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
     * @description Who a message an agent was given is from, where another agent sent it, a watch's news told it, an app sent its own message or a prompt the agent scheduled for itself fired (lighthouse/agents/model/sender.py): `from` "actor", "coordinator", "update" (a watch's news), "app" or "schedule" (a prompt it scheduled, which its harness sends as the user's: Claude Code's ScheduleWakeup, CronCreate, a /loop's); the sender's `id` (a coordinator agent's None where it named none; news: the actor watched; an app's: its name; a schedule's: its task's), an actor's `name`, a coordinator agent's `over` (its scope's label), news' `how` and `watch`, an app's `kind` (which of the messages its manifest declares it is), `fields` (that message's data) and `by_user` (whether its words are the user's own, which the app carries: else the app's own), the message's own words (`text`). As the runtime recorded it as it delivered the message -- a scheduled prompt, as the harness's own record says it fired; one delivered before step 22.4b, as its envelope says.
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
     * SentMessage
     * @description A message the actor sent another (files.py's `sent`: `lighthouse actors send`, or a new actor started with it).
     */
    SentMessage: {
      text: string;
      kind: string | null;
      to: string | null;
      to_name: string | null;
      at: number | null;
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
      /** (AgentAPI 11.13) on an instance whose data is a copy: why the server refused for good what it changed of the
       * session while it could not reach it */
      not_kept?: string;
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
     * Source
     * @description A call that touched a file (files.py's sources): what it did to it, by kind; how (`via`); the lines its changes
     *     added and removed. What git did as it ran is one apart (`git`). Where ag's hook server checked it on disk,
     *     `checked` (None: nothing to match), and `unnamed`, the file changed as it ran but the call doesn't name it.
     *     Its lines (`blocks`) are left out of a turn's list of files (Chat's backend's `files`), `created` saying
     *     whether it created the file; `file` gives them, one file at a time.
     */
    Source: {
      via: string;
      kind: string;
      kinds: string[];
      error: boolean;
      call: unknown;
      blocks?: components["schemas"]["Block"][];
      created?: boolean;
      at: number | null;
      changed: [number, number] | null;
      git?: boolean;
      checked?: boolean | null;
      unnamed?: boolean;
    };
    /**
     * Spawned
     * @description The agent a result says a call spawned: its id, name, and whether it runs on after.
     */
    Spawned: {
      id: string;
      name: string;
      later: boolean;
    };
    /**
     * Staged
     * @description An app copied aside and checked (/api/apps/stage), to be installed or discarded: and the one installed of its
     *     name, with what installing it would change.
     */
    Staged: {
      name: string;
      label: string;
      description: string;
      origin: string;
      kind: string;
      source: string;
      version: string;
      mark: boolean;
      commit: string;
      installed_at: unknown;
      access: string;
      with_agent: boolean;
      opens_with_agent: boolean;
      instances: string;
      /** @enum {string} */
      on_task: "join" | "folder" | "no";
      /** @enum {string} */
      on_task_own: "join" | "folder" | "no";
      on_task_can: ("join" | "folder" | "no")[];
      tools: string[];
      tokens: number;
      can: string[];
      adds: string[];
      own_process: boolean;
      panel: boolean;
      schedules: string[];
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
      id: string;
      installed?: components["schemas"]["DescribedApp"];
      changes?: components["schemas"]["Changes"];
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
     * Stopped
     * @description How a turn stopped short (the agent layer's `stopped`): interrupted (Esc), on an error it gave up on, its
     *     process closed under it, or another reason its harness gives.
     */
    Stopped: {
      kind: string;
      at?: number | null;
      text?: string | null;
      status?: number | string | null;
      reason?: string | null;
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
     * Stream
     * @description The page's stream (/api/stream: server-sent events), each event's data by its name: `home`; with an actor, its
     *     `agent`; the page's other actors, each an `actor`.
     */
    Stream: {
      home?: components["schemas"]["Home"];
      /** @description the home's changes since the `home` or `home-patch` before */
      "home-patch"?: components["schemas"]["HomePatch"];
      agent?: components["schemas"]["AgentDetail"] | components["schemas"]["Failed"];
      actor?: components["schemas"]["StreamActor"];
    };
    /**
     * StreamActor
     * @description Another actor the page shows (the stream's `actor`): its agent.
     */
    StreamActor: {
      gatherer: string;
      channel: string;
      agent?: components["schemas"]["AgentDetail"] | components["schemas"]["Failed"];
    };
    /**
     * TakenBack
     * @description The message its harness put back in its box, stopped (Esc) before any of its answer came (the agent layer's
     *     `taken_back`): its words, when, and when ag read the call before.
     */
    TakenBack: {
      text: string;
      at: number;
      since: number | null;
      /** @description the send it was, from Chat (Chat's view's) */
      cid?: string | null;
    };
    /**
     * Unsent
     * @description A message the actor's runtime took and never gave it (AgentAPI's UnsentShown): its send, words, when, why --
     *     and, another's, who it is from.
     */
    Unsent: {
      cid?: string | null;
      text: string;
      at: number;
      why: string;
      sender?: components["schemas"]["Sender"];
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
     * TaskCheck
     * @description A check of whether a message began a new task.
     */
    TaskCheck: {
      row_id: number | null;
      asked: number | null;
      decided: number | null;
      new_task: boolean | null;
      why: string | null;
    };
    /**
     * TaskRunning
     * @description A task its harness runs in the background (the reducer's), with its last sign of life.
     */
    /**
     * TodoItem
     * @description (step 30) One item of an agent's own list of what it plans to do: its id, what it is, what the agent says as it does it, its status ("pending", "in_progress", "completed").
     */
    TodoItem: {
      id: string;
      text: string;
      active_form: string | null;
      status: string;
    };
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
     * ToolCall
     * @description A call a script makes (codex's code mode), as its harness's rules read it.
     */
    ToolCall: {
      name: string | null;
      input: unknown;
      action: unknown;
      view: {
        [key: string]: unknown;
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
     * Transcript
     * @description An agent's transcript (`transcript`): its events, oldest first; whether it has earlier ones, and whether these
     *     reach its newest.
     */
    Transcript: {
      items: components["schemas"]["TranscriptItem"][];
      earlier: boolean;
      newest: boolean;
    };
    /**
     * TranscriptItem
     * @description An event of the transcript: stored (its row), or pending (none).
     */
    TranscriptItem: {
      row_id: number | null;
      type: string;
      at: number | null;
      parts: components["schemas"]["Part"][];
    };
    /**
     * Turn
     * @description A turn (files.py's): the user's message, what the agent said and did, how it ended.
     */
    Turn: {
      n: number;
      row_id: number | null;
      /** @description held by its message alone (a first read's earlier turns, step 36): what it did read once asked for --
       *     `calls` and `replied` counted meanwhile */
      bare?: boolean;
      replied?: boolean;
      at: number | null;
      /** @description its last event's time */
      end: number | null;
      text: string;
      replies: components["schemas"]["Reply"][];
      now: components["schemas"]["Doing"] | null;
      more: components["schemas"]["UserMessage"][];
      /** @description its latest call, while nothing readable followed it */
      last: components["schemas"]["CallRun"] | null;
      stopped: components["schemas"]["Stopped"] | null;
      /** @description its calls, as many as its commands list */
      calls: number;
      /** @description latest Codex program record, for refreshing the commands */
      program_at?: number;
      /** @description what the user's message is, as its harness's wrapper says (harness_kit's `words`) */
      kind: string;
      /** @description what the avatar acts out */
      work: components["schemas"]["Work"];
      /** @description a `!` command's output */
      output?: string | null;
      /** @description Chat's view's: the send it is (sent from Chat), and when its message was sent */
      cid?: string | null;
      began?: number | null;
      /** @description its message another agent's, or a watch's news: who it is from */
      sender?: components["schemas"]["Sender"];
      /** @description what it made for the user to look at, once each */
      artifacts?: components["schemas"]["Artifact"][];
    };
    /**
     * TurnFile
     * @description A file a turn touched (files.py's `files`): what each call did to it, by kind; the lines added and removed.
     */
    TurnFile: {
      path: string;
      kinds: string[];
      created: boolean;
      changed: [number, number] | null;
      /** @description what git changed of it as the turn's commands ran: its kinds */
      git: string[];
      sources: components["schemas"]["Source"][];
      temporary: boolean;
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
    /**
     * TypedText
     * @description What the user wrote to the session as it worked, or sent between turns (the store's agent_records.py `typed`).
     */
    TypedText: {
      text: string;
      at: number | null;
      sent: number | null;
      joins: boolean;
      chat?: boolean;
    };
    /**
     * Usage
     * @description Every item every call of the agent sent, added up by kind (knowledge's reads.py `_usage`).
     */
    Usage: {
      tokens: number;
      entries: components["schemas"]["UsageEntry"][];
      not_counted: number;
      calls: number;
      real_tokens: number;
      real_calls: number;
    };
    /**
     * UsageEntry
     * @description One kind of what all calls sent, added up.
     */
    UsageEntry: {
      group: string;
      name: string;
      items: number;
      tokens: number;
    };
    /**
     * UserMessage
     * @description A message of the user's written while a turn ran (`more`), with its send's id, sent from Chat (Chat's view's);
     *     one another agent sent, or a watch's news, who it is from (`sender`).
     */
    UserMessage: {
      text: string;
      row_id: number | null;
      at: number | null;
      kind: string;
      cid?: string | null;
      sender?: components["schemas"]["Sender"];
    };
    /**
     * Waits
     * @description What waits for the agent's next step (Chat's view's `waiting`): held by its harness for its turn's end
     *     ("queued"), sent from Chat while it worked ("chat"), or in the platform's own queue for it ("platform").
     */
    Waits: {
      text: string;
      cid: string | null;
      /** @enum {string} */
      how: "queued" | "chat" | "platform";
      sender?: components["schemas"]["Sender"];
    };
    /**
     * Work
     * @description What an actor's turn is doing, from its calls (Chat's backend's work.ts `summary`): the kind of its newest call
     *     running, of its newest call, its subagents running, its newest call ended, the calls that failed in a row.
     */
    Work: {
      doing: string | null;
      last: string | null;
      helpers: number;
      ended: components["schemas"]["WorkEnded"] | null;
      failed: number;
    };
    /** WorkEnded */
    WorkEnded: {
      /** @description its call's id */
      id: string | null;
      kind: string;
      ok: boolean;
      at: number;
    };
  };
  responses: never;
  parameters: never;
  requestBodies: never;
  headers: never;
  pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
  manifest_manifest_webmanifest_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  app_icon_icons__name__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        name: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  the_page__get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  the_page_index_html_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  assets_assets__name__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        name: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  vendored_vendor__name__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        name: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  avatar_avatars__name__svg_get: {
    parameters: {
      query?: {
        bare?: string;
      };
      header?: never;
      path: {
        name: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  the_home_api_home_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Home"];
        };
      };
    };
  };
  save_api_saved_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  manage_groups_api_groups_manage_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  task_api_tasks_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  look_api_seen_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  stream_api_stream_get: {
    parameters: {
      query?: {
        gatherer?: string | null;
        channel?: string | null;
        also?: string | null;
        agent?: boolean;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "text/event-stream": components["schemas"]["Stream"];
        };
      };
    };
  };
  changes_api_files_changes_get: {
    parameters: {
      query: {
        gatherer: string;
        channel: string;
        path: string;
        since: number;
        cwd?: string;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  start_api_sessions_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  discard_api_discard_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_listed_api_apps_get: {
    parameters: {
      query?: {
        gatherer?: string;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Apps"];
        };
      };
    };
  };
  apps_open_api_apps_open_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Instance"];
        };
      };
    };
  };
  apps_close_api_apps_close_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_rename_api_apps_rename_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_attach_api_apps_attach_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_detach_api_apps_detach_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_events_api_apps_events_get: {
    parameters: {
      query?: {
        app?: string;
        gatherer?: string;
        instance?: string;
        types?: string;
        after?: number;
        channel?: string;
        limit?: number;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_notify_api_apps_notify_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_notice_settle_api_apps_notices_settle_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_call_api_apps_call_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_mcp_mcp__actor__post: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        actor: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_agent_api_apps_agent_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_mark_apps_mark__name__svg_get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        name: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_guard_api_apps_guard_post: {
    parameters: {
      query: {
        gatherer: string;
        channel: string;
      };
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_agent_call_api_apps_agent_call_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_catalog_api_apps_catalog_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Catalog"];
        };
      };
    };
  };
  apps_stage_api_apps_stage_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": components["schemas"]["Staged"];
        };
      };
    };
  };
  apps_install_api_apps_install_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_discard_api_apps_discard_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_uninstall_api_apps_uninstall_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_settings_api_apps_settings_post: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_requests_api_apps_requests_get: {
    parameters: {
      query?: never;
      header?: never;
      path?: never;
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
  apps_request_api_apps_requests__rid__get: {
    parameters: {
      query?: never;
      header?: never;
      path: {
        rid: string;
      };
      cookie?: never;
    };
    requestBody?: never;
    responses: {
      /** @description Successful Response */
      200: {
        headers: {
          [name: string]: unknown;
        };
        content: {
          "application/json": unknown;
        };
      };
    };
  };
}
