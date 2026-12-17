"""What the policy builds in the background, and when.

    builds.py   what gets built, and when: what a read starts (`start_due_work`, `rebuild_for_new_group`), and the
                worker's two jobs -- `build` (tasks, their summaries, a ranking of earlier ones) and `check` (does a
                user message start a new task?)
    jobs.py     running them: claiming a build (a session has one at a time), starting the worker, waiting for it, a
                build asked for from outside a read, and what a failed job leaves behind
"""
