"""An app's own Python (the Python SDK's lighthouse_app.environment): an app with dependencies installed gets a virtual
environment of its own, lighthouse_app (this checkout's) installed in it first and its dependencies after -- from its
requirements.txt or its pyproject.toml -- and its process runs on it, nothing of Lighthouse's on its path; an app with
none runs on Lighthouse's Python. Made by the SDK's functions, by its command, `python -m lighthouse_app.environment make
FOLDER`, and by a platform installing the app, as its installer runs that command (DESIGN.md, "Step 15", choice 9).
No network: the dependency here is a wheel made by the test, lighthouse_app a wheel made from this checkout's copy."""

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)
import lighthouse_app  # noqa: E402
import lighthouse_interface  # noqa: E402
from lighthouse.testing import HomeBase, Platform  # noqa: E402
from lighthouse_app import environment  # noqa: E402

TOML = """
name = "deps"
label = "Deps"
version = "1"
lighthouse = "1.0"

[backend]
command = ["python", "-m", "app"]

[[tools]]
name = "where"
description = "Where it runs."
"""

APP = '''
import os, sys
import lighthouse_app, tinydep
from lighthouse_app import connect


def setup(lighthouse):
    lighthouse.tools.handle("where", lambda here, args, caller: {
        "python": sys.executable, "library": lighthouse_app.__file__, "version": lighthouse_app.__version__,
        "dep": tinydep.VALUE, "pythonpath": os.environ.get("PYTHONPATH")})


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
'''


