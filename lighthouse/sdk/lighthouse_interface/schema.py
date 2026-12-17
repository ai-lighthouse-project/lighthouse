"""`python -m lighthouse_interface.schema`: the definition (definition.py's `schema()`) as JSON on stdout, for what is
generated from it -- the panel kit's list of calls and its TypeScript declarations
(frontend/packages/kit/scripts/gen-kit.mjs). Each call's parameters keep the definition's order (`properties`, then
`required`), which a panel's positional arguments follow. `--system`: the system tier's instead (`system_schema()`), for
what is generated for Lighthouse's own apps alone."""

import json
import sys

from .definition import schema, system_schema


def main() -> None:
    json.dump(system_schema() if "--system" in sys.argv[1:] else schema(), sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
