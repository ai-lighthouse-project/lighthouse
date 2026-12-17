"""Moved to lighthouse_interface.capabilities (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.capabilities is lighthouse_interface.capabilities`), so
that `lighthouse_app.capabilities`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import capabilities as _moved

sys.modules[__name__] = _moved
