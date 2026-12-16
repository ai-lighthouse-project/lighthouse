# Developing Lighthouse

This page is for working on Lighthouse itself. To use Lighthouse, start with the [README](README.md). The full guide,
with the repository's layout, the build's options and what each CI job runs, is
[Developing Lighthouse](https://ai-lighthouse-project.github.io/docs/developers/developing-galaxia/) in the docs.

## Set up a checkout

You need Python 3.11 or newer, Node.js 22.13 or newer, and git. From the repository's root:

```sh
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # Lighthouse, with what the checks need
node build.mjs                                                 # installs the front end's packages, then builds
```

## Run Lighthouse on a scratch home

Your own home holds your real agents and their history. It is `~/.lighthouse`, or `~/.galaxia` if you installed
Lighthouse before it was renamed; `lighthouse home` prints it. Work on a scratch home instead:

```sh
.venv/bin/lighthouse --home /tmp/scratch-home start --port 4700
.venv/bin/lighthouse --home /tmp/scratch-home stop --all
```

Set `LIGHTHOUSE_STUB_HARNESS=1` to run a stub in place of every coding agent.

## Tests

```sh
cd tests && PYTHONPATH=.. ../.venv/bin/python -m unittest discover -s .           # Python
node --test --experimental-strip-types --no-warnings tests/context/ts/*.test.ts   # the TypeScript plugins
corepack pnpm -r typecheck && corepack pnpm lint && corepack pnpm -r test          # the front end's packages
cd frontend/compositor && corepack pnpm e2e                                        # the page's browser tests
```

The Python suite never runs on your own home. To run only the tests a change can affect, as CI does:

```sh
.venv/bin/python -m tests.selection run --base origin/main
```

## CI

`.github/workflows/tests.yml` runs the tests a pull request can affect, on Linux, and every test once a week. Each
app repository's CI checks Lighthouse out with a read-only deploy key (the secret `GALAXIA_DEPLOY_KEY`).

## Run the data server at boot on Linux

Use the data server's folder for the service. The command owns the data supervisor
for as long as the service runs. The Lighthouse client has its own supervisor.

For a user systemd service, save this as `~/.config/systemd/user/lighthouse-data.service`.
Adjust the absolute paths to the installed checkout and the data server's folder (`~/.lighthouse-server`, or
`~/.galaxia-server` on a home from before the rename).

    [Unit]
    Description=Lighthouse data server

    [Service]
    Type=exec
    ExecStart=%h/lighthouse/.venv/bin/lighthouse server run --folder %h/.lighthouse-server
    Restart=on-failure
    RestartSec=3s
    KillMode=mixed
    TimeoutStopSec=75s

    [Install]
    WantedBy=default.target

If the data supervisor is already running, stop it before enabling the service so
systemd can take ownership. Enable the service with `systemctl --user enable --now lighthouse-data.service`. Enable linger for the account with `loginctl enable-linger`
if the service should start at boot before the user signs in. Use `systemctl --user status lighthouse-data.service` to check it and `journalctl --user -u lighthouse-data.service` to see its output.
