"""Moved to lighthouse_interface.events (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.events is lighthouse_interface.events`), so
that `lighthouse_app.events`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import events as _moved

sys.modules[__name__] = _moved
