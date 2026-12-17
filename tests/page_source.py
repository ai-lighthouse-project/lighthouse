"""The platform's page as one text, as page.html held it before it was split into frontend/ (application_layer/server/DESIGN.md,
steps A3 and after): its markup (frontend/compositor/index.html), its styles (those src/styles.ts imports, in order) and its
script (src/main.tsx's modules: each one main.tsx imports, then each of theirs, in import order) -- what it imports of
the workspace's packages (frontend/packages/: `@lighthouse/<name>`) among them. For the tests that read the page."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONT = os.path.join(ROOT, "frontend", "compositor")
SRC = os.path.join(FRONT, "src")
CHAT = os.path.join(ROOT, "apps", "chat", "panel")       # Chat's panel (every agent's pane), built the same way
PACKAGES = os.path.join(ROOT, "frontend", "packages")
MODULE = '<script type="module" src="/src/main.tsx"></script>'
# an import of a module or a stylesheet, relative: `import "./x.css";`, `... from "../y/z";` (written without its
# extension, as Vite finds it: z.js, z.ts or z.tsx) or `... from "./w.js"`; or of a package of the workspace's,
# `... from "@lighthouse/ui/format"`, its file as the package's exports name it
IMPORT = re.compile(r"""(?:^import\s+|\bfrom\s+)["'](\.{1,2}/[^"']+|@lighthouse/[^"']+)["']""", re.M)
EXTENSIONS = (".js", ".ts", ".tsx")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _found(path: str):
    """The file an import names: itself if it has its extension, else the one Vite would take; None if none is there."""
    if os.path.splitext(path)[1] in EXTENSIONS + (".css",):
        return path if os.path.exists(path) else None
    return next((path + ext for ext in EXTENSIONS if os.path.exists(path + ext)), None)


def _package(spec: str):
    """The file an import of a package of the workspace's names (`@lighthouse/<name>[/<sub>]`): its package.json's export
    of it; None for none such."""
    name, _, sub = spec[len("@lighthouse/"):].partition("/")
    manifest = os.path.join(PACKAGES, name, "package.json")
    if not os.path.isfile(manifest):
        return None
    with open(manifest, encoding="utf-8") as fh:
        exports = json.load(fh).get("exports") or {}
    target = exports.get("./" + sub if sub else ".")
    return os.path.normpath(os.path.join(PACKAGES, name, target)) if isinstance(target, str) else None


def _imports(path: str) -> list:
    found = (_package(m) if m.startswith("@lighthouse/") else _found(os.path.normpath(os.path.join(os.path.dirname(path), m)))
             for m in IMPORT.findall(_read(path)))
    return [p for p in found if p]


def script_files(front: str = FRONT) -> list:
    """The paths of the script's modules: main.tsx's, then each one's own, depth first, each once (`front`: the page's,
    or another built as it is -- CHAT)."""
    seen, out = set(), []

    def visit(path):
        for p in _imports(path):
            if p.endswith(EXTENSIONS) and p not in seen:
                seen.add(p)
                out.append(p)
                visit(p)
    visit(os.path.join(front, "src", "main.tsx"))
    return out


def script(front: str = FRONT) -> str:
    return "".join(_read(p) for p in script_files(front))


def styles(front: str = FRONT) -> str:
    return "".join(_read(p) for p in _imports(os.path.join(front, "src", "styles.ts")))


def text(front: str = FRONT) -> str:
    """The whole page (`front`: or Chat's panel, CHAT): its styles in its head, its script where the module's tag is."""
    head, rest = _read(os.path.join(front, "index.html")).split("</head>", 1)
    return (head + "<style>\n" + styles(front) + "</style>\n</head>"
            + rest.replace(MODULE, "<script>\n" + script(front) + "</script>", 1))