def tiny_wheel(directory: str) -> str:
    """A dependency's wheel, made here: tinydep 1.0, VALUE 42."""
    files = {"tinydep/__init__.py": b"VALUE = 42\n",
             "tinydep-1.0.dist-info/METADATA": b"Metadata-Version: 2.1\nName: tinydep\nVersion: 1.0\n",
             "tinydep-1.0.dist-info/WHEEL": b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    record = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}"
              for n, d in files.items()] + ["tinydep-1.0.dist-info/RECORD,,"]
    files["tinydep-1.0.dist-info/RECORD"] = ("\n".join(record) + "\n").encode()
    path = os.path.join(directory, "tinydep-1.0-py3-none-any.whl")
    with zipfile.ZipFile(path, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return path


class VenvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.wheel = tiny_wheel(self.tmp)

    def app(self, name="deps", requirements=None, pyproject=None, toml=TOML):
        src = os.path.join(self.tmp, "src-" + name)
        os.makedirs(src)
        with open(os.path.join(src, "app.toml"), "w") as fh:
            fh.write(toml.replace('name = "deps"', f'name = "{name}"'))
        with open(os.path.join(src, "app.py"), "w") as fh:
            fh.write(textwrap.dedent(APP))
        if requirements is not None:
            with open(os.path.join(src, "requirements.txt"), "w") as fh:
                fh.write(requirements)
        if pyproject is not None:
            with open(os.path.join(src, "pyproject.toml"), "w") as fh:
                fh.write(pyproject)
        os.makedirs(os.path.join(src, ".venv", "bin"))             # a venv of its source's: never copied
        return src

    def made(self, src):
        """Its environment made in `src` (its source's own, gone first) -> `src`."""
        shutil.rmtree(os.path.join(src, ".venv"))
        environment.make(src)
        return src

    def test_an_app_with_requirements_has_an_environment_of_its_own(self):
        folder = self.made(self.app(requirements=f"# what it needs\n{self.wheel}\n"))
        py = environment.python(folder)
        self.assertEqual(py, os.path.join(folder, ".venv", "bin", "python"))
        self.assertEqual(environment.interpreter(folder), py)

    def test_its_library_is_this_checkout_s_copy(self):
        folder = self.made(self.app(requirements=f"{self.wheel}\n"))
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
        said = subprocess.run([environment.python(folder), "-c", "import lighthouse_app.protocol as p, inspect; "
                               "print(inspect.getsource(p))"], capture_output=True, text=True, env=env, timeout=60)
        with open(os.path.join(ROOT, "lighthouse", "sdk", "lighthouse_interface", "protocol.py")) as fh:
            self.assertEqual(said.stdout.rstrip("\n"), fh.read().rstrip("\n"))

    def test_an_app_with_pyproject_dependencies(self):
        src = self.app(name="proj", pyproject=f'[project]\nname = "proj"\nversion = "1"\n'
                                              f'dependencies = ["tinydep @ file://{self.wheel}"]\n')
        self.assertEqual(environment.dependencies(src), [f"tinydep @ file://{self.wheel}"])
        folder = self.made(src)
        done = subprocess.run([environment.python(folder), "-c", "import tinydep, lighthouse_app; print(tinydep.VALUE)"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip(), "42", done.stderr)

    def test_an_app_laid_out_as_a_package(self):
        """Its modules a package of their own (pkgapp/), its command naming it, its dependencies its pyproject's: its
        folder installed in its environment as `pip install -e .` installs one -- importable by its package's name from
        anywhere its Python runs."""
        src = self.app(name="pkgapp", toml=TOML.replace('"-m", "app"]', '"-m", "pkgapp.backend"]'),
                       pyproject=f'[project]\nname = "pkgapp"\nversion = "1"\n'
                                 f'dependencies = ["tinydep @ file://{self.wheel}"]\n')
        os.makedirs(os.path.join(src, "pkgapp"))
        os.replace(os.path.join(src, "app.py"), os.path.join(src, "pkgapp", "backend.py"))
        with open(os.path.join(src, "pkgapp", "__init__.py"), "w"):
            pass
        self.assertEqual(environment.package(src), "pkgapp")
        self.assertIsNone(environment.package(self.app(name="flat", pyproject='[project]\nname = "flat"\n')))
        folder = self.made(src)
        elsewhere = tempfile.mkdtemp(dir=self.tmp)
        done = subprocess.run([environment.python(folder), "-c",
                               "import pkgapp.backend as b, tinydep; print(b.__file__)"],
                              cwd=elsewhere, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(os.path.realpath(done.stdout.strip()),
                         os.path.realpath(os.path.join(folder, "pkgapp", "backend.py")))   # its folder's copy

    def test_an_app_with_none_runs_on_lighthouse_s_python(self):
        folder = self.app(name="plain")
        shutil.rmtree(os.path.join(folder, ".venv"))
        self.assertEqual(environment.dependencies(folder), [])
        self.assertEqual(environment.interpreter(folder), sys.executable)

    def test_requirements_that_can_t_be_installed_are_said(self):
        missing = os.path.join(self.tmp, "nothing-0.1-py3-none-any.whl")
        with self.assertRaises(environment.VenvError) as ctx:
            self.made(self.app(name="broke", requirements=f"{missing}\n"))
        self.assertIn("requirements.txt couldn't be installed", str(ctx.exception))

    def test_the_library_s_wheels_hold_every_module_and_its_data_and_install_with_no_network(self):
        interface, library = environment.library_wheels(self.tmp)
        for wheel, package in ((interface, lighthouse_interface), (library, lighthouse_app)):
            with zipfile.ZipFile(wheel) as z:
                names = set(z.namelist())
            here = os.path.dirname(os.path.abspath(package.__file__))
            name = package.__name__
            self.assertLessEqual({f"{name}/{n}" for n in os.listdir(here) if n.endswith(".py")}, names)
            self.assertIn(f"{name}-{package.__version__}.dist-info/RECORD", names)
        with zipfile.ZipFile(interface) as z:                       # the definition, as data, with its code
            self.assertIn("lighthouse_interface/data/definition.json", z.namelist())


class CommandTest(unittest.TestCase):
    """The SDK's command, as a platform in another language runs it: on Lighthouse's Python, this checkout's lighthouse_app
    first on its path, nothing else of Lighthouse's (lighthouse_app.environment's module doc)."""

    setUp, app = VenvTest.setUp, VenvTest.app

    def command(self, *args):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV",
                                                                 "LIGHTHOUSE_APP")}
        env["PYTHONPATH"] = lighthouse.SDK_ROOT
        return subprocess.run([sys.executable, "-P", "-m", "lighthouse_app.environment", *args], capture_output=True,
                              text=True, env=env, timeout=600, cwd=self.tmp)

    def test_the_command_makes_the_same_environment(self):
        src = self.app(requirements=f"{self.wheel}\n")
        shutil.rmtree(os.path.join(src, ".venv"))
        got = self.command("make", src, "--if-needed")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.strip(), os.path.join(src, ".venv", "bin", "python"))
        done = subprocess.run([got.stdout.strip(), "-c", "import tinydep, lighthouse_app, lighthouse_interface; "
                               "print(tinydep.VALUE, lighthouse_app.__version__)"],
                              capture_output=True, text=True, timeout=60, env={"PATH": os.environ.get("PATH", "")})
        self.assertEqual(done.stdout.split(), ["42", lighthouse_app.__version__], done.stderr)
        self.assertEqual(self.command("dependencies", src).stdout.splitlines(), [self.wheel])

    def test_none_needed_none_made_and_a_failure_said(self):
        plain = self.app(name="plain")
        shutil.rmtree(os.path.join(plain, ".venv"))
        got = self.command("make", plain, "--if-needed")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", ""))
        self.assertFalse(os.path.exists(os.path.join(plain, ".venv")))
        broke = self.app(name="broke", requirements=f"{os.path.join(self.tmp, 'nothing-0.1-py3-none-any.whl')}\n")
        got = self.command("make", broke, "--if-needed")
        self.assertEqual(got.returncode, 1)
        self.assertEqual(got.stdout, "")
        self.assertTrue(got.stderr.startswith("its requirements.txt couldn't be installed: "), got.stderr)


