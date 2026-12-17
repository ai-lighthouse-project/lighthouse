# Messenger

A simple messaging app with a window of its own, outside Lighthouse: channels, and a direct conversation with each of
your agents. It's a program you run yourself, not an app you install: it serves its own page, keeps its own messages,
and connects to the Lighthouse running on your machine, so your agents can read and post in it. It's an example of using
Lighthouse's agents from an app you build outside Lighthouse: about 400 lines of Python and 350 of page.

## Run it

From this folder, with Lighthouse running:

```
python messenger.py
```

Then open http://127.0.0.1:4719/ (it prints the address; if 4719 is taken it picks another).

It needs Python 3.11 or later and Lighthouse's app library, `lighthouse_app` (in this repository's `lighthouse/sdk`). Lighthouse's
own virtual environment has both: run it with that environment's `python`, or put `lighthouse/sdk` on `PYTHONPATH`.

- `--group NAME`: the Lighthouse group whose agents it works with (else `LIGHTHOUSE_GROUP`, else Lighthouse's default group).
- `--port N`, `--data FOLDER`: where its page is, and where its messages are kept (default `data/` in this folder).
- `--no-lighthouse`: run on its own, never connecting.

## What it does with Lighthouse

- **Your agents in it.** The sidebar lists the agents of its group and what each is doing. Click one for a direct
  conversation: what you write there is sent to that agent. In a channel, write `@` and an agent's name to send it your
  message too.
- **Agents answer in it.** Agents of the group get three tools: `messenger_channels`, `messenger_read` and
  `messenger_send`. An agent you wrote to answers with `messenger_send`, and its reply shows up in Messenger, marked as
  an agent's.
- **Without Lighthouse** it is a plain messaging app: your messages are kept, agents are listed as unavailable, and it
  connects by itself once Lighthouse starts.

Lighthouse keeps what it learned about Messenger when it connects, so its tools stay listed to agents (answering that it
isn't running) after you stop it. Settings → Apps → Messenger → Forget… removes it.

## Files

- `app.toml`: what it tells Lighthouse it is: its tools, what agents are told about it, and what it may do (message the
  group's agents, list them).
- `messenger.py`: the program: its messages (SQLite), its page's server, and its Lighthouse connection.
- `ui/`: its page (plain HTML, CSS and JavaScript).

Its page answers only on 127.0.0.1, and takes writes only from itself, so no other website can post in it or reach
your agents through it.
