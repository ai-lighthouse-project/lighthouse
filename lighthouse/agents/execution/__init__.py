"""Execution: the part of the agent layer that runs agents (DESIGN.md, "Step 22: the agent layer by its parts").

    runtime/       the agents it runs: the registry and its runners, the drivers (a terminal the supervisor holds,
                   headless), launching, the dialogs answered, delivery, the sessions' claims, the edit guard, saves
    harnesses/     claude codex agy pi opencode stub: each harness's facts, launch, adaptor, hook or plugin, files
    model_calls/   the path every model call takes: the relay and what starts it, the hook base that records a call,
                   a turn's context read, the adaptor contract, provider counting (step 22.5a)

(runtime/ and harnesses/ were lighthouse/agents/runtime/ and lighthouse/agents/harnesses/ until step 22.5b.) Execution
imports of the agent layer only the model, the contracts (protocols/), the settings (settings/), the shared modules and
itself: context management (lighthouse/agents/context/) is asked over its interface alone, and imports nothing of
execution.
"""
