"""Moved to lighthouse_interface.links (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.links is lighthouse_interface.links`), so
that `lighthouse_app.links`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import links as _moved

sys.modules[__name__] = _moved
