"""Moved to lighthouse_interface.schedules (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.schedules is lighthouse_interface.schedules`), so
that `lighthouse_app.schedules`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import schedules as _moved

sys.modules[__name__] = _moved
