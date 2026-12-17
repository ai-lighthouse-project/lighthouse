"""The build steps pyproject.toml can't say.

The platform (lighthouse/platform/ into its dist/platform.mjs), the page and the panel kit it serves, built from frontend/
into lighthouse/platform/static/ and panel_kit/, and the shipped apps' panels and TypeScript backends
(apps/<name>/panel/ into its dist/, apps/<name>/backend/ into its dist/backend.mjs) -- `node build.mjs`, at the
repository's root -- when a wheel is built from a checkout (`pip install .`, `pip install git+...`), so the wheel
carries them. With no Node to build them, the wheel goes without them: the agent layer alone needs no Node.
An editable install (`pip install -e .`) builds nothing: the platform builds them when it first starts. From an sdist
(PyPI's) they come built, and nothing runs.

The apps Lighthouse ships (apps/, at the repository's root: no package), copied into the wheel's lighthouse/platform/apps/ --
after the build above, so with their backends built; not what their packages install (node_modules) -- where the
platform finds them once installed (its shared/build_paths.ts; the context sources' found.py). An editable install
copies nothing: the platform finds them in the checkout. An sdist carries apps/ (MANIFEST.in).

The apps' contract as data (lighthouse/platform/protocols/), copied into the wheel's lighthouse_interface/data/, its own copy
(lighthouse_interface/__init__.py reads it there; in a checkout, and so in an editable install, it reads protocols/)."""

import os
import shutil
import subprocess
import sys

from setuptools import Command, setup
from setuptools.command.build import build
from setuptools.command.build_py import build_py
from setuptools.errors import SetupError

ROOT = os.path.dirname(os.path.abspath(__file__))


BUILD = os.path.join(ROOT, "build.mjs")
NO_TOOLS = 2                    # build.mjs's exit where there is no Node new enough, or no pnpm


def _build_mjs(*args):
    """`node build.mjs <args>` -> (its exit code, what it said on stderr); (NO_TOOLS, why) where there is no Node."""
    node = shutil.which("node")
    if not node:
        return NO_TOOLS, ("building the platform and its page from source needs Node 22.13 or newer (https://nodejs.org, "
                          "or `brew install node`), and none is on PATH")
    proc = subprocess.run([node, BUILD, *args], cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip() if args == ("--check",) else proc.stderr


class BuildPage(Command):
    description = "build the platform and its page (node build.mjs), in a checkout"
    user_options = []

    def initialize_options(self):
        self.editable_mode = False                   # set by an editable install: the platform builds it, from here

    def finalize_options(self):
        pass

    def run(self):
        checkout = os.path.isfile(os.path.join(ROOT, "pnpm-workspace.yaml")) and os.path.isfile(BUILD)
        if self.editable_mode or not checkout:
            return
        code, wrong = _build_mjs("--check")
        if code == 0 and not wrong:
            return                                   # built, and newer than its source
        code, said = _build_mjs() if code != NO_TOOLS else (code, wrong)
        if code == NO_TOOLS:
            self.warn(f"the wheel goes without the platform and its page: {said.strip()}")
        elif code:
            sys.stderr.write(said)
            raise SetupError(f"`node build.mjs` in {ROOT} failed (exit {code})")

    # what an editable install asks of each build step: this one makes files in the source, nothing to map
    def get_outputs(self):
        return []

    def get_output_mapping(self):
        return {}

    def get_source_files(self):
        return []


class Build(build):
    sub_commands = [("build_page", None)] + build.sub_commands   # first: build_py then copies static/ into a wheel


class BuildPy(build_py):
    """build_py, and apps/ copied into the package (module doc): all of it, as it is in the checkout, but what a run
    or a build left there; and the apps' contract as data, into lighthouse_interface's own copy (module doc)."""

    def run(self):
        super().run()
        if getattr(self, "editable_mode", False):
            return
        protocols = os.path.join(ROOT, "lighthouse", "platform", "protocols")
        if os.path.isfile(os.path.join(protocols, "definition.json")):
            shutil.copytree(protocols, os.path.join(self.build_lib, "lighthouse_interface", "data"), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shipped = os.path.join(ROOT, "apps")
        if not os.path.isdir(shipped):
            return
        shutil.copytree(shipped, os.path.join(self.build_lib, "lighthouse", "platform", "apps"),
                        dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules"))


setup(cmdclass={"build": Build, "build_page": BuildPage, "build_py": BuildPy})
