<div align="center">

<img src="assets/hero.svg" alt="Lighthouse" width="560">

# Lighthouse: A Platform for Omniscient Agents

[![Blog](https://img.shields.io/badge/Blog-read%20more-purple)](https://ai-lighthouse-project.github.io/)
[![Docs](https://img.shields.io/badge/Docs-ai--lighthouse--project.github.io%2Fdocs-green)](https://ai-lighthouse-project.github.io/docs/)
[![Works with Claude Code, Codex, Antigravity, OpenCode and Pi](assets/works-with.svg)](#quickstart)

[What is Lighthouse](#what-is-lighthouse) · [Install](#install) · [Quickstart](#quickstart) · [Apps](#apps) · [Desktop app](#desktop-app) · [Agents working together](#agents-working-together) · [How it works](#how-it-works) · [Extending Lighthouse](#extending-lighthouse) · [Developing Lighthouse](#developing-lighthouse)

</div>

---

## What is Lighthouse

Lighthouse is a platform where AI agents work with you across different apps (notes, a browser, Slack, a LaTeX
editor, or an app you build yourself), and know what you and your other agents have done in each of them. Lighthouse
separates **apps** from **agents**: agents are persistent users of the apps, like you, and every agent and app
shares one context, managed by the [Actor-Gatherer framework](https://ai-lighthouse-project.github.io/posts/actor-gatherer/).
Lighthouse:

- **Gives agents the overall context:** what you asked other agents, what they did, and what you did yourself in
  any app, so a requirement you stated once doesn't need repeating in the next task or the next app,
- **Provides agents as a service for apps:** an app can use persistent agents that already know your context,
  without running agents or managing context itself, and
- **Runs on existing harnesses:** Claude Code, Codex, Antigravity, OpenCode and Pi.

Without Lighthouse, each app has its own agent with its own context, and none of them sees what you did elsewhere: an
agent helping you write a blog post doesn't know about the code you just changed with another agent.

<p align="center">
  <img src="assets/overview.png" alt="Left: Slack, Chat and Browser each run their own agent with its own context, and the user uses each one separately. Right: in Lighthouse, the user uses all applications (Chat, Notes, Browser, Slack), which connect to an agent layer of persistent agents sharing one context." width="900">
</p>
<p align="center"><em>Left: each app has its own agent and context. Right: in Lighthouse, persistent agents share one
context and can use every app through one interface.</em></p>

---

## Install

<sub>Requires Python 3.11+ and [Node.js](https://nodejs.org) 22.13+.</sub>

```bash
brew install python node                                 # the requirements, on macOS with Homebrew
git clone https://github.com/ai-lighthouse-project/lighthouse && cd lighthouse
python3 -m venv .venv && .venv/bin/pip install -e .      # installs Lighthouse
source .venv/bin/activate                                # puts `lighthouse` on your PATH
```

<sub>On Linux, install `python3`, `python3-venv` and `git` with your package manager, and Node.js 22 from
[nodejs.org](https://nodejs.org/en/download): most distributions ship an older one.</sub>

### Set the Gatherer's model

Lighthouse manages context with [Actor-Gatherer](https://ai-lighthouse-project.github.io/posts/actor-gatherer/), whose Gatherer
needs a model. The simplest choice is a coding agent on your own Claude or ChatGPT login:

```bash
lighthouse config model claude-code/sonnet                  # runs Claude Code for the Gatherer
lighthouse config model codex/gpt-6-sol                     # runs Codex; needs pip install -e ".[codex]"
```

Or use any model [LiteLLM](https://docs.litellm.ai/docs/providers) supports, named as `provider/model`, with that
provider's API key set:

```bash
lighthouse config model openai/gpt-6-sol                    # the key from OPENAI_API_KEY
export OPENAI_API_KEY=...
```

`lighthouse config model` alone shows the current model. You can also set it in Lighthouse's Settings, under **Gatherer
model**.

## Quickstart

Start Lighthouse:

```bash
lighthouse start                                            # opens http://127.0.0.1:4200; slower the first time
lighthouse start desktop                                    # or in the desktop app
```

A new local setup runs the client in `~/.lighthouse` and the data server in `~/.lighthouse-server`, each with its own
supervisor. An existing combined setup can adopt this layout with `lighthouse server split`.

The first start also installs Lighthouse's [apps](#apps) in the background. Then start an agent: a new tab shows a box
that says **Message a new agent**. Type what you want done and press Enter. Under the box you choose:

- **In:** the group the agent joins. Agents in the same group share context, so each one knows what the others
  have done, whichever coding agent runs them. Agents in different groups don't share context.
- **Directory:** the folder the agent works in.
- **On:** the coding agent that runs it, such as Claude Code or Codex.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="assets/new-actor-dark.png"><img src="assets/new-actor.png" alt="A new tab: the box Message a new agent, holding a request to plan a release on a Notes page and do its first to-do, with In catalogue, Directory /tmp/catalogue and On Claude Code under it; below, buttons to open Browser, DocWriter, Files, LaTeX Editor, Notes, Paper news, Slack and Terminal." width="600"></picture>
</p>

The agent appears in the list on the left, where you can follow it and keep talking to it in its Chat.

### Working across apps

Apps open beside an agent's Chat, in the same tab: ⌘-click an app in the list, or click a link the agent gives you.
Agents use the same apps you do. Below, the agent was asked to plan a release in Notes, make the first change, and
show it in Files. It made the Notes page, ticked the to-do it finished, and opened `catalogue.py` in Files at the line
where its new function starts. Files marks the lines it changed with its avatar, and the links in its replies open
the page and the file.

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="assets/work-across-apps-dark.png"><img src="assets/work-across-apps.png" alt="Lighthouse with one task open: on the left, the list with the group catalogue, its agent and the apps Notes and Files; top middle, Notes showing the page Release 0.2 with three to-dos, the first ticked; top right, Files showing catalogue.py at line 33, where the agent's new function by_author starts, its changes marked with its avatar; below, the agent's Chat: the request and its reply linking to the Notes page and catalogue.py, then a request to show by_author in Files and its answer." width="900"></picture>
</p>

It works the other way too: you can point an agent at something in an app without copying it into a message, such
as a line in Notes, text selected in Files, or an element of a page in the Browser. And because agents in the same
group share context, another agent asked to "do the next to-do" knows about the page and what the first one changed.

You can also start an agent from a terminal. It works in the current folder, and your terminal is attached to it:

```bash
lighthouse claude "Add a README to this project"            # Claude Code
lighthouse --group backend codex "Fix the failing tests"    # Codex, in the group backend
```

`lighthouse antigravity`, `lighthouse opencode` and `lighthouse pi` start the other coding agents. Closing the terminal
doesn't stop the agent: it keeps working, and it's in the list like any other.

To stop or update Lighthouse:

```bash
lighthouse status                                           # what is running
lighthouse stop                                             # stops the page's server; your actors keep running
lighthouse stop --all                                       # stops everything, actors included
lighthouse update                                           # says what will change and restart, then updates
```

For every command, and the settings file, run `lighthouse --help` or see
[The `lighthouse` command](https://ai-lighthouse-project.github.io/docs/cli/) in the docs.

## Apps

Lighthouse's apps are familiar ones, a notebook, a file editor, a browser and Slack among them, made to work with
agents: an agent can link you to something in an app, the app shows what each agent did in it, and you can point an
agent at something in it without copying it into a message. Each app is its own repository, with a README, and
Lighthouse's first start installs them the same way it installs any third-party app:

| App | What it is | With agents |
|---|---|---|
| [Files](https://github.com/ai-lighthouse-project/lighthouse-files#readme) | A folder's files, to read and edit: text, images, PDFs, sound and video. | Marks which agent changed which files and lines, with its avatar. Select text and **Send to an agent**; an agent opens a file at a line for you. |
| [Notes](https://github.com/ai-lighthouse-project/lighthouse-notes#readme) | Pages of to-dos, lists, tables and pictures: a notebook for each group. | Send a line, or several, to an agent (or type @), and follow it on the Work page. Agents read and change pages, and link to them in their replies. |
| [Browser](https://github.com/ai-lighthouse-project/lighthouse-browser#readme) | A Chrome tab you and an agent share. | You see each of the agent's actions on the page as it makes it, and it's told what you do there. **Pick** an element or an area of the page to show it to the agent. |
| [LaTeX Editor](https://github.com/ai-lighthouse-project/lighthouse-latex#readme) | A paper's LaTeX, built as you edit, with its PDF beside it and SyncTeX between them. | It has an agent of its own, and your agents can edit the same files with you at once. Select text and send it to an agent. |
| [DocWriter](https://github.com/ai-lighthouse-project/lighthouse-docwriter#readme) | A draft you write with an agent. Built on [DocWriter](https://github.com/docwriter-org/docwriter) (MIT). | The agent's edits are proposed beside your text until you accept them, and you discuss them with it in comment threads. |
| [Paper news](https://github.com/ai-lighthouse-project/lighthouse-paper-news#readme) | Each weekday's new arXiv papers in your categories. | Its agent picks the papers related to your research and tells you about them. |
| [Slack](https://github.com/ai-lighthouse-project/lighthouse-slack#readme) | Your Slack conversations, as messages arrive. | **Send to agent** on a message, with what it should do, to the agent you pick; **Draft with agent** in a conversation. Agents are told of new messages while they work with it, and only you send what they draft. |
| [Terminal](https://github.com/ai-lighthouse-project/lighthouse-terminal#readme) | Your own shell in a folder, beside your agents. | None: it's yours alone, and gives agents no tools. |
| [Mail](https://github.com/ai-lighthouse-project/lighthouse-mail#readme) | Your Gmail accounts, Superhuman-style: a split inbox, keyboard first. | Its agent sorts and summarises new mail and suggests replies. **Send to agent** on a thread. Agents read, search and draft; only you send. |
| [Calendar](https://github.com/ai-lighthouse-project/lighthouse-calendar#readme) | Your Google calendars, every account in one grid. | Its agent writes your day's brief, finds times and prepares you for meetings. Agents propose events; you accept them. |

Mail and Calendar need a Google sign-in client of your own before they show anything. Install, update or remove apps in Settings, under **Apps**, or with `lighthouse apps`. Chat, the list of agents, the
new tab's page and Settings are Lighthouse's own apps, in [`apps/`](apps/).

### Your own apps

You can build apps of your own, in two ways:

- **Install them in Lighthouse.** Write an app (a manifest, a backend in Python or TypeScript, and a panel) and install
  it from its folder or its git repository:

  ```bash
  lighthouse apps install ./my-app                          # or a git URL
  ```

  Lighthouse shows what the app may do and asks before installing it. Its panel then opens beside your agents, and
  they can use its tools.
- **Use Lighthouse's agents from an app you build outside Lighthouse.** A program, script or desktop app you run yourself
  can connect to a running Lighthouse. Agents then get its tools, and it and the agents can message each other, with the
  context of everything else you do in Lighthouse. The app doesn't run agents or manage their context itself:

  ```python
  from galaxia_app import connect
  galaxia = connect(group="research")                    # its app.toml from the folder it runs in
  ```

  For a whole example, see [Messenger](examples/messenger/): a messaging app with its own page, where you write to
  your agents and they answer.

See [Writing an app](https://ai-lighthouse-project.github.io/docs/developers/writing-an-app/) in the docs for both.

## Desktop app

Lighthouse also runs as a desktop app, in its own window. There the Browser app shows web pages directly instead of
streaming them from a hidden Chrome, and you can drag a tab out into a new window. Start it with:

```bash
lighthouse start desktop
```

The first time, this downloads Electron (about 120 MB) and builds the app. After that it opens in a few seconds. It's
rebuilt each time, so it stays current after a `git pull`, and if it's already open, its window comes to the front.
On a Mac it appears in the Dock as **Lighthouse**, and you can open it from there too. If Lighthouse isn't running when you
do, the app starts it, which needs `lighthouse` on your login shell's `PATH`.

## Agents working together

Every agent is told about the others in its group and about `lighthouse agents`, which it can run in its shell:

```bash
lighthouse agents                                           # the other actors of this group, and what each is doing
lighthouse agents who src/app.py                            # which actors changed a file
lighthouse agents send 1a2b3c4d "I'm editing app.py"        # a message to one, typed into its conversation
lighthouse agents new --subagent "Check the tests"          # a new actor, for a part of its task
lighthouse agents send coordinator "..."                    # a message to the coordinator agent over it
```

A **coordinator agent** coordinates the agents in a folder of the list. Start one from a group's or folder's **+**
menu, and talk to it like any agent: "after agent A is done, tell agent B to do X", or "when A is done, start another
agent on what it left". When an agent finds another one working on its files or its task, it stops and tells the
coordinator agent, which decides who does what.

## How it works

<p align="center">
  <img src="assets/architecture.png" alt="Lighthouse's architecture. The user reaches the application layer's user interface (Chat, Lighthouse manager, Notes, Browser, Slack), which talks to the platform server, which talks to the app backends. Below, the agent layer has AgentAPI on top, then execution and coordination (Claude Code, Codex and Gemini agents), then context management and storage (Actor-Gatherer)." width="420">
</p>

Lighthouse has two layers:

- **The application layer** runs the apps. Each app has a user interface, shown beside the others, and tools for
  agents. The **platform server** handles every call between the interface, the apps and the agents. It checks which
  agents may use which apps, keeps an agent from editing a file while you edit it, and runs each app's backend.
- **The agent layer** runs the agents, and the application layer reaches it through **AgentAPI**. It starts agents on
  their harnesses, passes messages between them, records what happens in every app in one log, and builds each
  agent's context from that log with [Actor-Gatherer](https://ai-lighthouse-project.github.io/posts/actor-gatherer/).

Because agents persist across apps, several apps can work with the same agent. The
[blog post](https://ai-lighthouse-project.github.io/posts/galaxia/) describes the design in more detail.

## Extending Lighthouse

You can:

- [write an app](https://ai-lighthouse-project.github.io/docs/developers/writing-an-app/), with a backend in Python or
  TypeScript and a panel built on Lighthouse's panel kit,
- [add a harness](https://ai-lighthouse-project.github.io/docs/developers/harnesses/), so Lighthouse can run another coding agent,
- write your own context policy, which decides what each agent's context holds. The built-in one is
  [`proactive_context_manager`](galaxia/agents/context/policies/proactive_context_manager/), and the interface a
  policy implements is in [`galaxia/agents/context/interface/`](galaxia/agents/context/interface/).

See [For developers](https://ai-lighthouse-project.github.io/docs/#for-developers) in the docs.

## Developing Lighthouse

[DEVELOPING.md](DEVELOPING.md) covers working on Lighthouse itself: setting up a checkout, running it on a scratch home,
and the tests. [DESIGN.md](DESIGN.md) is the design.
