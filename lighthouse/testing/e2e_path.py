"""`python -m lighthouse.testing.e2e_path [--link DIR]`: the folder of Lighthouse's Playwright helpers (e2e/: test.ts,
home.ts, app-panels.ts), as installed, for an app's browser tests to import -- or, `--link DIR`, DIR made a link to it
(made again if it points elsewhere), which an app's playwright config makes as it loads, so its specs import the
helpers by a path of their own (`./lighthouse/test`), whichever Lighthouse is installed:

    // playwright.config.ts
    execFileSync(python, ["-m", "lighthouse.testing.e2e_path", "--link", "e2e/lighthouse"]);

Shipped with Lighthouse as package data. They import Playwright from where the tests run (the app's own node_modules:
e2e/pw.ts), not from beside themselves; with the app's tsconfig's `preserveSymlinks`, its type checker finds it too."""

import argparse
import os
import sys

E2E = os.path.join(os.path.dirname(os.path.abspath(__file__)), "e2e")


def link(at: str) -> str:
    """`at` a link to E2E (its folders made; a link elsewhere replaced; anything else there refused) -> `at`."""
    at = os.path.abspath(at)
    if os.path.islink(at):
        if os.readlink(at) == E2E:
            return at
        os.remove(at)
    elif os.path.exists(at):
        raise SystemExit(f"e2e_path: {at} is there and not a link: move it away, or link elsewhere")
    os.makedirs(os.path.dirname(at), exist_ok=True)
    os.symlink(E2E, at)
    return at


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m lighthouse.testing.e2e_path", description=__doc__.split("\n\n")[0])
    ap.add_argument("--link", metavar="DIR", help="make DIR a link to the helpers' folder")
    a = ap.parse_args(argv)
    sys.stdout.write((link(a.link) if a.link else E2E) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
