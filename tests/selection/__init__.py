"""Which tests a change can affect (DESIGN.md, "Testing"): the map of Lighthouse's parts (parts.toml) -- each part's
source paths and the parts it depends on -- each test's parts, and the plan of a change: the parts it touches, every
part depending on them, the tests tagged with any. `python -m tests.selection` (from the repository) or
`python -m selection` (from tests/): plan, run, why, check, replay -- its --help says each."""
