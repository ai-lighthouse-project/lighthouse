"""Moved to lighthouse_interface.definition (lighthouse/sdk/), the contract the platform and this
library share. Re-exported here, the same module (`lighthouse_app.definition is lighthouse_interface.definition`), so
that `lighthouse_app.definition`, as apps written before the move import it, keeps working."""

import sys

from lighthouse_interface import definition as _moved

sys.modules[__name__] = _moved
