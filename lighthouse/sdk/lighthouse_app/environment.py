"""An app's own Python environment (DESIGN.md, "Step 15", choice 9: Python packaging stays with the Python SDK): an app
with dependencies -- its requirements.txt, or its pyproject.toml's [project] dependencies -- gets a virtual environment
of its own as it is installed, at <its folder>/.venv, with lighthouse_app installed in it first, with the interface it is
built on, lighthouse_interface (this Lighthouse's copies: what it was written against speaks with this platform), and its
dependencies after. An app with none runs on Lighthouse's own Python, lighthouse_app found on its path (the platform says
where). The platform's installer (lighthouse/platform/src/installer/environment.ts) makes it by the command below.

An app laid out as a Python package -- a pyproject.toml with a [project] name, and its modules in a package folder
beside it (`notepad/backend.py`, its manifest's command `python -m notepad.backend`) -- has its folder installed in
its environment as `pip install -e .` installs one (`package`: a .pth naming it, so no build backend need be fetched),
its modules importable by their package's name from anywhere its Python runs; its process runs in its folder, so they
import on Lighthouse's Python too.

    dependencies(folder)    what it needs installed: its requirements.txt's lines, else its pyproject's dependencies
    package(folder)         its pyproject's [project] name, if it is laid out as a package (above); None if not
    python(folder)          its environment's interpreter, if it has one
    interpreter(folder)     the Python its `python` command runs on: its environment's, else Lighthouse's
    make(folder)            its environment made (again), lighthouse_app and its dependencies installed -> its interpreter;
                            VenvError, with pip's last words, when that fails
    library_wheels(dir)     lighthouse_interface and lighthouse_app, each a wheel made from the copy this process imports:
                            installed with no network and no build, whether Lighthouse runs from a checkout or from a
                            wheel of its own; lighthouse_interface's with the contract as data in its own data/ (in a
                            checkout that is lighthouse/platform/protocols/, outside its folder)

The command, run on Lighthouse's Python with this Lighthouse's lighthouse_app first on its path:

    python -m lighthouse_app.environment make FOLDER [--if-needed] [--base PYTHON]
                            its environment made (again) -> its interpreter, a line on stdout; --if-needed: only for
                            an app with dependencies (none: nothing made, nothing said); --base: the Python it is made
                            from (this one's, else). Its failure: VenvError's words on stderr, exit status 1
    python -m lighthouse_app.environment dependencies FOLDER
                            what it needs installed, a line each

Standard library (and pip, in the environment it makes) only."""

import argparse
import base64
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:  # Python before 3.11 (another machine's python3): a pyproject.toml is not read there
    tomllib = None
import zipfile
from typing import Dict, List, Optional

VENV = ".venv"
REQUIREMENTS = "requirements.txt"
PIP_WAIT = 900.0                  # seconds an install may take: a large dependency, a slow network


class VenvError(RuntimeError):
    """Why an app's environment couldn't be made, in words the user reads."""


def dependencies(folder: str) -> List[str]:
    """What the app in `folder` needs installed: its requirements.txt's requirements (as pip reads them: a `-r` line
    goes too), else its pyproject.toml's [project] dependencies; [] for none."""
    req = os.path.join(folder, REQUIREMENTS)
    if os.path.isfile(req):
        with open(req, encoding="utf-8") as fh:
            lines = [ln.split("#", 1)[0].strip() for ln in fh]
        return [ln for ln in lines if ln]
    project = os.path.join(folder, "pyproject.toml")
    if tomllib is None and os.path.isfile(project):
        raise VenvError(f"{project}: reading it needs Python 3.11 or later; this is Python "
                        f"{sys.version_info[0]}.{sys.version_info[1]} (a requirements.txt beside it is read instead)")
    try:
        with open(project, "rb") as fh:
            deps = (tomllib.load(fh).get("project") or {}).get("dependencies") or []
    except (OSError, ValueError, AttributeError):          # (tomllib.TOMLDecodeError is a ValueError)
        return []
    return [str(d) for d in deps if isinstance(d, str) and d.strip()]


def package(folder: str) -> Optional[str]:
    """The app's [project] name, if it is laid out as a Python package: a pyproject.toml naming it, and a package
    folder (one holding __init__.py) beside it; None if not (or not read: Python before 3.11)."""
    if tomllib is None:
        return None
    try:
        with open(os.path.join(folder, "pyproject.toml"), "rb") as fh:
            name = (tomllib.load(fh).get("project") or {}).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    try:
        dirs = [d for d in os.listdir(folder) if not d.startswith(".") and d != VENV]
    except OSError:
        return None
    return name if any(os.path.isfile(os.path.join(folder, d, "__init__.py")) for d in dirs) else None


def python(folder: str) -> Optional[str]:
    """The interpreter of the app's own environment, if it has one."""
    for rel in (("bin", "python"), ("Scripts", "python.exe")):
        path = os.path.join(folder, VENV, *rel)
        if os.path.isfile(path):
            return path
    return None


def interpreter(folder: str) -> str:
    """The Python an app's `python` runs on: its environment's, else Lighthouse's own."""
    return python(folder) or sys.executable


