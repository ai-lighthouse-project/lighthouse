"""Moved to lighthouse_interface.frames (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.frames is lighthouse_interface.frames`), so
that `lighthouse_app.frames`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import frames as _moved

sys.modules[__name__] = _moved
