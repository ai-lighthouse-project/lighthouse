"""Moved to lighthouse_interface.manifest (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.manifest is lighthouse_interface.manifest`), so
that `lighthouse_app.manifest`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import manifest as _moved

sys.modules[__name__] = _moved
