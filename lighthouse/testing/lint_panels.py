"""`python -m lighthouse.testing.lint_panels [--app FOLDER ...] [--served URL=FOLDER ...] [--modules FOLDER ...]`: an app's panel linted (lint_panels.mjs: its
panel/index.html's scripts, as one scope, and its modules, each import checked against what the module it names exports
-- the panel kit's, as this Lighthouse serves it, among them; a library's its backend serves, with --served), run in
Node from the working directory, whose node_modules has ESLint, @eslint/js and globals (an app's own package.json:
README.md, "Panel lint"). No --app: the app in the working directory. Its exit status is the lint's."""

import os
import shutil
import subprocess
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lint_panels.mjs")


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    node = shutil.which("node")
    if node is None:
        print("lint_panels: no node on PATH (Node 22 or newer)", file=sys.stderr)
        return 2
    return subprocess.run([node, SCRIPT, *args]).returncode


if __name__ == "__main__":
    sys.exit(main())
