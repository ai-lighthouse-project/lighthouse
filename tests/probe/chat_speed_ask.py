"""chat_speed.py's question: what Claude Code's hook records of a question its turn waits on, put in the session's
channel with ag's own code -- a user's message (a turn under way) and `asked` -- or, with `settle`, the question
answered and the turn over (`ask_settled`, the agent's answer), so the session's next message goes into its terminal:

    python chat_speed_ask.py ask <group> <channel> <call>
    python chat_speed_ask.py settle <group> <channel> <call>

On the home LIGHTHOUSE_HOME names, with the checkout's ag on PYTHONPATH (chat_speed.py's environment)."""
import contextlib
import io
import json
import sys
import time

from lighthouse.agents.context.home.__main__ import main

how, group, channel, call = sys.argv[1:5]
now = time.time()
if how == "ask":
    question = {"question": "Which color?", "header": None, "multiSelect": False,
                "options": [{"label": "Red", "description": None}, {"label": "Blue", "description": None}]}
    events = [{"type": "user_message", "id": f"probe-ask:{call}",
               "payload": {"role": "user", "content": [{"type": "text", "text": f"ask me ({call})"}]},
               "text": f"ask me ({call})"},
              {"type": "asked", "id": f"asked:{call}", "payload": {"at": now, "call": call, "kind": "question",
                                                                   "questions": [question], "async": False,
                                                                   "turn": None}}]
else:
    events = [{"type": "ask_settled", "id": f"settled:{call}",
               "payload": {"at": now, "call": call, "how": "answered", "result": None}},
              {"type": "agent_message", "id": f"probe-said:{call}",
               "payload": {"role": "assistant", "content": [{"type": "text", "text": "Blue it is."}]},
               "text": "Blue it is."}]
out = io.StringIO()
with contextlib.redirect_stdout(out):
    code = main(["insert", group, "--properties", json.dumps({"channel": channel}), "--events", json.dumps(events)])
if code:
    sys.exit(f"chat_speed_ask: {out.getvalue().strip()}")
