"""application_layer.testing, the test harness's old name, kept a release as a forwarder to lighthouse.testing (DESIGN.md,
"Step 15", 15.12b and choice 13): it goes in 15.13, once the app repositories import lighthouse.testing.

Every name of it is lighthouse.testing's, the same objects: `from application_layer.testing import Platform`, a module of
it (`from application_layer.testing.panel import Panel`, `import application_layer.testing.home`) -- that module of
lighthouse.testing itself, not a copy -- and its commands (`python -m application_layer.testing.serve ...`, `.system`,
`.e2e_path`, `.lint_panels`), each run as `python -m lighthouse.testing.<it>` runs."""

import importlib as _importlib
import importlib.abc as _abc
import importlib.util as _util
import sys as _sys

import lighthouse.testing as _testing
from lighthouse.testing import *  # noqa: F401,F403
from lighthouse.testing import __all__  # noqa: F401

_OLD = __name__ + "."
_NEW = "lighthouse.testing."


class _Forwarded(_abc.MetaPathFinder, _abc.Loader):
    """application_layer.testing.<x> found as lighthouse.testing.<x>: the same module, under both names; and, run as a
    command (runpy asks a loader for its code), lighthouse.testing.<x>'s code."""

    def __init__(self):
        self._specs = {}

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(_OLD):
            return None
        new = _NEW + fullname[len(_OLD):]
        found = _util.find_spec(new)
        if found is None:
            return None
        return _util.spec_from_loader(fullname, self, origin=found.origin,
                                      is_package=found.submodule_search_locations is not None)

    def create_module(self, spec):
        module = _importlib.import_module(_NEW + spec.name[len(_OLD):])
        self._specs[spec.name] = module.__spec__             # (the import system gives it this name's spec next)
        return module

    def exec_module(self, module):
        """Nothing run: the module is lighthouse.testing's, run once as it was imported (create_module); its own spec
        given back."""
        for old, spec in list(self._specs.items()):
            if spec is not None and spec.name == module.__name__:
                module.__spec__ = self._specs.pop(old)

    def get_code(self, fullname):
        new = _NEW + fullname[len(_OLD):]
        found = _util.find_spec(new)
        return found.loader.get_code(new) if found is not None and found.loader is not None else None

    def is_package(self, fullname):
        found = _util.find_spec(_NEW + fullname[len(_OLD):])
        return found is not None and found.submodule_search_locations is not None


if not any(isinstance(f, _Forwarded) for f in _sys.meta_path):
    _sys.meta_path.insert(0, _Forwarded())
