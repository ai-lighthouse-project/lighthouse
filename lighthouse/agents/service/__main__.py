"""`python -m lighthouse.agents.service`: the agent service's process (process.py's `main`) -- the module path its
declaration names (process.py's `declared`), and so every supervisor's spec of it, before step 22.4a and after."""

import sys

from lighthouse.agents.service.process import main

sys.exit(main())
