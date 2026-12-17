<div align="center">

<img src="assets/hero.svg" alt="Lighthouse" width="560">

# Lighthouse: A Platform for Omniscient Agents

[![Blog](https://img.shields.io/badge/Blog-read%20more-purple)](https://ai-lighthouse-project.github.io/)
[![Docs](https://img.shields.io/badge/Docs-ai--lighthouse--project.github.io%2Fdocs-green)](https://ai-lighthouse-project.github.io/docs/)
[![Works with Claude Code, Codex, Antigravity, OpenCode and Pi](assets/works-with.svg)](#quickstart)

[What is Lighthouse](#what-is-lighthouse) · [Install](#install) · [Quickstart](#quickstart) · [Apps](#apps) · [How it works](#how-it-works) · [Extending Lighthouse](#extending-lighthouse) · [Developing Lighthouse](#developing-lighthouse)

</div>

---

## What is Lighthouse

Lighthouse is a platform where [omniscient AI agents](https://ai-lighthouse-project.github.io/) work with you across different apps, including Notes, a browser, Slack, a LaTeX
editor, or an app you build yourself. Lighthouse captures your interactions with apps and agents across tasks, and uses
the [Actor-Gatherer context management policy](https://ai-lighthouse-project.github.io/posts/actor-gatherer/) to
give each agent the context it needs for its task. Lighthouse:

- **Gives agents the overall context** from what you asked other agents, what they did, and what you did yourself
  across apps. It ensures you only state a requirement at most once.
- **Provides agents as a service for apps.** An app can use persistent agents that already know user's context,
  without running agents or managing context itself.
- **Runs on existing harnesses** including Claude Code, Codex, Antigravity, OpenCode and Pi.

When each app has its own agent, its context stays in that app. Lighthouse lets agents draw on relevant prior
interactions across all apps and agents. Read more [here](https://ai-lighthouse-project.github.io/).

<p align="center">
  <img src="assets/overview.png" alt="On the left, Slack, Chat and Browser each run a separate agent with its own context. On the right, Lighthouse connects apps to persistent agents that share context." width="900">
</p>
<p align="center"><em>On the left, each app has its own agent and context. On the right, Lighthouse's persistent
agents share context and can use every app through one interface.</em></p>

---

## Install

See the [installation requirements](https://ai-lighthouse-project.github.io/docs/quickstart/#install) for macOS and Linux.

```bash
git clone https://github.com/ai-lighthouse-project/lighthouse && cd lighthouse
python3 -m venv .venv && .venv/bin/pip install -e .      # installs Lighthouse
source .venv/bin/activate                                # puts `lighthouse` on your PATH
```

### Set the Gatherer's model

The [Actor-Gatherer framework](https://ai-lighthouse-project.github.io/posts/actor-gatherer/) uses a separate language
model to manage each agent's context. Set the Gatherer's model using a coding agent on your Claude or ChatGPT account.

```bash
lighthouse config model claude-code/sonnet                  # runs Claude Code for the Gatherer
lighthouse config model codex/gpt-6-sol                     # runs Codex, on your Codex login
```

Or use any model [LiteLLM](https://docs.litellm.ai/docs/providers) supports, named as `provider/model`, with that
provider's API key set:

```bash
lighthouse config model openai/gpt-6-sol                    # the key from OPENAI_API_KEY
export OPENAI_API_KEY=...
```

`lighthouse config model` shows the current model. You can also set it in Lighthouse's Settings.

## Quickstart

We recommend the desktop app for better browser support.

```bash
lighthouse start desktop                                   # desktop app
lighthouse start                                           # web app at http://127.0.0.1:4200
```

On first start, Lighthouse installs its [apps](#apps) in the background. Open a new tab to start an agent or open an app.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/new-actor-dark.png">
    <img src="assets/new-actor.png" alt="A new Lighthouse tab with a prompt to start an agent and shortcuts to open apps." width="600">
  </picture>
</p>


Try the [interactive Lighthouse walkthrough from the blog post](https://ai-lighthouse-project.github.io/posts/galaxia/figures/apps-mockup.html?v=2).

You can also start an agent from a terminal. It works in the current folder, and your terminal is attached to it:

```bash
lighthouse claude "Add a README to this project"            # Claude Code
lighthouse --group backend codex "Fix the failing tests"    # Codex, in the group backend
```

`lighthouse antigravity`, `lighthouse opencode` and `lighthouse pi` start the other coding agents.

To stop or update Lighthouse:

```bash
lighthouse status                                           # what is running
lighthouse stop                                             # stops the page's server; your actors keep running
lighthouse stop --all                                       # stops everything, actors included
lighthouse update                                           # says what will change and restart, then updates
```

If Lighthouse runs on another machine (over SSH, or in VS Code's Remote-SSH) and you forward only its page's port, run
the relay on your own machine too. Each app's panel is on a port of its own there, and the relay passes them through the
page's port:

```bash
ssh -L 4200:127.0.0.1:4200 my-server                        # or VS Code's port forwarding of 4200
lighthouse relay http://localhost:4200                      # on your machine, while you use the page
curl -s http://localhost:4200/relay.py | python3 - http://localhost:4200   # the same, without Lighthouse installed
```

The page says so, with these commands, when it can't reach its apps.

For more details, run `lighthouse --help` or see
[The `lighthouse` command](https://ai-lighthouse-project.github.io/docs/cli/) in the docs.

## Apps

Lighthouse comes with the apps below, each in its own repository. You can [extend Lighthouse with your own apps](#your-own-apps).

| App | What it is |
|---|---|
| <img src="assets/apps/notes.svg" alt="" width="20" height="20"> [Notes](https://github.com/ai-lighthouse-project/lighthouse-notes#readme) | A notebook app similar to Notion. |
| <img src="assets/apps/browser.svg" alt="" width="20" height="20"> [Browser](https://github.com/ai-lighthouse-project/lighthouse-browser#readme) | A Chromium-based browser. |
| <img src="assets/apps/latex.svg" alt="" width="20" height="20"> [LaTeX Editor](https://github.com/ai-lighthouse-project/lighthouse-latex#readme) | An Overleaf-style LaTeX editor that connects to Overleaf projects. |
| <img src="assets/apps/docwriter.svg" alt="" width="20" height="20"> [DocWriter](https://github.com/ai-lighthouse-project/lighthouse-docwriter#readme) | The [DocWriter](https://github.com/docwriter-org/docwriter) writing app. |
| <img src="assets/apps/paper_news.svg" alt="" width="20" height="20"> [Paper news](https://github.com/ai-lighthouse-project/lighthouse-paper-news#readme) | arXiv recommendations based on your research profile, every weekday. |
| <img src="assets/apps/slack.svg" alt="" width="20" height="20"> [Slack](https://github.com/ai-lighthouse-project/lighthouse-slack#readme) | Slack with built-in agent support. |
| <img src="assets/apps/mail.svg" alt="" width="20" height="20"> [Mail](https://github.com/ai-lighthouse-project/lighthouse-mail#readme) | A mail app with agent support. |
| <img src="assets/apps/calendar.svg" alt="" width="20" height="20"> [Calendar](https://github.com/ai-lighthouse-project/lighthouse-calendar#readme) | A calendar app with agent support. |

Mail and Calendar need a Google sign-in client of your own before they show anything. Install, update or remove apps in
Settings, under **Apps**, or with `lighthouse apps`.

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

See [Writing an app](https://ai-lighthouse-project.github.io/docs/developers/writing-an-app/) in the docs.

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
