"""The application layer's old name, kept a release as a forwarder (DESIGN.md, "Step 15", 15.12b): it goes in 15.13.

What was here moved into lighthouse/ in step 15.12b (DESIGN.md, "Step 15", section 4):

    application_layer/interface/     the contract as data -> lighthouse/platform/protocols/; its Python, lighthouse_interface,
                                     -> lighthouse/sdk/lighthouse_interface/
    application_layer/sdk/           lighthouse_app -> lighthouse/sdk/lighthouse_app/ (lighthouse/sdk/pyproject.toml: the SDK,
                                     installable alone, lighthouse_interface with it)
    application_layer/testing/       the test harness -> lighthouse.testing (application_layer.testing forwards to it:
                                     testing/__init__.py)
    application_layer/installer/index.toml, server/static/, server/panel_kit/, a wheel's installer/apps/
                                     -> lighthouse/platform/{index.toml,static,panel_kit,apps}

`import lighthouse_app` and `import lighthouse_interface` are as they were: their own packages, now in lighthouse/sdk/, put
first on sys.path by `import lighthouse` (lighthouse/__init__.py), which this does. As before, it refuses to be imported after
either of them was imported from elsewhere: put the checkout's lighthouse/sdk first on PYTHONPATH, or import this (or
lighthouse) first."""

import os as _os
import sys as _sys

import lighthouse as _lighthouse

#: The folder lighthouse_app (the SDK) is in, in a checkout: lighthouse/sdk.
LIBRARY_ROOT = _lighthouse.SDK_ROOT
#: The folder lighthouse_interface is in, in a checkout: the same, lighthouse/sdk (its data in lighthouse/platform/protocols).
INTERFACE_ROOT = _lighthouse.SDK_ROOT


def _first(root: str, package: str) -> None:
    """`package` found in `root` (a checkout's), or ImportError if another copy of it was imported already."""
    if not _os.path.isfile(_os.path.join(root, package, "__init__.py")):
        return                                         # installed from a wheel: the package is its own there
    had = _sys.modules.get(package)
    where = _os.path.dirname(_os.path.abspath(getattr(had, "__file__", "") or ""))
    if had is not None and where != _os.path.join(root, package):
        raise ImportError(f"{package} was imported from {where} before application_layer from "
                          f"{_os.path.dirname(_os.path.abspath(__file__))}: import lighthouse (or application_layer) "
                          f"first, or put {root} first on PYTHONPATH, so that this checkout's {package} is the one used")
    if root in _sys.path:
        _sys.path.remove(root)
    _sys.path.insert(0, root)


_first(INTERFACE_ROOT, "lighthouse_interface")
_first(LIBRARY_ROOT, "lighthouse_app")
