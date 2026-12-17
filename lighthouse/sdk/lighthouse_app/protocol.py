"""Moved to lighthouse_interface.protocol (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.protocol is lighthouse_interface.protocol`), so
that `lighthouse_app.protocol`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import protocol as _moved

sys.modules[__name__] = _moved
