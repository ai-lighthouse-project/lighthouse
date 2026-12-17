"""The old names step 15.12b moved, kept a release (to 15.13) as forwarders, as the app repositories use them: the
harness's `application_layer.testing` -- its names, its modules (the same objects as lighthouse.testing's, not copies) and
its commands (`python -m application_layer.testing.<it>`) -- `import application_layer` and its folders' names, and the
SDK's own import names, `lighthouse_app` and `lighthouse_interface`, as they were."""

import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
import lighthouse  # noqa: E402,F401 - this checkout's lighthouse_app first (lighthouse/sdk)


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("LIGHTHOUSE_")}
    env["PYTHONPATH"] = os.pathsep.join([ROOT] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    return env


class OldNamesTest(unittest.TestCase):
    def test_application_layer_names_the_sdk_s_new_folder(self):
        import application_layer
        import lighthouse_app
        import lighthouse_interface
        sdk = os.path.join(ROOT, "lighthouse", "sdk")
        self.assertEqual((application_layer.LIBRARY_ROOT, application_layer.INTERFACE_ROOT), (sdk, sdk))
        self.assertEqual(os.path.dirname(os.path.dirname(lighthouse_app.__file__)), sdk)
        self.assertEqual(os.path.dirname(os.path.dirname(lighthouse_interface.__file__)), sdk)
        from lighthouse_app.manifest import load      # an import an app makes, as before
        from lighthouse_interface.definition import CALLS
        self.assertTrue(callable(load) and CALLS)

    def test_the_harness_s_names_and_modules_are_lighthouse_testing_s(self):
        import application_layer.testing as old
        import lighthouse.testing as new
        for name in new.__all__:
            self.assertIs(getattr(old, name), getattr(new, name), name)
        from application_layer.testing import HomeBase, Panel, Platform  # noqa: F401
        from application_layer.testing.panel import Panel as OldPanel
        from application_layer.testing import home as old_home
        import application_layer.testing.system as old_system
        import lighthouse.testing.home
        import lighthouse.testing.panel
        import lighthouse.testing.system
        self.assertIs(OldPanel, lighthouse.testing.panel.Panel)
        self.assertIs(old_home, lighthouse.testing.home)                      # the module itself, not a copy
        self.assertIs(old_system, lighthouse.testing.system)
        self.assertIs(sys.modules["application_layer.testing.home"], lighthouse.testing.home)
        self.assertEqual(lighthouse.testing.home.__spec__.name, "lighthouse.testing.home")   # its own spec kept
        with self.assertRaises(ImportError):
            import application_layer.testing.no_such_module  # noqa: F401

    def test_its_commands_run_as_lighthouse_testing_s(self):
        for module in ("serve", "system"):
            done = subprocess.run([sys.executable, "-m", f"application_layer.testing.{module}", "--help"], env=_env(),
                                  cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, f"{module}: {done.stderr}")
            self.assertIn(f"python -m lighthouse.testing.{module}", done.stdout, module)
        done = subprocess.run([sys.executable, "-m", "application_layer.testing.e2e_path"], env=_env(), cwd=ROOT,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()),
                         (0, os.path.join(ROOT, "lighthouse", "testing", "e2e")), done.stderr)
        # (lint_panels's command runs ESLint, from a front end's node_modules: its script, the same)
        import application_layer.testing.lint_panels as old
        self.assertEqual(old.SCRIPT, os.path.join(ROOT, "lighthouse", "testing", "lint_panels.mjs"))


if __name__ == "__main__":
    unittest.main()
