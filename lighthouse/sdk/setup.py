"""The build step pyproject.toml can't say: the contract as data, the platform's (lighthouse/platform/protocols/, beside
this folder in a checkout), copied into the wheel's lighthouse_interface/data/ -- the copy lighthouse_interface reads where it
is installed (its __init__.py). An editable install copies nothing: it reads protocols/ in the checkout. Built from
this folder alone (an sdist of it, a copy elsewhere), with no protocols/ beside it and none in lighthouse_interface/data/,
the build stops and says why."""

import os
import shutil

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.errors import SetupError

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOCOLS = os.path.join(os.path.dirname(HERE), "platform", "protocols")
OWN = os.path.join(HERE, "lighthouse_interface", "data")


class BuildPy(build_py):
    def run(self):
        super().run()
        if getattr(self, "editable_mode", False):
            return
        source = PROTOCOLS if os.path.isfile(os.path.join(PROTOCOLS, "definition.json")) else OWN
        if not os.path.isfile(os.path.join(source, "definition.json")):
            raise SetupError(f"lighthouse_interface needs the contract as data: no {PROTOCOLS} (lighthouse/platform/protocols "
                             f"in a checkout of Lighthouse) beside {HERE}, and none in {OWN}")
        shutil.copytree(source, os.path.join(self.build_lib, "lighthouse_interface", "data"), dirs_exist_ok=True)


setup(cmdclass={"build_py": BuildPy})
