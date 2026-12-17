"""What an agent asks of the others -- `lighthouse actors` (DESIGN.md, "One API, two kinds of caller"; "As built (22.4b)"):
agent_api.json's group "actors", each call its own, answered as its asker (callers.py's `asker`: an agent caller
itself; the platform, the agent `actor` names). The agent layer's coordination answers each (service/actors.py, its
reads listing.py and watches.py); what the platform keeps of the agents shown -- what it shows of each beside the agent
layer (its list's folders, opaque here: DESIGN.md, "Folders out"), which app started an agent of its own, where it puts a
new actor -- the application gives (model/ports.py's Application: `marks`, `app_agents`, `place`, `placed`), as it gives
which are saved.

    actors_list, actors_coordinators, actors_show, actors_who      what the asker reaches, read
    actors_send, actors_new                                        a message to an actor, a new actor started with one
    actors_apps                                                    the apps that start an agent of their own
    actors_reach, actors_find                                      whom it reaches, for the application's own answers
                                                                   to it (the list's folders; the platform's alone)

Each answer as `lighthouse actors` has always printed it: each actor of `list` and `show` given what the application shows
of it in the fields left to it (`marks`) and, one another agent started, whether the user touched it (`touched`), and
every actor shown that an app started named by its app (`labelled`),
where the platform once put them in on its way back.
"""

import contextlib
from typing import Any, Dict, Generator, List, Optional, Sequence, Set, cast

from lighthouse.agents.model.errors import Refused
from lighthouse.agents.organization.errors import CoordinationError
from lighthouse.agents.protocols.agent_api import (ActorMessaged, ActorShown, ActorStarted, ActorsListed, AppsOffered,
                                                CoordinatorsShown, Reach, WhoChanged)
from lighthouse.agents.service import callers, listing, messages as messaging
from lighthouse.agents.service.handlers.parts import AgentParts
from lighthouse.agents.service.handlers.today import today_errors


@contextlib.contextmanager
def _refused() -> Generator[None, None, None]:
    """today_errors, and coordination's other refusals with a reason to show (a ValueError: CoordinationError, a
    name's): Refused, the reason its text -- the words `lighthouse actors` prints."""
    try:
        with today_errors():
            yield
    except ValueError as exc:
        raise Refused(str(exc)) from exc


