"""The agent layer's types, checked (DESIGN.md, "Step 20c", phase 4: no dicts past the store): pyright, pinned in the
`dev` extra (pyproject.toml), on the parts of lighthouse/agents/ that pass domain types alone -- [tool.pyright]'s
`include` -- each `strict` where it allows, else standard with why ([tool.lighthouse.types]'s `standard`); a strict part's
file's own exception said in it (`# pyright: standard`, and why).
Without pyright installed (`pip install -e ".[dev]"`), skipped."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tomllib
import unittest
import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _settings() -> dict:
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
        return tomllib.load(fh)


class TypesTest(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("pyright") is None:
            self.skipTest('not run: pyright is not installed: pip install -e ".[dev]"')

    def test_the_parts_converted_check_clean(self):
        run = subprocess.run([sys.executable, "-m", "pyright", "--outputjson", "--pythonpath", sys.executable],
                             cwd=ROOT, capture_output=True, text=True, timeout=900)
        try:
            got = json.loads(run.stdout)
        except ValueError:
            self.fail(f"pyright said no JSON (exit {run.returncode}): {run.stdout[-2000:]}{run.stderr[-2000:]}")
        errors = [f"{os.path.relpath(d['file'], ROOT)}:{d['range']['start']['line'] + 1}: {d['message']} "
                  f"({d.get('rule', '')})" for d in got["generalDiagnostics"] if d["severity"] == "error"]
        self.assertEqual(errors, [], "\n".join(errors[:60]))
        self.assertGreater(got["summary"]["filesAnalyzed"], 0)

    def test_the_pinned_pyright_runs(self):
        pinned = next(d for d in _settings()["project"]["optional-dependencies"]["dev"] if d.startswith("pyright"))
        run = subprocess.run([sys.executable, "-m", "pyright", "--version"], cwd=ROOT, capture_output=True, text=True,
                             timeout=300)
        self.assertIn(pinned.split("==")[1], run.stdout)

    def test_each_part_checked_strict_unless_it_says_why(self):
        """A part checked is checked strict, or standard with why (pyproject.toml's [tool.lighthouse.types] `standard`);
        a file of a strict part that is not says why, in words (its `# pyright:` line's)."""
        settings = _settings()["tool"]["pyright"]
        standard = _settings()["tool"].get("lighthouse", {}).get("types", {}).get("standard", {})
        self.assertEqual(sorted(settings["include"]), sorted(settings["strict"] + list(standard)))
        self.assertFalse(set(standard) & set(settings["strict"]))
        for part, why in standard.items():
            self.assertGreater(len(why.split()), 3, f"{part}: checked standard, and not said why")
        for part in settings["strict"]:
            for folder, _, files in os.walk(os.path.join(ROOT, part)):
                for name in files:
                    if not name.endswith(".py"):
                        continue
                    with open(os.path.join(folder, name), encoding="utf-8") as fh:
                        text = fh.read()
                    said = re.search(r"^# pyright: (basic|standard)\n# \((.+)", text, re.M)
                    if re.search(r"^# pyright: (basic|standard)", text, re.M):
                        self.assertIsNotNone(said, f"{name}: not strict, and not said why")


if __name__ == "__main__":
    unittest.main()
