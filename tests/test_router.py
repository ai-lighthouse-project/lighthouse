"""The server's router (DESIGN.md, step 43, I2; lighthouse/core/router/): two instances' links joined to it -- a request
from one passed to the other and its answer back, its error as it came; an instance not connected refused plainly, at
once; and its restarts (the coordinator's): the links join again by themselves, a call in flight across the gap
answered `unavailable` -- never left hanging -- a call for an instance gone just now waiting for it, up to the grace,
and `up` counting it up meanwhile. The router served in this process, on a folder of its own."""

import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path.insert(0, ROOT)

import _suite_home  # noqa: E402,F401 - the suite's home, never the user's, before anything reads one
from lighthouse.core.router import bound_socket, link as router_link, server as router  # noqa: E402
from lighthouse.utils import rpc  # noqa: E402

GRACE = 1.5


def until(test, wait=10.0):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(0.02)
    return bool(test())


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-rt-")         # (short: a socket's path)
        self.addCleanup(self.tmp.cleanup)
        self.sock = os.path.join(self.tmp.name, "router.sock")
        self.server = None
        self.serve()
        self.seen = []
        self.links = {}
        for name in ("a", "b"):
            self.links[name] = self.link(name)
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())), "not joined")

    def tearDown(self):
        for l in self.links.values():
            l.close()
        if self.server is not None:
            self.server.stop(0.5)

    def serve(self, version=None):
        self.router = router.Router(grace=GRACE)
        interface = router.interface()
        if version is not None:
            interface = rpc.Interface({**interface.data, "version": version})
        self.server = rpc.serve(self.sock, interface, self.router, name="router-test")

    def drop(self, name):
        """The instance's connection ended without its leaving (a crash, a link cut): stopped, its client closed."""
        link = self.links[name]
        link.stopping.set()
        if link.client is not None:
            link.client.close()

    def link(self, name):
        def serve(frm, op, args):
            self.seen.append((name, frm, op, args))
            if op == "fail":
                raise rpc.Refused(f"{name} says no")
            if op == "slow":
                time.sleep(args.get("s", 2))
            return {"by": name, "from": frm, "op": op, "args": args}
        return router_link.RouterLink(self.sock, f"id-{name}", name, f"/h/{name}", serve, grace=GRACE,
                                      said=lambda text: None).start()

    def test_a_request_passed_to_the_instance_it_names_and_back(self):
        got = self.links["a"].call("id-b", "send", {"agent": "x", "text": "hi"})
        self.assertEqual(got, {"by": "b", "from": "id-a", "op": "send", "args": {"agent": "x", "text": "hi"}})
        with self.assertRaisesRegex(rpc.Refused, "b says no"):
            self.links["a"].call("id-b", "fail")
        self.assertEqual(self.links["b"].up(), {"id-a": True, "id-b": True})

    def test_older_router_still_routes_messages_but_cannot_route_launches(self):
        self.server.stop(0.2)
        self.serve("1.1")
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())
                              and set(self.router.joined) == {"id-a", "id-b"}))
        self.assertEqual(self.links["a"].call("id-b", "send", {"text": "hi"})["by"], "b")
        self.seen.clear()
        for operation in ("agents.create", "agents.stageImages"):
            args = {"op": operation, "args": {"gatherer": "g"}}
            with self.subTest(operation=operation):
                with self.assertRaisesRegex(rpc.Unavailable, "Update the data server"):
                    self.links["a"].call("id-b", "platform", args)
                # A callback forwarded by an older server, with no authorization result.
                header, _ = self.router.joined["id-b"].link.call(
                    "serve", rpc.frames.dumps({"from": "id-a", "op": "platform", "args": args}), 2
                )
                self.assertEqual(header.get("error"), "unavailable")
        self.assertEqual(self.seen, [])

    def test_an_agents_message_needs_a_router_that_checks_it_at_both_ends(self):
        """(router 1.3) An agent's message to another instance's agent (`deliver`) is checked as a launch is: a router
        older than 1.3 passes it unchecked, so the sending link never sends it there, and a receiving link refuses one
        such a router forwards."""
        self.server.stop(0.2)
        self.serve("1.2")
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())
                              and set(self.router.joined) == {"id-a", "id-b"}))
        self.seen.clear()
        args = {"actor": "x", "agent": "y", "ref": "y", "with": [], "group": "g", "alone": False, "text": "hi"}
        with self.assertRaisesRegex(rpc.Unavailable, "Update the data server before messaging an agent"):
            self.links["a"].call("id-b", "deliver", args)
        header, _ = self.router.joined["id-b"].link.call(
            "serve", rpc.frames.dumps({"from": "id-a", "op": "deliver", "args": args}), 2)
        self.assertEqual(header.get("error"), "unavailable")
        self.assertEqual(self.seen, [])

    def test_a_peers_folders_need_a_router_that_checks_the_browse_at_both_ends(self):
        """(router 1.4) A start box's Browse… of another instance's folders (`machines.listing`) is checked as a launch
        is: a router older than 1.4 passes it unchecked, so the asking link never sends it, and a receiving link refuses
        one such a router forwards."""
        self.server.stop(0.2)
        self.serve("1.3")
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())
                              and set(self.router.joined) == {"id-a", "id-b"}))
        self.seen.clear()
        args = {"op": "machines.listing", "args": {"group": "g", "dir": "~"}}
        with self.assertRaisesRegex(rpc.Unavailable, "Update the data server before browsing"):
            self.links["a"].call("id-b", "platform", args)
        header, _ = self.router.joined["id-b"].link.call(
            "serve", rpc.frames.dumps({"from": "id-a", "op": "platform", "args": args}), 2)
        self.assertEqual(header.get("error"), "unavailable")
        self.assertEqual(self.seen, [])

    def test_an_instance_not_connected_is_refused_at_once(self):
        self.router.started -= GRACE                                         # (a router up longer than the grace)
        t = time.monotonic()
        with self.assertRaisesRegex(rpc.Unavailable, "id-c is not connected"):
            self.links["a"].call("id-c", "send")
        self.assertLess(time.monotonic() - t, 1.0)

    def test_an_instance_gone_just_now_is_waited_for_and_counted_up_meanwhile(self):
        self.drop("b")
        self.assertTrue(until(lambda: self.router.joined["id-b"].gone is not None))
        self.assertTrue(self.links["a"].up()["id-b"])                       # (within the grace)
        back = threading.Timer(0.5, lambda: self.links.__setitem__("b", self.link("b")))
        back.start()
        got = self.links["a"].call("id-b", "send", {"n": 1})                # waits for it to join again
        self.assertEqual(got["by"], "b")
        self.drop("b")
        self.assertTrue(until(lambda: self.router.joined["id-b"].gone is not None))
        t = time.monotonic()
        with self.assertRaisesRegex(rpc.Unavailable, "not connected"):
            self.links["a"].call("id-b", "send")                             # refused once the grace is over
        self.assertLess(time.monotonic() - t, GRACE + 1.0)
        self.assertTrue(until(lambda: not self.links["a"].up().get("id-b", True), GRACE + 1))

    def test_an_instance_that_stops_of_itself_is_refused_at_once(self):
        self.links["b"].close()                                              # (`leave` first)
        # (its `leave` answered within its 2 s bound, as a stop waits for it -- on a loaded machine, recorded a little
        # after: the refusal "at once" is from then)
        self.assertTrue(until(lambda: self.router.joined["id-b"].left, 5))
        t = time.monotonic()
        with self.assertRaisesRegex(rpc.Unavailable, "b is not running"):
            self.links["a"].call("id-b", "send")
        self.assertLess(time.monotonic() - t, 1.0)
        self.assertFalse(self.links["a"].up()["id-b"])
        self.links["b"] = self.link("b")                                     # back: joined, up again
        self.assertTrue(until(lambda: self.links["b"].connected))
        self.assertEqual(self.links["a"].call("id-b", "send")["by"], "b")

    def test_whether_the_router_has_run_past_its_grace_said_with_the_instances(self):
        """(1.1, I3) `settled`: an instance it lists not is down once the router has run past its grace."""
        self.assertEqual(self.links["a"].seen(), ({"id-a": True, "id-b": True}, False))   # (just started)
        self.router.started -= GRACE
        self.assertEqual(self.links["a"].seen(), ({"id-a": True, "id-b": True}, True))
        self.server.stop(0.2)                                                # not answered: not known
        self.assertIsNone(self.links["a"].seen())

    def test_a_router_just_started_waits_for_an_instance_to_join_again(self):
        self.drop("b")
        self.server.stop(0.2)
        self.serve()                                                         # (knows no one yet)
        threading.Timer(0.5, lambda: self.links.__setitem__("b", self.link("b"))).start()
        self.assertEqual(self.links["a"].call("id-b", "send", {"n": 4})["by"], "b")

    def test_the_router_restarted_the_links_join_again_and_a_call_in_flight_is_refused_plainly(self):
        result = {}

        def slow():
            t = time.monotonic()
            try:
                result["got"] = self.links["a"].call("id-b", "slow", {"s": 3})
            except rpc.Error as exc:
                result["error"] = exc
            result["took"] = time.monotonic() - t
        th = threading.Thread(target=slow)
        th.start()
        self.assertTrue(until(lambda: any(s[2] == "slow" for s in self.seen)))
        previous = {name: link.client for name, link in self.links.items()}
        self.server.stop(0.2)                                                # the router restarts
        th.join(10)
        self.assertIsInstance(result.get("error"), rpc.Unavailable, result)
        self.assertLess(result["took"], 2.5)                                 # not left hanging for the 3 s
        self.assertIn("whether it was done is not known", str(result["error"]))
        self.serve()
        # An old client can still report connected until its reader handles EOF.
        self.assertTrue(until(lambda: all(link.client is not previous[name] and link.connected
                                         for name, link in self.links.items())), "not joined again")
        self.assertEqual(self.links["a"].call("id-b", "send", {"n": 2})["by"], "b")
        self.assertEqual([s for s in self.seen if s[2] == "slow"], [("b", "id-a", "slow", {"s": 3})])

    def test_a_call_while_the_router_is_away_waits_for_it_then_refused_plainly(self):
        self.server.stop(0.2)
        self.assertTrue(until(lambda: not self.links["a"].connected))
        t = time.monotonic()
        with self.assertRaisesRegex(rpc.Unavailable, "router is not reachable"):
            self.links["a"].call("id-b", "send")
        self.assertGreaterEqual(time.monotonic() - t, GRACE - 0.1)
        threading.Timer(0.3, self.serve).start()
        got = self.links["a"].call("id-b", "send", {"n": 3})                 # the router back within the grace
        self.assertEqual(got["by"], "b")


