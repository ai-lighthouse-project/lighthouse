# A stand-in harness for terminal_speed.py and chat_speed.py: in a terminal, echoes what is typed at once ("[got <it>]"),
# and on "F<n>" prints n bytes of text in 64 KiB writes, then "[done <n>]"; with PROBE_BOX, its message box drawn after
# each, as Claude Code's (the sessions' tests' fake's), so the platform types a message into it; with PROBE_GOT, each
# read also written to that file, with when (epoch seconds), as a JSON line {"at", "got"}: when the harness had it.
# Elsewhere (`ag home
# ...`, `ag new ...`) as the sessions' tests' fake ag -- but `ag home insert` done by ag's own code with
# PROBE_REAL_INSERT (what a platform that still runs the command for its writes pays: a Python and ag started).
import json, os, sys, time
if sys.argv[1:3] == ["home", "insert"]:
    if os.environ.get("PROBE_REAL_INSERT"):
        from lighthouse.agents.context.home.__main__ import main
        sys.exit(main(sys.argv[2:]))
    print("{}"); sys.exit(0)
if sys.argv[1:2] == ["home"]:
    sys.exit(0)
if sys.argv[1:2] == ["new"]:
    os.makedirs(os.path.join(os.environ["LIGHTHOUSE_HOME"], "groups", sys.argv[2]), exist_ok=True)
    open(os.path.join(os.environ["LIGHTHOUSE_HOME"], "groups", sys.argv[2] + ".toml"), "w").write('policy = "p"\n')
    sys.exit(0)
if "-p" not in sys.argv:
    import tty
    tty.setraw(0)
    box = ("\x1b[2K" + "\u2500" * 30 + "\r\n\x1b[2K\u276f \r\n\x1b[2K" + "\u2500" * 30 + "\x1b[1A\x1b[3G").encode() \
        if os.environ.get("PROBE_BOX", "") not in ("", "0") else b""
    os.write(1, b"fake terminal ready\r\n" + box)
    line = (b"x" * 78) + b"\r\n"
    log = open(os.environ["PROBE_GOT"], "a") if os.environ.get("PROBE_GOT") else None
    while True:
        got = os.read(0, 1024)
        if log is not None:
            log.write(json.dumps({"at": time.time(), "got": got.decode("utf-8", "replace")}) + "\n")
            log.flush()
        if not got or got == b"\x04":
            sys.exit(0)
        if got.startswith(b"F"):
            n = int(got[1:].decode() or "1000000")
            block = line * (65536 // len(line))
            sent = 0
            while sent < n:
                os.write(1, block)
                sent += len(block)
            os.write(1, b"[done %d]\r\n" % n + box)
        else:
            os.write(1, b"[got " + got + b"]\r\n" + box)
for line in sys.stdin:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "ok"}), flush=True)