def make(folder: str, base: Optional[str] = None) -> str:
    """The app's environment at <folder>/.venv, made afresh from `base` (Lighthouse's Python): lighthouse_app installed (and
    lighthouse_interface, which it is built on), then its dependencies -> its interpreter. VenvError: it couldn't be."""
    where = os.path.join(folder, VENV)
    shutil.rmtree(where, ignore_errors=True)
    _run([base or sys.executable, "-m", "venv", where], folder, "Python couldn't make its environment")
    py = python(folder)
    if py is None:
        raise VenvError(f"{where}: made, but holds no Python")
    with tempfile.TemporaryDirectory(prefix="lighthouse-app-wheel-") as tmp:
        _run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-index", "--no-deps",
              *library_wheels(tmp)], folder, "lighthouse_app couldn't be installed in its environment")
    if package(folder):                                         # its folder on its path, as `pip install -e .`
        _put_on_path(py, folder)
    req = os.path.join(folder, REQUIREMENTS)
    deps = dependencies(folder)
    if os.path.isfile(req):
        _run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", REQUIREMENTS], folder,
             f"its {REQUIREMENTS} couldn't be installed")
    elif deps:
        _run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *deps], folder,
             "its pyproject.toml's dependencies couldn't be installed")
    return py


def _put_on_path(py: str, folder: str) -> None:
    """The app's folder put on its environment's path: a .pth file in its site-packages naming it."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    try:
        got = subprocess.run([py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                             capture_output=True, text=True, timeout=60, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise VenvError(f"its package couldn't be installed in its environment: {exc}") from None
    site = got.stdout.strip()
    if got.returncode != 0 or not os.path.isdir(site):
        raise VenvError("its package couldn't be installed in its environment: no site-packages")
    with open(os.path.join(site, "_lighthouse_app_folder.pth"), "w", encoding="utf-8") as fh:
        fh.write(os.path.abspath(folder) + "\n")


def _run(cmd: List[str], cwd: str, failed: str) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")}
    try:
        got = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=PIP_WAIT, env=env,
                             stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise VenvError(f"{failed}: it took over {int(PIP_WAIT)} s") from None
    except OSError as exc:
        raise VenvError(f"{failed}: {exc}") from None
    if got.returncode != 0:
        said = [ln.strip() for ln in (got.stderr or got.stdout or "").splitlines() if ln.strip()]
        raise VenvError(f"{failed}: {said[-1] if said else f'exit status {got.returncode}'}")


def library_wheels(directory: str) -> List[str]:
    """lighthouse_interface and lighthouse_app, as this process imports them, each made a wheel in `directory` -> their
    paths, the interface first (module doc)."""
    import lighthouse_app                                          # (this Lighthouse's: lighthouse, or the command's
    import lighthouse_interface                                    # PYTHONPATH, puts it first, and lighthouse_app the
    #                                                             interface beside it)
    return [_wheel(directory, lighthouse_interface, "lighthouse-interface", "The lighthouse interface: Lighthouse's contract with "
                   "its apps", also={"data": lighthouse_interface.PROTOCOLS}),
            _wheel(directory, lighthouse_app, "lighthouse-app", "What a Lighthouse app is written with")]


def _wheel(directory: str, package, dist_name: str, summary: str, also: Optional[Dict[str, str]] = None) -> str:
    """Package `package` (an imported module), every file of its folder -- and of each folder `also` names, as the
    package's subfolder it is keyed by, where that is not the package's own -- made a wheel named `dist_name` -> its
    path."""
    root = os.path.dirname(os.path.abspath(package.__file__))
    name, version = package.__name__, package.__version__
    dist = f"{name}-{version}.dist-info"
    path = os.path.join(directory, f"{name}-{version}-py3-none-any.whl")
    files = {}
    folders = [(root, "")] + [(os.path.abspath(f), sub + "/") for sub, f in (also or {}).items()
                              if os.path.abspath(f) != os.path.join(root, sub)]
    for top, under in folders:
        for folder, dirs, names in os.walk(top):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for file in sorted(names):
                if file.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(folder, file)
                with open(full, "rb") as fh:
                    files[f"{name}/{under}" + os.path.relpath(full, top).replace(os.sep, "/")] = fh.read()
    files[f"{dist}/METADATA"] = (f"Metadata-Version: 2.1\nName: {dist_name}\nVersion: {version}\n"
                                 f"Summary: {summary}\nRequires-Python: >=3.11\n").encode()
    files[f"{dist}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: lighthouse\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = []
    for file, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{file},sha256={digest},{len(data)}")
    record.append(f"{dist}/RECORD,,")
    files[f"{dist}/RECORD"] = ("\n".join(record) + "\n").encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for file, data in files.items():
            z.writestr(file, data)
    return path


def main(argv: Optional[List[str]] = None) -> int:
    """The command (module doc)."""
    ap = argparse.ArgumentParser(prog="python -m lighthouse_app.environment",
                                 description="An app's own Python environment, as Lighthouse installs the app.")
    sub = ap.add_subparsers(dest="op", required=True)
    mk = sub.add_parser("make", help="its environment made (again): its interpreter said")
    mk.add_argument("folder")
    mk.add_argument("--if-needed", action="store_true", help="only for an app with dependencies")
    mk.add_argument("--base", help="the Python it is made from (this one's, else)")
    deps = sub.add_parser("dependencies", help="what it needs installed, a line each")
    deps.add_argument("folder")
    opts = ap.parse_args(argv)
    folder = os.path.abspath(opts.folder)
    if opts.op == "dependencies":
        for d in dependencies(folder):
            print(d)
        return 0
    if opts.if_needed and not dependencies(folder):
        return 0
    try:
        print(make(folder, opts.base), flush=True)
    except VenvError as exc:
        print(str(exc), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