class ActorsCalls:
    parts: AgentParts

    def _coordination(self) -> Any:
        coordination = self.parts.coordination
        if coordination is None:
            raise Refused("this platform runs no coordination")
        return coordination

    # -- reads

    def actors_list(self, *, all: bool = False, actor: Optional[str] = None) -> ActorsListed:
        me = callers.asker(actor)
        with _refused():
            got = listing.listed(self._coordination(), me, bool(all))
            self._marked(got.get("gatherer") or "", got["actors"])
            return cast(ActorsListed, self._labelled(got))

    def actors_coordinators(self, *, actor: Optional[str] = None) -> CoordinatorsShown:
        me = callers.asker(actor)
        with _refused():
            return cast(CoordinatorsShown, self._labelled(listing.coordinators_of(self._coordination(), me)))

    def actors_show(self, ref: str, *, actor: Optional[str] = None) -> ActorShown:
        me = callers.asker(actor)
        with _refused():
            got = listing.show(self._coordination(), me, str(ref or ""))
            self._marked("", [got])
            return cast(ActorShown, self._labelled(got))

    def actors_who(self, path: str, *, actor: Optional[str] = None) -> WhoChanged:
        me = callers.asker(actor)
        with _refused():
            return cast(WhoChanged, self._labelled(listing.who(self._coordination(), me, str(path or ""))))

    # -- what an agent does to another

    def actors_send(self, ref: str, text: str, *, with_actors: Sequence[str] = (),
                    actor: Optional[str] = None) -> ActorMessaged:
        me = callers.asker(actor)
        with _refused():
            got = self._coordination().send(me, str(ref or ""), str(text or ""),
                                            [str(w) for w in with_actors or ()])
            return cast(ActorMessaged, self._labelled(got))

    def actors_new(self, text: str, *, cwd: Optional[str] = None, harness: Optional[str] = None,
                   model: Optional[str] = None, like: Optional[str] = None, name: Optional[str] = None,
                   place: Optional[str] = None, group: Optional[str] = None, app: Optional[str] = None,
                   subagent: bool = False, stay: bool = False, actor: Optional[str] = None) -> ActorStarted:
        """A new actor (agent_api.json's `actors_new`): where it goes the application's to say (its `place`: the group
        it starts in, and what it does with it once started -- refused, nothing started, for one the asker may not
        name), then started (coordination's `new`): made, put there (`placed`) before its first message -- which
        launches it, with what the application gives it then (a subagent's executor: DESIGN.md "Step 26") -- its
        answer's actor given what the application shows of it; `placed` refused (a folder deleted meanwhile), it is
        started all the same, at its group's top, the answer's `unfiled` saying why (ActorStarted's `extra`). `subagent`: one of the asker's own, the application told
        so (`place`'s `subagent`); where its answer says it made the asker the coordinator agent of the subagent's folder
        (`lead`: {folder}), the answer's `lead` tells the asker what that means (messages.py's `lead`). `stay`: a
        subagent that stays open once it has answered (else the agent service closes it then: coordination's
        `subagents_due`)."""
        me = callers.asker(actor)
        coordination = self._coordination()
        application = coordination.application
        place = str(place or "") or None
        group = str(group or "") or None
        with _refused():
            where = application.place(me, place, group, subagent=True) if subagent else \
                application.place(me, place, group)        # (named only where it is one: as an application of before)
            if where is None and place:
                raise Refused(f"no platform answers to put it in {place}: start it without --folder, or again once "
                              "the platform runs")
            into = where["group"] if where is not None else group
            then = where.get("then") if where is not None else None
            if app and not subagent and not place:
                then = None      # (DESIGN.md 44.8) an app's own agent: filed in App agents as the platform starts it

            unfiled: List[str] = []

            def placed(agent: str) -> Optional[Dict[str, Any]]:
                """(made, before its first message: outside any change of the list) -- refused, or failing, it is sent
                its first message all the same, unfiled, the refusal said in the answer (`unfiled`): never a new actor
                left unstarted for where it was to go"""
                try:
                    return application.placed(me, agent, str(into or ""), then)
                except Exception as exc:  # noqa: BLE001 - whatever stopped its filing: said, the start goes on
                    unfiled.append(str(exc) or type(exc).__name__)
                    return None

            got: Dict[str, Any] = coordination.new(me, str(text or ""), cwd or None, harness or None, model or None,
                                                   like or None, name or None, group=into,
                                                   **({"subagent": True, "stay": bool(stay)} if subagent else {}),
                                                   **({"placed": placed} if then is not None else {}),
                                                   **({str(app): True} if app else {}))
            if unfiled:                                  # (started, at its group's top)
                got = {**got, "unfiled": messaging.unfiled(unfiled[0])}
            lead = where.get("lead") if where is not None and subagent else None
            if isinstance(lead, dict):                   # the asker made the coordinator agent of its folder
                got = {**got, "lead": messaging.lead(str(cast(Dict[str, Any], lead).get("folder") or ""))}
            return cast(ActorStarted, self._labelled(got))

    def actors_apps(self, *, actor: Optional[str] = None) -> AppsOffered:
        callers.asker(actor)
        with _refused():
            return cast(AppsOffered, self._labelled(self._coordination().apps_offering()))

    # -- the watches

    # -- for the application's own answers (the list's folders)

    def actors_reach(self, *, actor: Optional[str] = None) -> Reach:
        me = callers.asker(actor)
        with _refused():
            return cast(Reach, listing.reach_of(self._coordination(), me))

    def actors_find(self, ref: str, *, ownable: bool = False, shown: bool = False,
                    actor: Optional[str] = None) -> ActorShown:
        me = callers.asker(actor)
        with _refused():
            got = listing.find(self._coordination(), me, str(ref or ""), bool(ownable), bool(shown))
            if shown:                              # (10.35: as `lighthouse actors when` shows it, an app's agent named)
                got["shown"] = self._labelled(got["shown"])
            return cast(ActorShown, got)

    # -- what the application keeps of the agents shown

    def _marked(self, group: str, views: List[Dict[str, Any]]) -> None:
        """Each view of `views` given what the application shows of its agent (its `marks`, of each group once) in the
        fields the agent layer left it (listing.py's `as_shown`: None there) -- and, one another agent started (its
        `started_by`), whether the user touched it (`touched`: the application's, of each group once -- what the agent
        service never closes as a subagent that has answered, and its starter leaves open; left out where the
        application did not answer) -- its agent found by its id, or the one it was started under (the platform's
        table's) -- as `list` and `show` give it."""
        kept: Dict[str, Dict[str, Dict[str, Any]]] = {}
        touched: Dict[str, Optional[Set[str]]] = {}
        started: Optional[Dict[str, Optional[str]]] = None
        for v in views:
            left = [k for k in v if k in listing.LEFT_TO_APPLICATION]
            if not left and not v.get("started_by"):
                continue
            if started is None:
                started = {r.agent.id: r.agent.started_as for r in self.parts.execution.list()} \
                    if self.parts.sessions is not None else {}
            g = v.get("group") or group
            first = started.get(v["id"])
            if left:
                if g not in kept:
                    kept[g] = self._coordination().application.marks(g)
                marks = kept[g]
                mark = marks.get(v["id"]) if v["id"] in marks else \
                    marks.get(first) if first and first in marks else None
                for k in left:
                    v[k] = (mark or {}).get(k)
            if v.get("started_by"):
                if g not in touched:
                    try:
                        touched[g] = set(self._coordination().application.touched(g) or ())
                    except Exception:  # noqa: BLE001 - not answered: not said
                        touched[g] = None
                users = touched[g]
                if users is not None:
                    v["touched"] = v["id"] in users or bool(first and first in users)

    def _labelled(self, got: Any) -> Any:
        """`lighthouse actors`' answer with each agent an app started named by its app (the application's `app_agents`):
        an actor's view -- its `id`, `channel` and `gatherer_agent` -- given `app`: {name, label}, and `<app>: true`,
        its older form. In place, wherever an actor's view is in it (its actors, the coordinator agents over and under,
        a send's or a watch's target, ...)."""
        rows = self._coordination().application.app_agents()
        if not rows:
            return got

        def visit(v: Any) -> None:
            if isinstance(v, dict):
                view = cast(Dict[str, Any], v)
                if "gatherer_agent" in view and "channel" in view:
                    made = rows.get(str(view.get("id") or view.get("channel"))) or \
                        rows.get(str(view.get("started_as") or ""))
                    if made is not None and made["name"] not in view:
                        view[made["name"]] = True
                        view["app"] = {"name": made["name"], "label": made["label"]}
                for x in list(view.values()):
                    visit(x)
            elif isinstance(v, list):
                for x in cast(List[Any], v):
                    visit(x)
        visit(got)
        return got


__all__ = ["ActorsCalls", "CoordinationError"]
