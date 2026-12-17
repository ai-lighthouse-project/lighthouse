"""The system tier's `config` and `manage_apps` as the platform answers them (DESIGN.md, "The end": Settings, a first
party app, with the app manager in it): through a real platform on
a test home, as the page's own connection makes them (the compositor: what the page's Settings and Apps page call) and
as a first party app's panel does -- each the same as the route it takes the place of answered, every refusal of its
kind; refused to an app not first party whatever it asks, and to a first party app that does not ask the capability.
And Settings itself, shipped with Lighthouse (apps/settings): found on every home, never uninstalled, nothing to agents.

ag's settings are set by the real `ag model`'s code (the agent layer's `home_command`), as test_local_api_settings.py's are; an
app installed from a folder of the test's own, as test_platform_app_catalog.py's."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.testing import Platform, HomeBase, Panel, write_app  # noqa: E402
from lighthouse_interface import capabilities as rules  # noqa: E402
from lighthouse_interface import definition  # noqa: E402

SHIPPED = os.path.join(ROOT, "apps")    # the apps Lighthouse ships, in a checkout


def shipped_apps() -> list:
    """The names of the apps Lighthouse ships: each a folder of SHIPPED holding an app.toml."""
    from lighthouse_interface.manifest import load
    return sorted(load(os.path.join(SHIPPED, n)).name for n in os.listdir(SHIPPED)
                  if os.path.isfile(os.path.join(SHIPPED, n, "app.toml")))


CONFIG = [c.name for c in definition.SYSTEM.values() if c.capability == "config" and c.where == definition.BOTH]
MANAGE = [c.name for c in definition.SYSTEM.values() if c.capability == "manage_apps" and c.where == definition.BOTH]

TOML = """
name = "{name}"
label = "{label}"
version = "{version}"
lighthouse = "1.3"
instances = "many"
[panel]
entry = "panel/index.html"
{more}
[capabilities]
{caps}
"""

#: An app to install, with a setting of its own, as the Apps page shows one.
TIDY = """
[[settings]]
name = "every"
label = "Every"
type = "choice"
choices = ["day", "week"]
default = "day"
"""

#: System panels hidden from the app catalog. Chat is listed there so its appearance can be configured.
HIDDEN_SYSTEM_PANELS = {"monitor", "notifications", "groups", "launcher", "sidebar"}


def app(root: str, name: str, caps: str = "", version: str = "1", more: str = "") -> str:
    return write_app(root, name, TOML.format(name=name, label=name.capitalize(), version=version, caps=caps,
                                             more=more))


class SettingsCallsTest(HomeBase):
    """A platform on a test home: `prefs` a first party app asking config and manage_apps (as Settings, which Lighthouse
    ships, does), `stranger` one not first party asking them too, `plain` a first party app asking neither; `tidy`, a
    folder of the test's own to install."""

    def setUp(self):
        super().setUp()
        first = os.path.join(self.tmp.name, "first")
        env = mock.patch.dict(os.environ, {rules.FIRST_PARTY_ENV: first, "PYTHONPATH": ROOT})
        env.start()
        self.addCleanup(env.stop)
        both = "config = true\nmanage_apps = true"
        folders = [app(first, "prefs", both), app(os.path.join(self.tmp.name, "path"), "stranger", both),
                   app(first, "plain", "notify = true")]
        self.tidy = app(os.path.join(self.tmp.name, "src"), "tidy", more=TIDY)
        self.d = Platform(apps=folders, live_updates=True).within(self)
        self.page = Panel.page(self.d, timeout=60)
        self.addCleanup(self.page.close)
        self.work = tempfile.mkdtemp(dir=self.tmp.name)

    def value(self, call, args=None, p=None):
        got = (p or self.page).call(call, args or {})
        self.assertNotIn("error", got, f"{call}: {got}")
        return got.get("value")

    def error(self, call, args=None, p=None):
        got = (p or self.page).call(call, args or {})
        self.assertIn("error", got, f"{call}: {got}")
        return got

    # -- config

    def test_ag_s_settings_read_and_the_model_set_as_the_routes_did(self):
        got = self.value("config.read")                                     # config.toml as the agent layer reads it
        self.assertEqual(set(got), {"path", "exists", "text", "version", "error", "env", "llm", "policies", "pollers",
                                    "cli"})
        self.assertEqual(os.path.realpath(got["path"]), os.path.realpath(os.path.join(self.ag_home, "config.toml")))
        got = self.value("config.model", {"model": "claude-code/sonnet", "key_env": "MY_KEY"})
        said = got.pop("said")
        self.assertIn("model:     claude-code/sonnet", said)
        self.assertEqual(got, self.value("config.read"))
        self.assertEqual((got["exists"], got["llm"]["model"], got["llm"]["key_env"]),
                         (True, "claude-code/sonnet", "MY_KEY"))
        got = self.value("config.model", {"model": "claude-code/sonnet", "key_env": ""})   # "": removed
        self.assertEqual(got["llm"]["key_env"], "")

    def test_a_new_group_s_defaults_and_the_file_itself_set_as_read(self):
        got = self.value("config.model", {"model": "claude-code/sonnet"})
        got = self.value("config.defaults", {"version": got["version"], "pollers": [], "group": "work"})
        self.assertEqual(got, self.value("config.read"))
        self.assertEqual((got["pollers"]["default"], got["cli"]["gatherer"]), ([], "work"))
        got = self.value("config.save", {"version": got["version"],
                                         "text": got["text"].replace("claude-code/sonnet", "x/y")})
        self.assertEqual(got["llm"]["model"], "x/y")

    def test_its_refusals_each_of_its_kind(self):
        os.remove(self.value("config.read")["path"])                      # (the test home's: none, as before ag ran)
        self.assertFalse(self.value("config.read")["exists"])
        self.assertEqual(self.error("config.model", {"model": " "})["error"], "invalid")
        got = self.error("config.defaults", {"version": self.value("config.read")["version"], "group": "w"})
        self.assertEqual(got["error"], "refused")                         # no config.toml yet
        self.assertIn("no config.toml yet", got["message"])
        read = self.value("config.model", {"model": "claude-code/sonnet"})
        got = self.error("config.defaults", {"version": read["version"], "group": "a b"})
        self.assertEqual(got["error"], "invalid")
        self.assertEqual(self.error("config.save", {"version": "stale", "text": read["text"]})["error"], "refused")
        got = self.error("config.save", {"version": read["version"], "text": read["text"] + "\n[broken"})
        self.assertEqual(got["error"], "invalid")
        self.assertEqual(self.error("config.model", {})["error"], "invalid")             # (the one check's)

    def test_the_look_is_the_page_s_never_the_server_s(self):
        got = self.error("config.look", {"theme": "light"})
        self.assertEqual(got["error"], "not_found")

    # -- manage_apps

    def test_an_app_staged_installed_chosen_for_and_uninstalled(self):
        catalog = self.value("apps.catalog")
        self.assertEqual(catalog["installed"], self.d.get("/api/apps/catalog")["installed"])
        self.assertEqual({a["name"] for a in catalog["installed"]},
                         {"prefs", "stranger", "plain", *shipped_apps()} - HIDDEN_SYSTEM_PANELS)
        chat = next(a for a in catalog["installed"] if a["name"] == "chat")
        self.assertEqual(chat["origin"], "lighthouse")
        self.assertIn("chat_style", {setting["name"] for setting in chat["settings"]})
        shipped = next(a for a in catalog["installed"] if a["name"] == "settings")      # Lighthouse's own: shipped
        self.assertEqual(shipped["origin"], "lighthouse")
        got = self.error("apps.uninstall", {"name": "settings"})                       # never uninstalled
        self.assertEqual(got["error"], "invalid")
        self.assertIn("comes with Lighthouse", got["message"])
        staged = self.value("apps.stage", {"source": self.tidy})
        self.assertEqual((staged["name"], staged["label"]), ("tidy", "Tidy"))
        self.assertNotIn("installed", staged)
        self.assertEqual(self.value("apps.install", {"id": staged["id"]}), {"name": "tidy"})
        listed = next(a for a in self.value("apps.catalog")["installed"] if a["name"] == "tidy")
        self.assertEqual([(s["name"], s["value"]) for s in listed["settings"]], [("every", "day")])
        inst = self.d.open("tidy", "g", self.work)                        # on in every group at once
        self.assertEqual(inst.app, "tidy")
        self.assertEqual(self.value("apps.choose", {"app": "tidy", "settings": {"every": "week"}}),
                         {"settings": {"every": "week"}})
        self.assertEqual(self.value("apps.choose", {"app": "tidy", "on_task": "folder"}), {"on_task": "folder"})
        listed = next(a for a in self.value("apps.catalog")["installed"] if a["name"] == "tidy")
        self.assertEqual((listed["settings"][0]["value"], listed["on_task"]), ("week", "folder"))
        self.assertEqual(self.value("apps.uninstall", {"name": "tidy"}), {"name": "tidy", "how": "home"})
        self.assertNotIn("tidy", {a["name"] for a in self.value("apps.catalog")["installed"]})

    def test_an_update_says_what_changes_and_a_staged_one_is_discarded(self):
        self.value("apps.install", {"id": self.value("apps.stage", {"source": self.tidy})["id"]})
        app(os.path.join(self.tmp.name, "src"), "tidy", version="2", more=TIDY, caps="notify = true")
        staged = self.value("apps.stage", {"source": self.tidy})
        self.assertEqual(staged["installed"]["name"], "tidy")
        self.assertEqual(staged["changes"]["version"], ["1", "2"])
        self.assertIsNone(self.value("apps.discard", {"id": staged["id"]}))
        self.assertEqual(self.error("apps.install", {"id": staged["id"]})["error"], "invalid")    # gone
        staged = self.value("apps.stage", {"source": self.tidy})
        self.assertEqual(self.value("apps.install", {"id": staged["id"], "update": True}), {"name": "tidy"})
        listed = next(a for a in self.value("apps.catalog")["installed"] if a["name"] == "tidy")
        self.assertEqual(listed["version"], "2")
        self.assertEqual(self.value("apps.updates"), {})                  # none installed from git

    def test_its_refusals_each_of_its_kind_too(self):
        self.assertEqual(self.error("apps.stage", {"source": os.path.join(self.tmp.name, "none")})["error"],
                         "invalid")
        self.assertEqual(self.error("apps.uninstall", {"name": "ghost"})["error"], "invalid")
        got = self.error("apps.uninstall", {"name": "stranger"})          # on LIGHTHOUSE_APPS_PATH: removed there
        self.assertEqual(got["error"], "invalid")
        self.assertIn("LIGHTHOUSE_APPS_PATH", got["message"])
        self.assertEqual(self.error("apps.retry", {"name": "ghost"})["error"], "invalid")   # (no first run here)
        self.assertEqual(self.error("apps.choose", {"app": "prefs"})["error"], "invalid")
        self.assertEqual(self.error("apps.choose", {"app": "prefs", "agent": True})["error"], "invalid")
        self.assertEqual(self.error("apps.choose", {"app": "prefs", "settings": {"x": 1}})["error"], "invalid")
        self.assertEqual(self.error("apps.choose", {"app": "ghost", "on_task": "no"})["error"], "not_found")
        self.assertEqual(self.error("apps.decide", {"id": "nope", "approve": True})["error"], "not_found")

    def test_an_agent_s_request_answered_by_the_user(self):
        staged = self.value("apps.stage", {"source": self.tidy})
        waiting = self.d.post("/api/apps/install", {"id": staged["id"], "actor": "c1"})["waiting"]
        self.assertEqual(waiting["state"], "waiting")
        asked = self.value("apps.catalog")["requests"]                  # what Settings puts to the user
        self.assertEqual([(r["id"], r["op"], r["about"]["name"]) for r in asked], [(waiting["id"], "install", "tidy")])
        self.assertTrue(asked[0]["who"].startswith(("Agent c1", "c1")) or "(g)" in asked[0]["who"], asked[0]["who"])
        got = self.value("apps.decide", {"id": waiting["id"], "approve": True})
        self.assertEqual((got["id"], got["state"]), (waiting["id"], "approved"))
        catalog = self.value("apps.catalog")
        self.assertIn("tidy", {a["name"] for a in catalog["installed"]})
        self.assertEqual(catalog["requests"], [])                        # answered: no longer waiting
        waiting = self.d.post("/api/apps/uninstall", {"name": "tidy", "actor": "c1"})["waiting"]
        self.assertEqual(self.value("apps.decide", {"id": waiting["id"], "approve": False})["state"], "declined")
        self.assertIn("tidy", {a["name"] for a in self.value("apps.catalog")["installed"]})

    # -- who may

    def test_a_first_party_panel_makes_them_and_no_other_app_does(self):
        inst = self.d.open("prefs", "g", self.work)
        with Panel(self.d, "prefs", inst, timeout=60) as p:
            calls = p.hello["hello"]["calls"]
            self.assertLessEqual({*CONFIG, *MANAGE}, set(calls))         # served to it
            self.assertNotIn("config.look", calls)                     # the page's
            self.assertEqual(self.value("config.read", p=p), self.value("config.read"))
            self.assertEqual(self.value("apps.updates", p=p), {})
        for name, said in (("stranger", "only an app that comes with Lighthouse"),
                           ("plain", "capabilities.config")):
            inst = self.d.open(name, "g", self.work)
            with Panel(self.d, name, inst) as p:
                self.assertNotIn("config.read", p.hello["hello"]["calls"])
                for call, args in (("config.read", {}), ("config.save", {"text": "", "version": ""}),
                                   ("apps.catalog", {}), ("apps.uninstall", {"name": "prefs"}),
                                   ("apps.decide", {"id": "x", "approve": True})):
                    with self.subTest(app=name, call=call):
                        got = self.error(call, args, p)
                        self.assertEqual(got["error"], "refused")
                        self.assertIn(said if name == "stranger" or call.startswith("config.")
                                      else "capabilities.manage_apps", got["message"])


if __name__ == "__main__":
    unittest.main()
