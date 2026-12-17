"""Beacon's backend (its app.toml says what it is for): each command run as the user picks it, given what it was picked
on -- its count in the top bar (status.set), a badge on the actor it was picked on (badges.set), what it was picked on
told its panels (panels.tell) for the browser tests to read."""

from lighthouse_app import connect
from lighthouse_interface.errors import NotFound

state = {"tidied": 0}


def setup(lighthouse):
    def tell(message, group=None):
        for inst in lighthouse.instances.list():
            if group is None or inst.get("gatherer") == group:
                lighthouse.at(inst).panels.tell(message)

    @lighthouse.commands.handle("tidy")
    def tidy(target):
        state["tidied"] += 1
        lighthouse.status.set("kept", text=f"tidied {state['tidied']}", tip=f"last on {target['point']}")
        tell({"command": "tidy", "target": target})
        return {"tidied": state["tidied"]}

    @lighthouse.commands.handle("note_actor")
    def note_actor(target):
        mine = [i for i in lighthouse.instances.list() if i.get("gatherer") == target["group"]]
        if not mine:
            raise NotFound(f"open Beacon in {target['group']} first")
        lighthouse.at(mine[0]).badges.set("noted", target["channel"], value="noted", tip="Beacon noted it")
        tell({"command": "note_actor", "target": target})
        return {"noted": target["channel"]}

    @lighthouse.commands.handle("note_task")
    def note_task(target):
        tell({"command": "note_task", "target": target}, target["group"])
        return {"noted": target["task"]}

    @lighthouse.commands.handle("count_tab")
    def count_tab(target):
        lighthouse.status.set("kept", text=f"tab: {len(target['actors'])} actors, {len(target['panels'])} panels")
        tell({"command": "count_tab", "target": target})
        return None

    @lighthouse.commands.handle("panel_info")
    def panel_info(target):
        lighthouse.at({"id": target["instance"], "gatherer": target["group"]}).panels.tell(
            {"command": "panel_info", "target": target})
        return None


if __name__ == "__main__":
    g = connect()
    setup(g)
    g.run()