class InstalledTest(HomeBase):
    """An app installed by a platform (its routes, as `lighthouse apps install` and the Apps page install one): its
    environment made as it is installed (the platform runs the SDK's command), its backend's process run on it -- or,
    with no dependencies, on Lighthouse's Python, its source's environment not copied; one whose requirements can't be
    installed, refused and nothing of it installed."""

    def setUp(self):
        super().setUp()
        self.src_root = tempfile.mkdtemp(dir=self.tmp.name)
        self.wheel = tiny_wheel(self.src_root)
        self.d = Platform(apps=[]).within(self)

    def app(self, name="deps", requirements=None, pyproject=None, toml=TOML):
        return VenvTest.app(type("At", (), {"tmp": self.src_root})(), name, requirements, pyproject, toml)

    def install(self, src):
        """`src` installed through the platform -> (its status, what was said)."""
        status, staged, _ = self.d.ask("POST", "/api/apps/stage", {"source": src})
        if status != 200:
            return status, staged
        return self.d.ask("POST", "/api/apps/install", {"id": staged["id"]})[:2]

    def where(self, name):
        """What the app's tool `where` says, its backend run by the platform."""
        inst = self.d.open(name, "g", self.tmp.name)
        got = self.d.tool(name, inst, "where", {}, caller=None)
        self.assertFalse(got.get("isError"), got)
        return json.loads(got["content"][0]["text"])

    def test_an_app_with_requirements_runs_on_an_environment_of_its_own(self):
        self.assertEqual(self.install(self.app(requirements=f"# what it needs\n{self.wheel}\n"))[0], 200)
        folder = os.path.join(self.home, "apps", "deps")
        py = environment.python(folder)
        self.assertEqual(py, os.path.join(folder, ".venv", "bin", "python"))
        where = self.where("deps")
        real = os.path.realpath
        self.assertEqual(real(os.path.dirname(where["python"])), real(os.path.dirname(py)))   # its own, not Lighthouse's
        self.assertTrue(real(where["library"]).startswith(real(os.path.join(folder, ".venv"))))   # installed in it
        self.assertEqual(where["version"], lighthouse_app.__version__)
        self.assertEqual(where["dep"], 42)
        self.assertIsNone(where["pythonpath"])                      # nothing of Lighthouse's on its path

    def test_an_app_laid_out_as_a_package_runs_from_its_folder(self):
        src = self.app(name="pkgapp", toml=TOML.replace('"-m", "app"]', '"-m", "pkgapp.backend"]'),
                       pyproject=f'[project]\nname = "pkgapp"\nversion = "1"\n'
                                 f'dependencies = ["tinydep @ file://{self.wheel}"]\n')
        os.makedirs(os.path.join(src, "pkgapp"))
        os.replace(os.path.join(src, "app.py"), os.path.join(src, "pkgapp", "backend.py"))
        with open(os.path.join(src, "pkgapp", "__init__.py"), "w"):
            pass
        self.assertEqual(self.install(src)[0], 200)
        self.assertEqual(self.where("pkgapp")["dep"], 42)

    def test_an_app_with_none_runs_on_lighthouse_s_python_its_source_s_environment_not_copied(self):
        src = self.app(name="plain")
        with open(os.path.join(src, "app.py")) as fh:
            code = fh.read().replace("import lighthouse_app, tinydep", "import lighthouse_app").replace(
                '"dep": tinydep.VALUE, ', "")
        with open(os.path.join(src, "app.py"), "w") as fh:
            fh.write(code)
        self.assertEqual(self.install(src)[0], 200)
        folder = os.path.join(self.home, "apps", "plain")
        self.assertFalse(os.path.exists(os.path.join(folder, ".venv")))   # its source's not copied either
        self.assertIsNone(environment.python(folder))
        self.assertNotIn(os.path.join(folder, ".venv"), self.where("plain")["python"])   # Lighthouse's own Python

    def test_requirements_that_can_t_be_installed_leave_nothing_installed(self):
        missing = os.path.join(self.src_root, "nothing-0.1-py3-none-any.whl")
        status, said = self.install(self.app(name="broke", requirements=f"{missing}\n"))
        self.assertEqual(status, 400, said)
        self.assertIn("requirements.txt couldn't be installed", said["error"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "apps", "broke", "app.toml")))


if __name__ == "__main__":
    unittest.main()
