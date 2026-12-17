"""A very long session, made up, for measuring what Chat's view of it costs (chat_long_speed.py): the test home of
lighthouse/testing/home.py (its two recorded actors, for ag's schema, event types and properties), and beside
them in its group one Claude Code session of `events` events -- turns of the user's message (a system reminder before
some), the model's calls (each logged in the read log, its answer's records after it), thinking, what it says, and its
tool calls with their outputs: files read (their numbered lines), shell commands and what they print, edits, searches,
files written, each read, edit and write as ag's hook found it on disk (`file_touched`). Its turns are long and short as
a working session's are: `per_turn` events each, about. Run by hand, not by the suite (tests/test_chat_long.py builds a
small one with it):

    python tests/probe/long_session.py HOME [--events 100000] [--per-turn 150] [--seed 0]

HOME must not exist yet. Seconds per hundred thousand events; about a kilobyte an event. tests/probe/big_home.py (the
home's reads) makes a home of many actors whose events are copies of the recorded ones; this one
makes one session whose calls are each its own."""

import argparse
import json
import os
import random
import sqlite3

import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # tests/: its helpers
from joined import joined  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [ROOT, os.path.join(ROOT, "lighthouse", "sdk")]

GROUP = "g"
CHANNEL = "0c4a1b2c-long-4e5f-8a9b-5e551011aaaa"
CWD = "/w/long"
WORDS = ("the parser reads each line of the file and keeps what it found so far before the next one comes in a test "
         "checks that the change holds when the input is empty or very long and the old code path is gone now").split()
FILES = [f"{CWD}/src/{d}/{n}.py" for d in ("core", "views", "api", "store") for n in ("main", "util", "model", "io",
                                                                                         "parse", "rules")]


