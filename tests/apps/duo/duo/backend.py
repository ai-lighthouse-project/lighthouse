"""The test app Duo's backend (app.toml): a plain program, run as its manifest says (`python -m duo.backend`) -- an
instance per folder, titled by its folder's name. Its agents are the platform's to make, as the manifest's [[agents]]
say: nothing of them here."""
from lighthouse_app import connect


def setup(lighthouse):
    """Duo's handlers, registered on `lighthouse`."""

    @lighthouse.instances.on_open
    def opened(here, args):
        name = (here.instance.folder or "").rstrip("/").rsplit("/", 1)[-1]
        return {"title": name or "Duo"}


if __name__ == "__main__":
    lighthouse = connect()
    setup(lighthouse)
    lighthouse.run()
