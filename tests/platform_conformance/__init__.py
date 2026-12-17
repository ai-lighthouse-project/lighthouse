"""The platform conformance suite (DESIGN.md, "Step 15", 6: what "passes" means): the platform as everything outside it
meets it -- the page's files and its own-page rules, the page's and panels' sockets (/_lighthouse/ws: every call, per
capability, streams and cancels), an app's origin and its process through the apps' protocol, MCP as harnesses ask
it, the routes the `lighthouse` command and agents use, the desktop link, the control routes the harness uses, and what
the agent service calls back, by its effects -- each a black-box exchange, recorded (from the Python server until step
15b's step 3, from the TypeScript platform since) and replayed against the platform.

    cd tests && PYTHONPATH=.. python -m platform_conformance [--part P ...] [--record] [--list]
    cd tests && PYTHONPATH=.. python -m unittest test_platform_conformance

(The platform's page and the shipped apps' panels built first -- `node build.mjs`, as CI builds them: the page's files
and the actors' avatars are what the build makes.)

Each part of the platform (section 2's eleven: front, gate, link, apps, places, reader, home, agents, docs, gateway,
installer) has its scenarios in parts/<part>.py -- each a function of a Session (session.py) that makes requests and
calls and says what it saw (`s.saw(label, value)`; s.http, s.page, s.stream, s.panel_call, s.mcp say theirs), its
docstring the rules it holds and the Python modules they are written in. A part runs on a platform of its own, on a
fresh test home (lighthouse/testing: group g, a Codex actor c1 and a Claude Code actor c2, the stub in every
harness's place, the test apps installed), under its own supervisor, as `lighthouse start` runs one.

What it saw is normalised (normalise.py: times, ids, ports, tokens, process ids, the home's and the test's paths each
a placeholder, the same value the same placeholder) and compared as data -- objects by their keys, numbers by value,
lists in order -- with what was recorded (recorded/<part>.json, written by --record, only for a change of behaviour
that is meant). The server under test is the platform's bundle (lighthouse/platform/dist/platform.mjs), run by the
harness as the home's web service (LIGHTHOUSE_TEST_SERVER). The Python server it was first recorded from is gone since
step 15.12a, with its `--platform python` and sorted.py, the list of its in-process tests."""
