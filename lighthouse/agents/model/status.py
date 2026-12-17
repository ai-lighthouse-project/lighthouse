"""An agent's status in the home's words (the page's, the Sidebar's, `lighthouse actors`'): what the home lists of each agent
(`status`), what coordination compares with, and the word for each of the reducer's statuses (StatusCode, WORDS)."""





RUNNING_SECONDS = 120          # (no longer decides anything; kept for the page's older copies)
RUNNING, IDLE, CLOSED, BACKGROUND, ASKING, ERROR = "running", "idle", "closed", "background", "asking", "error"


#: The page's word for each status of the reducer's (lighthouse/agents/knowledge/state/step.py): a session starting is at
#work, a turn : stopped (Esc, cut off) or a session that could not start is idle -- `stopped` says how.
WORDS = {"starting": RUNNING, "running": RUNNING, "background": BACKGROUND, "asking": ASKING, "idle": IDLE,
         "stopped": IDLE, "failed": IDLE, "error": ERROR, "closed": CLOSED}
