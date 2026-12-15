"""Lighthouse, one package (DESIGN.md, "Steps 16-21: one repo, the plan", 3.4 Code layout; "Step 15", section 4):

    core/       the supervisor, the log service, the declared services
    utils/      rpc, files, processes, terminal, imports
    agents/     the agent layer
    cli/        the `galaxia` command
    platform/   the platform, in TypeScript (its src/, and its build's outputs: dist/, static/, panel_kit/), the apps'
                contract as data (protocols/), Lighthouse's index of apps (index.toml), and in a wheel its copy of apps/
    sdk/        what a Python app is written with, installable alone (its own pyproject.toml): galaxia_app, and the
                contract's Python, galaxia_interface -- packages of their own, `import galaxia_app`, not galaxia's
    testing/    the harness apps test themselves with (testing/README.md)

`import galaxia_interface` and `import galaxia_app` find this checkout's copies, wherever this package was imported
from: run from a checkout (the main clone, a worktree on PYTHONPATH, an editable install of it), their folder sdk/ is
put first on sys.path here, before anything imports either -- so an editable install of another checkout, which maps
them to its own copies, is never asked (tests and the harness import galaxia first). Where either was imported already,
from elsewhere, nothing is done here (application_layer, the old name, kept a release, refuses that). A wheel has no
sdk/ folder: both are installed beside this package (pyproject.toml's package-dir), from the same build."""

import os as _os
import sys as _sys

#: The folder galaxia_app and galaxia_interface are in, in a checkout (the Python SDK's; none in a wheel).
SDK_ROOT = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "sdk")


def _sdk_first() -> None:
    """sdk/ first on sys.path, in a checkout, unless galaxia_app or galaxia_interface was imported already (module
    doc)."""
    if not _os.path.isfile(_os.path.join(SDK_ROOT, "galaxia_app", "__init__.py")):
        return                                         # installed from a wheel: the packages are their own there
    if "galaxia_app" in _sys.modules or "galaxia_interface" in _sys.modules:
        return
    if SDK_ROOT in _sys.path:
        _sys.path.remove(SDK_ROOT)
    _sys.path.insert(0, SDK_ROOT)


_sdk_first()
