"""Lighthouse's tests, as a package only so that a module run by its name from the repository's root
(`python -m unittest tests.test_x`, `tests.context.test_y`) finds the suite's guard: this folder is put at the end
of sys.path, as discovery and a run from tests/ have it on theirs. Every test module imports the guard
(tests/_suite_home) before anything outside the standard library (tests/selection/checks.py checks it); this file
does not -- `python -m tests.selection`, the plan's and the go-live check's, imports it too, and a guard here would
set LIGHTHOUSE_HOME for every suite those start."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
