"""Moved to lighthouse_interface.errors (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.errors is lighthouse_interface.errors`), so
that `lighthouse_app.errors`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import errors as _moved

sys.modules[__name__] = _moved