def _stamp(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def _words(rnd: random.Random, n: int) -> str:
    return " ".join(rnd.choice(WORDS) for _ in range(n))


def _lines(rnd: random.Random, n: int) -> List[str]:
    return [("    " * rnd.randint(0, 3)) + _words(rnd, rnd.randint(3, 10)) for _ in range(n)]


class Session:
    """Rows of one Claude Code session, appended to ag's events (and its read log) at row `row` on."""

    def __init__(self, conn: sqlite3.Connection, rnd: random.Random, start: float):
        self.conn, self.rnd, self.at = conn, rnd, start
        self.types = {name: tid for tid, name in conn.execute("SELECT event_type_id, name FROM event_types")}
        self.row = conn.execute("SELECT max(row_id) FROM events").fetchone()[0] or 0
        self.read = conn.execute("SELECT coalesce(max(read_id), 0) FROM _reads").fetchone()[0]
        self.rows: list = []
        self.reads: list = []
        self.n = 0                                    # events of the conversation made
        self.ids = 0
        self.files: Dict[str, List[str]] = {}         # each file's lines, as the session has seen them

    def put(self, name: str, payload: dict, text: Optional[str] = None, kind: Optional[str] = None,
            words: Optional[str] = None, call: Optional[str] = None, read: Optional[int] = None,
            answer: Optional[str] = None, eid: Optional[str] = None) -> None:
        self.row += 1
        self.ids += 1
        self.at += self.rnd.uniform(0.05, 4.0)
        raw = json.dumps(payload)
        self.rows.append((self.row, _stamp(self.at), eid or f"{name}:{self.ids}", self.types[name], raw,
                          max(1, len(raw) // 4), text, CHANNEL, CWD, kind, words, call, read, answer))
        if name not in ("model_call", "reply_part", "reply_end", "file_touched"):
            self.n += 1
        if len(self.rows) >= 5000:
            self.flush()

    def flush(self) -> None:
        self.conn.executemany(
            "INSERT INTO events (row_id, inserted_at, event_id, event_type_id, payload_json, tokens, text, p_channel, "
            "p_cwd, p_kind, p_words, p_call_id, p_read_id, p_answer_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            self.rows)
        self.conn.executemany(
            "INSERT INTO _reads (read_id, read_at, row_id, manager, est_tokens, real_tokens, limit_tokens, sent_tokens, "
            "p_channel, p_cwd) VALUES (?, ?, ?, 'proactive_context_manager', ?, ?, 200000, ?, ?, ?)", self.reads)
        self.rows.clear()
        self.reads.clear()

    def model_call(self) -> str:
        """A call of the model: logged in the read log, its record stored; its answer's id."""
        self.read += 1
        tokens = self.rnd.randint(20000, 180000)
        self.reads.append((self.read, _stamp(self.at), self.row, tokens, tokens, tokens, CHANNEL, CWD))
        self.put("model_call", {"harness": "claude", "kind": "turn", "version": "2.1.314"}, read=self.read)
        return f"answer:{self.read}"

    def answered(self, answer: str) -> None:
        self.put("reply_part", {"payload": {"text": "…"}, "text": "…", "type": "agent_message"}, answer=answer,
                 eid=answer + ":0")
        self.put("reply_end", {"stop": "end_turn"}, answer=answer, eid=answer + ":end")

    def said(self, text: str) -> None:
        self.put("agent_message", {"content": [{"text": text, "type": "text"}], "role": "assistant"}, text, "agent")

    def thought(self) -> None:
        r = self.rnd
        block = {"signature": "CAQSkAoKEAgTGAI4" * r.randint(4, 40), "thinking": _words(r, r.randint(0, 120)),
                 "type": "thinking"}
        self.put("agent_reasoning", {"content": [block], "role": "assistant"}, block["thinking"] or None, "reasoning")

    def touched(self, call: str, path: str, how: str, detail: dict) -> None:
        self.put("file_touched", {"call": call, "path": path, "how": how, "checked": True, "named": True,
                                  "detail": detail}, call=call, eid=f"file_touched:{call}:{how}:{path}")   # (ag's hook's id)

    def tool(self) -> None:
        """One tool call and its output: a file read, a command, an edit, a search, a file written, the to-dos."""
        r = self.rnd
        call = f"toolu_{self.ids:08d}{r.getrandbits(40):010x}"
        what = r.choices(("Read", "Bash", "Edit", "Grep", "Write", "TodoWrite"), (35, 30, 15, 10, 5, 5))[0]
        path = r.choice(FILES)
        lines = self.files.setdefault(path, _lines(r, r.randint(80, 600)))
        if what == "Read":
            start = r.randint(1, max(1, len(lines) - 20))
            shown = lines[start - 1:start - 1 + r.randint(20, 250)]
            inp = {"file_path": path, "offset": start, "limit": len(shown)}
            out = "\n".join(f"{start + i}\t{t}" for i, t in enumerate(shown))
            self.put("tool_call", {"content": [{"id": call, "input": inp, "name": what, "type": "tool_use"}],
                                   "role": "assistant"}, f"Read({json.dumps(inp)})", "tool_call", call=call)
            self.put("tool_output", {"content": [{"content": out, "tool_use_id": call, "type": "tool_result"}],
                                     "role": "user"}, out, "tool_result", call=call)
            self.touched(call, path, "read", {"lines": [[start, shown]]})
            return
        if what == "Bash":
            cmd = r.choice(("python -m unittest discover -s tests", "git status --short", "git diff --stat",
                            f"grep -rn '{r.choice(WORDS)}' src | head -40", "ls -la src/core", "pnpm test"))
            inp = {"command": f"cd {CWD} && {cmd}", "description": _words(r, 5)}
            out = "\n".join(_lines(r, r.randint(0, 80)))
        elif what == "Edit":
            at = r.randint(0, len(lines) - 3)
            old, new = lines[at:at + 2], _lines(r, r.randint(1, 4))
            lines[at:at + 2] = new
            inp = {"file_path": path, "old_string": "\n".join(old), "new_string": "\n".join(new)}
            out = f"The file {path} has been updated successfully."
        elif what == "Grep":
            inp = {"pattern": r.choice(WORDS), "path": f"{CWD}/src", "output_mode": "content", "-n": True}
            out = "\n".join(f"{r.choice(FILES)}:{r.randint(1, 400)}:{_words(r, 6)}" for _ in range(r.randint(0, 30)))
        elif what == "Write":
            path = f"{CWD}/notes/{r.randint(1, 60)}.md"
            body = _lines(r, r.randint(5, 80))
            self.files[path] = body
            inp = {"file_path": path, "content": "\n".join(body)}
            out = f"File created successfully at: {path}"
        else:
            inp = {"todos": [{"content": _words(r, 6), "status": r.choice(("pending", "completed")),
                              "activeForm": _words(r, 4)} for _ in range(r.randint(2, 8))]}
            out = "Todos have been modified successfully."
        self.put("tool_call", {"content": [{"id": call, "input": inp, "name": what, "type": "tool_use"}],
                               "role": "assistant"}, f"{what}({json.dumps(inp)[:200]})", "tool_call", call=call)
        self.put("tool_output", {"content": [{"content": out, "tool_use_id": call, "type": "tool_result"}],
                                 "role": "user"}, out, "tool_result", call=call)
        if what == "Edit":
            self.touched(call, path, "modified", {"hunks": [{"at": at + 1, "old": old, "new": new,
                                                             "above": lines[max(0, at - 2):at], "below": []}]})
        elif what == "Write":
            self.touched(call, path, "created", {"lines": self.files[path]})

    def turn(self, per_turn: int) -> None:
        """A turn: maybe a reminder, the user's message, the model's calls (thinking, a word, a tool call each), its
        answer last."""
        r = self.rnd
        if r.random() < 0.3:
            text = "<system-reminder>\n" + _words(r, r.randint(10, 80)) + "\n</system-reminder>"
            self.put("context", {"content": [{"text": text, "type": "text"}], "role": "user"}, text, "environment")
        words = _words(r, r.randint(4, 60) if r.random() < 0.9 else r.randint(200, 900))
        self.put("user_message", {"content": [{"text": words, "type": "text"}], "role": "user"}, words, "user", words)
        steps = max(1, int(r.expovariate(1 / max(1.0, per_turn / 3.4))))
        for _ in range(steps):
            answer = self.model_call()
            if r.random() < 0.4:
                self.thought()
            if r.random() < 0.25:
                self.said(_words(r, r.randint(5, 40)))
            self.tool()
            self.answered(answer)
        answer = self.model_call()
        self.said("\n".join(_lines(r, r.randint(1, 20))))
        self.answered(answer)


def build(home: str, events: int = 100_000, per_turn: int = 150, seed: int = 0, say=print) -> dict:
    """The home (module doc), made at `home` -- Lighthouse's, the context side's too (step 21) -- its paths pointed at it: {group, channel,
    events, turns, rows}."""
    from lighthouse.testing import home as homes
    ag = home                                         # the context side's home: Lighthouse's own (step 21)
    homes.build(home, GROUP, homes.TEST_ACTORS, CWD)
    import io
    from context_lines import serve
    from context_lines import server_for
    from lighthouse.agents.execution.harnesses import records
    said = records.reply_parts("seed-answer", [{"type": "agent_message", "payload": {"text": "Done."}, "text": "Done."}])
    said += [records.reply_end("seed-answer", "end_turn"),           # an answer's records and a file touched: their
             {"type": "file_touched", "id": "touched:seed", "payload": {"path": f"{CWD}/a.py", "how": "read"}}]  # types
    serve(server_for(), [json.dumps({"op": "insert", "id": 1, "gatherer": GROUP, "properties": {"channel": "c2"},
                                     "events": said})], io.StringIO())
    conn = joined(os.path.join(ag, "log.db"))         # the log, the context side's database attached
    conn.execute("PRAGMA synchronous = OFF")
    rnd = random.Random(seed)
    s = Session(conn, rnd, homes.AT - 40 * 86400.0)
    s.put("group", {"group": GROUP}, eid=f"group:{CHANNEL}:first")      # in the group, as its first call places it
    turns = 0
    while s.n < events:
        s.turn(per_turn)
        turns += 1
        if turns % 500 == 0:
            say(f"  {s.n} events, {turns} turns")
    s.flush()
    conn.commit()
    rows = conn.execute("SELECT count(*) FROM events").fetchone()[0]
    conn.close()
    return {"group": GROUP, "channel": CHANNEL, "cwd": CWD, "events": s.n, "turns": turns, "rows": rows}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("home")
    ap.add_argument("--events", type=int, default=100_000)
    ap.add_argument("--per-turn", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if os.path.exists(a.home):
        raise SystemExit(f"{a.home} exists already")
    os.environ["LIGHTHOUSE_HOME"] = os.path.abspath(a.home)
    got = build(os.path.abspath(a.home), a.events, a.per_turn, a.seed)
    with open(os.path.join(a.home, "long_session.json"), "w") as fh:
        json.dump(got, fh)
    print(json.dumps(got))