class StatusWhileTheServerIsAwayTest(unittest.TestCase):
    """A read of which instances are up (asked at every read of the home) while the router's socket is not there at
    all -- a full client whose link to the server is down -- answers within router_link.ABSENT, not the grace; one
    whose socket is there but does not answer still waits the grace (the router restarting in its place)."""

    def test_an_absent_router_is_not_waited_for_a_silent_one_is(self):
        tmp = tempfile.TemporaryDirectory(prefix="gx-rs-")
        self.addCleanup(tmp.cleanup)
        sock = os.path.join(tmp.name, "router.sock")
        server = rpc.serve(sock, router.interface(), router.Router(grace=6.0), name="router-status-test")
        link = router_link.RouterLink(sock, "id-a", "a", "/h/a", lambda *a: {}, grace=6.0, said=lambda t: None).start()
        self.addCleanup(link.close)
        self.assertTrue(until(lambda: link.connected), "not joined")
        server.stop(0.2)                                                    # (its socket taken away with it)
        self.assertTrue(until(lambda: not link.connected))
        t = time.monotonic()
        self.assertEqual(link.up(), {})
        self.assertLess(time.monotonic() - t, router_link.ABSENT + 0.5)    # (the grace would be 6 s)
        with open(sock, "w"):                                               # a file there that answers nothing
            pass
        link._since = time.monotonic()                                      # (as if it went now)
        t = time.monotonic()
        self.assertEqual(link.up(), {})
        self.assertGreaterEqual(time.monotonic() - t, 6.0 - 0.2)


