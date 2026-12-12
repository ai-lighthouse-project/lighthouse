// The Files panel's disk operations on a linked machine. The supervisor runs this worker as its own user.
// Inputs are JSON over stdin. A raw read sends bytes directly on the supervisor stream.
export const WORKER = String.raw`
import base64, collections, getpass, json, os, select, stat, sys, time, uuid

MAX_TEXT = 2_000_000
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache",
        ".pytest_cache", ".ruff_cache", ".tox", ".DS_Store"}

class Conflict(Exception):
    pass

def visible(name):
    return name not in SKIP and not name.endswith(".ag-edit")

def checked(path, root):
    if not os.path.isabs(path) or not os.path.isabs(root):
        raise ValueError("give an absolute path and its root")
    real, top = os.path.realpath(path), os.path.realpath(root)
    if os.path.commonpath([real, top]) != top:
        raise ValueError(f"{path} is outside {root}")
    return real

def open_regular(real):
    # Nonblocking open prevents a file replaced by a FIFO from hanging the worker.
    handle = os.fdopen(os.open(real, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb")
    if stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
        return handle
    handle.close()
    raise ValueError(f"{real} is not a regular file")

def version(info):
    return f"{info.st_mtime_ns}-{info.st_size}"

def listing(real):
    entries = []
    with os.scandir(real) as listing:
        for entry in listing:
            if not visible(entry.name):
                continue
            if len(entries) >= 2000:
                return entries, True
            try:
                info = entry.stat()
            except OSError:
                continue
            if stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode):
                entries.append(dict(name=entry.name, dir=stat.S_ISDIR(info.st_mode),
                                    size=info.st_size, mtime=info.st_mtime))
    return entries, False

def file_list(real):
    if not os.path.isdir(real):
        raise ValueError(f"{real} is not a directory")
    todo, files, until = collections.deque([""]), [], time.monotonic() + 2
    while todo:
        parent = todo.popleft()
        try:
            with os.scandir(os.path.join(real, parent)) as entries:
                for entry in entries:
                    if time.monotonic() > until or len(files) >= 20000:
                        return files, True
                    if not visible(entry.name):
                        continue
                    rel = os.path.join(parent, entry.name)
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            todo.append(rel)
                        elif entry.is_file():
                            files.append(rel)
                    except OSError:
                        continue
        except OSError:
            continue
    return files, False

def has_access_metadata(fd):
    if sys.platform.startswith("linux"):
        return bool(os.listxattr(fd))  # Includes the POSIX access ACL when one exists.
    if sys.platform == "darwin":
        import ctypes
        import errno
        libc = ctypes.CDLL(None, use_errno=True)
        libc.flistxattr.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        libc.flistxattr.restype = ctypes.c_ssize_t
        length = libc.flistxattr(fd, None, 0, 0)
        if length < 0:
            raise OSError(ctypes.get_errno(), "could not check file attributes")
        if length:
            names = ctypes.create_string_buffer(length)
            if libc.flistxattr(fd, names, length, 0) != length:
                raise OSError(ctypes.get_errno(), "could not check file attributes")
            # macOS manages this provenance marker on new inodes. Other attributes may
            # affect access or carry file content and are not safe to drop.
            if set(names.raw.split(b"\0")) - {b"", b"com.apple.provenance"}:
                return True
        libc.acl_get_fd_np.argtypes = [ctypes.c_int, ctypes.c_int]
        libc.acl_get_fd_np.restype = ctypes.c_void_p
        libc.acl_free.argtypes = [ctypes.c_void_p]
        acl = libc.acl_get_fd_np(fd, 0x100)  # ACL_TYPE_EXTENDED
        if acl:
            libc.acl_free(acl)
            return True
        if ctypes.get_errno() == errno.ENOENT:
            return False
        raise OSError(ctypes.get_errno(), "could not check the file's access control list")
    return True  # No metadata check for this operating system.

def put(real, asked):
    import fcntl
    text = asked.get("text")
    if not isinstance(text, str):
        raise ValueError("give the file's text")
    data = text.encode("utf-8")
    if len(data) > MAX_TEXT:
        raise ValueError(f"text exceeds {MAX_TEXT} bytes")
    directory = os.open(os.path.dirname(real), os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        return save(directory, os.path.basename(real), data, asked)
    finally:
        os.close(directory)

def save(directory, name, data, asked):
    try:
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        current = None
    if not asked.get("force") and (version(current) if current else None) != (asked.get("base") or None):
        raise Conflict("changed on disk since you opened it")
    original = None
    try:
        if current:
            if not stat.S_ISREG(current.st_mode):
                raise ValueError("only regular files can be saved")
            if not current.st_mode & 0o222:
                raise PermissionError("file is read-only")
            original = os.open(name, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
            if not same_file(current, os.fstat(original)):
                raise Conflict("changed on disk while saving")
            if current.st_nlink != 1 or current.st_mode & 0o7000 or getattr(current, "st_flags", 0) or has_access_metadata(original):
                raise PermissionError("saving would replace file links, flags, permissions or attributes")
        return replace_file(directory, name, data, current)
    finally:
        if original is not None:
            os.close(original)

def same_file(before, after):
    return (before.st_dev, before.st_ino, before.st_ctime_ns) == (after.st_dev, after.st_ino, after.st_ctime_ns)

def replace_file(directory, name, data, current):
    temp = "." + uuid.uuid4().hex + ".ag-edit"
    # Let the filesystem apply the same umask and default ACL as edit/create to a new file.
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if current else 0o666, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            if current:
                made = os.fstat(fd)
                if (current.st_uid, current.st_gid) != (made.st_uid, made.st_gid) or has_access_metadata(fd):
                    raise PermissionError("saving would change the file's ownership or access controls")
                os.fchmod(fd, stat.S_IMODE(current.st_mode))
                try:
                    latest = os.stat(name, dir_fd=directory, follow_symlinks=False)
                except FileNotFoundError:
                    raise Conflict("changed on disk while saving") from None
                if not same_file(current, latest):
                    raise Conflict("changed on disk while saving")
                os.replace(temp, name, src_dir_fd=directory, dst_dir_fd=directory)
            else:
                try:
                    os.link(temp, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
                except FileExistsError:
                    raise Conflict("changed on disk while saving") from None
            return {"version": version(os.fstat(fd))}
    finally:
        try:
            os.unlink(temp, dir_fd=directory)
        except FileNotFoundError:
            pass

def call(a):
    op = a["op"]
    if op == "home":
        return {"home": os.path.expanduser("~"), "choose": None}
    path = a.get("path")
    if not isinstance(path, str):
        raise ValueError("give a file or folder path")
    if op in ("folder", "target"):
        path = os.path.expanduser(path) if path == "~" or path.startswith("~/") else path
    real = checked(path, a["root"])
    if op == "folder":
        if not os.path.isdir(real):
            raise ValueError(f"{path} is not a directory")
        return {"path": real}
    if op == "target":
        info = os.stat(real)
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError(f"{path} is not a file or folder")
        return {"path": real, "dir": stat.S_ISDIR(info.st_mode)}
    if op == "list":
        entries, more = listing(real)
        return {"real": real, "entries": entries, "more": more,
                "user": getpass.getuser(), "home": os.path.expanduser("~")}
    if op == "files":
        files, more = file_list(real)
        return {"dir": path, "files": sorted(files, key=lambda p: (p.count("/"), p.lower())),
                "more": more, "git": False}
    if op == "create":
        if not os.path.basename(path.rstrip("/")) or os.path.lexists(path):
            raise ValueError(f"{path} already exists")
        os.makedirs(os.path.dirname(real), exist_ok=True)
        if a.get("dir"):
            os.mkdir(real)
        else:
            with open(real, "xb"):
                pass
        return {"path": real, "dir": bool(a.get("dir"))}
    if op == "put":
        return put(real, a)
    if op == "about" and os.path.isdir(real):
        return {"path": path, "real": real, "kind": "folder"}
    try:
        handle = open_regular(real)
    except FileNotFoundError:
        if op == "text":
            return {"version": None, "missing": True}
        raise
    with handle:
        info = os.fstat(handle.fileno())
        stamp = version(info)
        if op == "about":
            return {"path": path, "real": real, "size": info.st_size, "mtime": info.st_mtime,
                    "version": stamp, "head": base64.b64encode(handle.read(8192)).decode("ascii")}
        if op == "text":
            if a.get("have") == stamp:
                return {"version": stamp, "same": True}
            data = handle.read(MAX_TEXT + 1)
            if len(data) > MAX_TEXT:
                raise ValueError(f"text exceeds {MAX_TEXT} bytes")
            return {"version": stamp, "text": data.decode("utf-8")}
        if op == "raw":
            if stamp != a["version"]:
                raise Conflict("file changed before it could be read")
            handle.seek(a["start"])
            remaining = a["end"] - a["start"]
            while remaining:
                chunk = handle.read(min(remaining, 65536))
                if not chunk:
                    raise Conflict("file changed while it was being read")
                sys.stdout.buffer.write(chunk)
                remaining -= len(chunk)
            return None
    raise ValueError("unknown file operation")

if not select.select([sys.stdin], [], [], 30)[0]:
    sys.exit(1)
line = sys.stdin.buffer.readline()
if not line:
    sys.exit(1)
asked = json.loads(line)
try:
    value = call(asked)
    if asked["op"] != "raw":
        print(json.dumps({"value": value}, ensure_ascii=True))
except (OSError, ValueError, Conflict) as error:
    if asked["op"] == "raw":
        sys.exit(1)
    if isinstance(error, Conflict):
        status = 409
    elif isinstance(error, PermissionError):
        status = 403
    elif isinstance(error, FileNotFoundError):
        status = 404
    else:
        status = 400
    print(json.dumps({"status": status, "message": str(error)}, ensure_ascii=True))
`;
