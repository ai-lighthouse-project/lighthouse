"""The tests' context source (app.toml): before each call, an `environment_update` for each file under the call's folder
modified since the conversation's last call was answered (`since`; none the first time), as a policy shows one -- "File
a.py was changed on disk" -- its id the folder, the file and the moment, so the same change found twice is stored
once."""
import os

from lighthouse_app.context_source import Call, ContextSource, run


class Notices(ContextSource):
    def before_call(self, call: Call) -> list:
        if call.since is None or not call.folder:
            return []
        root = os.path.abspath(call.folder)
        found = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                path = os.path.join(folder, name)
                try:
                    mtime = os.stat(path).st_mtime
                except OSError:
                    continue
                if mtime > call.since:
                    found.append((mtime, os.path.relpath(path, root)))
        source = f"notices:{root}"
        return [{"type": "environment_update", "id": f"environment_update:{source}:{rel}@{round(mtime, 3)}",
                 "payload": {"subject": rel, "what": f"File {rel} was changed on disk", "timestamp": round(mtime, 3),
                             "source": source},
                 "properties": {"cwd": root}, "text": f"{rel}: File {rel} was changed on disk"}
                for mtime, rel in sorted(found)]


if __name__ == "__main__":
    run(Notices)
