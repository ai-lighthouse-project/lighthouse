"""The context side (DESIGN.md, "Step 22"): the context service, one per home -- its declaration (service.py: a pool
of workers behind a front, through core/services), its operations (ops.py: lighthouse/agents/protocols/context.json's),
its jobs (jobs.py: the policies' and the context model's), its read log read back (history.py), its change feed
(feed.py) -- the context manager (manager.py) and the making of a group's (building.py: its policy, the context
model and the token counter, models/), the policies' contract (interface/) and the policies (policies/), the store
(store/: the context side's database), the context sources asked (sources/), and the context code's command line for
what still runs it as a process of its own (home/__main__.py: the runtime's build and model, the test harness's
insert). It reads the home's settings as every part does (lighthouse/agents/settings/), names no harness and imports
nothing of execution: the harnesses' hooks and plugins ask it over its interface alone, from
lighthouse/agents/execution/model_calls/ (reach.py, reach.ts: its generated clients; step 22.5a)."""
