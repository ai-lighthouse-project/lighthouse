"""A machine's folders, listed: a start box's Browse… (the machines service's `listing`). The folders in one folder of the
machine a start runs on -- folders only, hidden ones (".name") left out, at most LIMIT of them, with `more` when there
were more. Standard library alone: this file is run there as it is (`python3 -I -c`, found.py's way), and imported here
for This Mac.

    list_dir(path)   -> {dir (the folder, a full path), home (its user's home folder there), folders (names, in order),
                        more}; OSError where it is not a folder, or can't be read -- said as it is.

Run as a program it prints one JSON line: {"got": ...} or {"error": why}, from argv[1] = {"dir": path or ""}."""
import json
import os
import sys

#: the most folders one listing gives (`more` says there were more)
LIMIT = 500


def list_dir(path):
    home = os.path.expanduser("~")
    real = os.path.abspath(os.path.expanduser(path or home))
    if not os.path.isdir(real):
        raise NotADirectoryError(f"{path or real}: not a folder")
    names = []
    with os.scandir(real) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if not entry.is_dir():           # (a link followed: a folder it points to is one)
                    continue
            except OSError:
                continue
            names.append(entry.name)
    names.sort()
    more = len(names) > LIMIT
    return {"dir": real, "home": home, "folders": names[:LIMIT], "more": more}


if __name__ == "__main__":
    try:
        request = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
        print(json.dumps({"got": list_dir(request.get("dir") or "")}))
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