class ReplicaLaunchTest(unittest.TestCase):
    """Launches between the server's own client and a full client running over a replica made for another client,
    such as a standby's copy: the server-side link binds the connection for the copy it carries, whose id is not the
    id of the instance that joins over it. The router checks the copy's scope in the server's copies.json."""

    COPY = "c0" * 16                # the replica the server-side link carries
    OTHER = "d1" * 16               # another configured replica

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gx-rl-")
        self.addCleanup(self.tmp.cleanup)
        self.folder = self.tmp.name
        self.sock = os.path.join(self.folder, "router.sock")
        self.list_copies({self.COPY: {"scope": "whole"}, self.OTHER: {"scope": "whole"}})
        self.router = router.Router(grace=GRACE, folder=self.folder)
        self.server = rpc.serve(self.sock, router.interface(), self.router, name="router-replica-test")
        self.addCleanup(self.server.stop, 0.5)
        connect = bound_socket.connect
        over = {"id-vm": self.COPY}                     # instance -> the replica its connection comes through

        def opened(path, instance, *, local=False):
            copy = over.get(instance)
            return connect(path, copy) if copy else connect(path, instance, local=local)
        patcher = mock.patch.object(router_link.bound_socket, "connect", opened)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.seen = []
        self.links = {name: self.link(name) for name in ("a", "vm")}
        for link in self.links.values():
            self.addCleanup(link.close)
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())), "not joined")

    def list_copies(self, copies):
        with open(os.path.join(self.folder, "copies.json"), "w", encoding="utf-8") as fh:
            json.dump({"copies": copies}, fh)

    def link(self, name):
        def serve(frm, op, args):
            self.seen.append((name, frm, op))
            return {"by": name}
        return router_link.RouterLink(self.sock, f"id-{name}", name, f"/h/{name}", serve, grace=GRACE,
                                      said=lambda text: None).start()

    def launch(self, frm, to, group="g", alone=False, op="agents.create"):
        key = "group" if op in ("apps.start", "machines.listing") else "gatherer"
        return self.links[frm].call(f"id-{to}", "platform", {"op": op, "args": {key: group, "alone": alone}})

    def assertForbidden(self, frm, to, **kw):
        with self.assertRaises(rpc.Error) as denied:
            self.launch(frm, to, **kw)
        self.assertEqual(denied.exception.kind, "launch_forbidden", denied.exception)

    def join_over(self, copy, instance):
        """`join` as `instance` on a connection the server-side link bound for `copy` -> the router's answer."""
        with rpc.Client(self.sock, interface=router.interface(), version="1.1", timeout=5, reconnect=False,
                        name="router-replica-join", open_connection=lambda path, wait: self._bound(path, copy)) as c:
            return c.call("join", {"instance": instance, "name": instance, "home": "/h/x"}, timeout=5)

    def _bound(self, path, copy):
        with tempfile.TemporaryDirectory(prefix=bound_socket.PREFIX, dir="/tmp") as folder:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(os.path.join(folder, bound_socket._mark(copy, False)))
            sock.connect(path)
        return sock

    def test_a_full_client_over_a_replica_launches_both_ways(self):
        for op in ("agents.create", "agents.stageImages", "apps.open", "apps.start", "machines.listing"):
            with self.subTest(op=op):
                self.assertEqual(self.launch("a", "vm", op=op), {"by": "vm"})
                self.assertEqual(self.launch("vm", "a", op=op), {"by": "a"})
        self.assertEqual(len(self.seen), 10)

    def test_the_replicas_groups_bound_the_full_client_over_it(self):
        self.list_copies({self.COPY: {"scope": {"groups": ["g"]}}})
        self.assertEqual(self.launch("a", "vm", group="g"), {"by": "vm"})
        self.assertEqual(self.launch("vm", "a", group="g"), {"by": "a"})
        self.assertForbidden("a", "vm", group="h")
        self.assertForbidden("vm", "a", group="h")
        self.assertForbidden("a", "vm", group="g", alone=True)
        self.list_copies({self.COPY: {"name": "no scope said"}})
        self.assertForbidden("a", "vm", group="g")
        self.assertEqual([s[0] for s in self.seen], ["vm", "a"])

    def test_the_replicas_groups_bound_a_browse_of_its_folders(self):
        """(router 1.4) Browse… of another instance's folders is bounded as a launch in the start's group: a group the
        replica does not hold, none said, or on its own over a replica of some groups, refused before either side
        lists anything."""
        self.list_copies({self.COPY: {"scope": {"groups": ["g"]}}})
        self.assertEqual(self.launch("a", "vm", group="g", op="machines.listing"), {"by": "vm"})
        self.assertEqual(self.launch("vm", "a", group="g", op="machines.listing"), {"by": "a"})
        for frm, to, kw in (("a", "vm", {"group": "h"}), ("vm", "a", {"group": "h"}), ("a", "vm", {"alone": True}),
                            ("a", "vm", {"group": ""})):
            with self.subTest(frm=frm, **kw):
                self.assertForbidden(frm, to, op="machines.listing", **kw)
        self.assertEqual([s[0] for s in self.seen], ["vm", "a"])

    def deliver(self, frm, to, group="g", alone=False):
        return self.links[frm].call(f"id-{to}", "deliver", {"actor": "x", "agent": "y", "ref": "y", "with": [],
                                                            "group": group, "alone": alone, "text": "hi"})

    def test_an_agents_message_is_bounded_by_the_replicas_groups_as_a_launch(self):
        """(router 1.3) `deliver`: its group -- the receiving agent's -- held by both ends' replicas, as a launch's; a
        message naming no group, or (an agent on its own's) `alone` to a client of some groups, refused; a replica no
        longer listed sends nothing."""
        self.list_copies({self.COPY: {"scope": {"groups": ["g"]}}})
        self.assertEqual(self.deliver("a", "vm"), {"by": "vm"})
        self.assertEqual(self.deliver("vm", "a"), {"by": "a"})
        for frm, to, kw in (("a", "vm", {"group": "h"}), ("vm", "a", {"group": "h"}), ("a", "vm", {"alone": True}),
                            ("vm", "a", {"group": ""})):
            with self.subTest(frm=frm, **kw), self.assertRaises(rpc.Error) as denied:
                self.deliver(frm, to, **kw)
            self.assertEqual(denied.exception.kind, "launch_forbidden", denied.exception)
        self.list_copies({self.OTHER: {"scope": "whole"}})
        with self.assertRaises(rpc.Error) as denied:
            self.deliver("vm", "a")
        self.assertEqual(denied.exception.kind, "launch_forbidden")
        self.assertEqual([s[0] for s in self.seen], ["vm", "a"])

    def test_a_replica_no_longer_listed_cannot_launch(self):
        self.list_copies({self.OTHER: {"scope": "whole"}})
        self.assertForbidden("a", "vm")
        self.assertForbidden("vm", "a")
        self.assertEqual(self.seen, [])

    def kept(self):
        """The router's record of how each instance joined (server.py's BINDINGS)."""
        with open(os.path.join(self.folder, router.BINDINGS), encoding="utf-8") as fh:
            return json.load(fh)

    def restart_router(self, drop=("vm",)):
        """The server out for a while, its router with it: `drop`'s links lost with no word to the router (no `leave`,
        not joining again), then a new router on the same folder."""
        for name in drop:
            self.links[name].stopping.set()
            self.links[name].client.close()
        self.server.stop(0.5)
        self.router = router.Router(grace=GRACE, folder=self.folder)
        self.server = rpc.serve(self.sock, router.interface(), self.router, name="router-replica-test-again")
        self.addCleanup(self.server.stop, 0.5)

    def test_after_the_routers_restart_another_replica_cannot_take_a_joined_instances_id(self):
        """How each instance joined outlives the router (server.py's BOUND): after a restart, a connection over another
        listed replica naming the full client's id is refused before the client is back; the client, over its own
        replica, joins again and launches both ways."""
        self.restart_router()
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.OTHER, "id-vm")
        self.links["vm"] = self.link("vm")                           # (over COPY, as before: setUp's `over`)
        self.addCleanup(self.links["vm"].close)
        self.assertTrue(until(lambda: self.links["vm"].connected and self.links["a"].connected), "not joined again")
        self.assertEqual(self.launch("a", "vm"), {"by": "vm"})
        self.assertEqual(self.launch("vm", "a"), {"by": "a"})

    def test_a_kept_binding_to_a_replica_no_longer_listed_holds_nothing(self):
        """The client's replica taken off the server's copies.json (the client removed, its copy made again): what
        the router kept of it binds nothing, and the id joins over its new replica."""
        self.restart_router()
        self.list_copies({self.OTHER: {"scope": "whole"}})
        self.assertEqual(self.join_over(self.OTHER, "id-vm")["instance"], "id-vm")
        self.assertEqual(self.kept()["id-vm"],
                         bound_socket._mark(self.OTHER, False))

    def test_a_client_that_left_may_join_again_another_way_one_cut_off_may_not(self):
        """A clean stop (`leave`: its agent service stopping, as `lighthouse client stop` or an update stops it) lets
        the binding go, in the router and in its record: started again over another replica, it joins. One whose
        connection only ended -- an outage -- keeps it, while the router runs and after it restarts."""
        self.links["vm"].stopping.set()
        self.links["vm"].client.close()                              # (an outage: no word to the router)
        self.assertTrue(until(lambda: self.router.joined["id-vm"].gone is not None), "not seen gone")
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.OTHER, "id-vm")
        self.restart_router(drop=())
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.OTHER, "id-vm")
        with rpc.Client(self.sock, interface=router.interface(), version="1.1", timeout=5, reconnect=False,
                        name="router-replica-leave", open_connection=lambda path, wait: self._bound(path, self.COPY)) as c:
            c.call("join", {"instance": "id-vm", "name": "vm", "home": "/h/vm"}, timeout=5)   # (back, its own way)
            c.call("leave", {}, timeout=5)                                                  # (then stopped cleanly)
        self.assertNotIn("id-vm", self.kept())
        self.assertEqual(self.join_over(self.OTHER, "id-vm")["instance"], "id-vm")        # another way: joined
        self.restart_router(drop=())
        self.assertEqual(self.kept()["id-vm"],
                         bound_socket._mark(self.OTHER, False))      # (kept as it joined now)

    def test_an_unreadable_record_trusts_none_and_each_binds_again_as_it_joins(self):
        with open(os.path.join(self.folder, router.BINDINGS), "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(router.Router(grace=GRACE, folder=self.folder).bindings, {})

    def test_the_servers_own_client_listed_as_a_replica_cannot_launch(self):
        self.list_copies({self.COPY: {"scope": "whole"}, "id-a": {"scope": "whole"}})
        self.assertForbidden("a", "vm")
        self.assertForbidden("vm", "a")

    def test_a_replica_connection_cannot_take_another_instances_id(self):
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.COPY, "id-a")            # the server's own client's id
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.OTHER, "id-vm")          # the same full client's id, over another replica
        self.assertTrue(self.links["a"].connected and self.links["vm"].connected)
        self.assertEqual(self.launch("a", "vm"), {"by": "vm"})

    def test_the_full_client_joins_again_over_its_replica_and_launches(self):
        before = self.links["vm"].client
        before.close()
        self.assertTrue(until(lambda: self.links["vm"].client is not before and self.links["vm"].connected),
                        "not joined again")
        self.assertEqual(self.launch("a", "vm"), {"by": "vm"})

    def drop(self, name):
        """`name`'s link lost as in an outage (its server not reached): its connection ends with no word to the router
        (no `leave`), and it does not join again."""
        link = self.links[name]
        link.stopping.set()
        link.client.close()

    def test_after_an_outage_the_full_client_joins_again_over_its_own_replica_alone(self):
        """The full client's link gone past the router's grace -- an outage -- then back: over the replica it joined
        over it joins again and launches both ways; as that instance over another replica, while it is away, it is
        refused (the router keeps how it joined: server.py's `launch_binding`)."""
        self.drop("vm")
        self.assertTrue(until(lambda: self.router.joined["id-vm"].gone is not None), "not seen gone")
        time.sleep(GRACE + 0.3)                                     # past the grace: down, not joining again
        with self.assertRaises(rpc.Error):
            self.launch("a", "vm")
        with self.assertRaisesRegex(rpc.Refused, "already has an authenticated server connection"):
            self.join_over(self.OTHER, "id-vm")
        self.links["vm"] = self.link("vm")                           # (over COPY, as before: setUp's `over`)
        self.addCleanup(self.links["vm"].close)
        self.assertTrue(until(lambda: self.links["vm"].connected), "not joined again")
        self.assertEqual(self.launch("a", "vm"), {"by": "vm"})
        self.assertEqual(self.launch("vm", "a"), {"by": "a"})

    def test_after_the_routers_own_restart_the_full_client_joins_again_over_its_replica(self):
        """The server stopped and started again, its router with it (what the router kept of how each joined is gone
        with it): the full client joins the new router over its replica and launches both ways."""
        self.server.stop(0.5)
        self.router = router.Router(grace=GRACE, folder=self.folder)
        self.server = rpc.serve(self.sock, router.interface(), self.router, name="router-replica-test-again")
        self.addCleanup(self.server.stop, 0.5)
        self.assertTrue(until(lambda: all(l.connected for l in self.links.values())
                              and set(self.router.joined) >= {"id-a", "id-vm"}), "not joined again")
        self.assertEqual(self.launch("a", "vm"), {"by": "vm"})
        self.assertEqual(self.launch("vm", "a"), {"by": "a"})

if __name__ == "__main__":
    unittest.main()
