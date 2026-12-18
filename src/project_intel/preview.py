"""Static preview recipes and safe representation of live runtime documents."""

import ast
import html
import io
import json
import re
import tarfile
from html.parser import HTMLParser
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.platform.models import Project
from src.platform.services.errors import NotFoundError

from .models import RepositorySnapshot, SnapshotFile
from .source import SourceUnavailable, verified_content

_PATH = re.compile(r"[a-zA-Z0-9_./~-]{1,240}\Z")
_ENV = re.compile(r"\b(?:os\.environ\[|(?:os\.getenv|os\.environ\.get)\(\s*)[\"']([A-Z][A-Z0-9_]{0,63})[\"']")
_SUPPORTED_ENV = {"PORT", "HOME", "DATABASE_URL", "BUILDSPHERE_SQLITE_PATH"}
_JS_ENV = re.compile(r"\bprocess\.env\.([A-Z][A-Z0-9_]{0,63})")
_DEPENDENCY = re.compile(r"[A-Za-z_@][A-Za-z0-9_.@/-]{0,99}\Z")
SOURCE_LIMIT = 4 * 1024 * 1024
MODERN_STACKS = {"vite", "express", "flask"}
NODE_PACKAGES = {
    "express": "5.3.0",
    "react": "19.3.1",
    "react-dom": "19.3.1",
    "vite": "7.3.8",
    "@vitejs/plugin-react": "5.2.0",
    "typescript": "7.1.2",
}


def modern_recipe(sources: dict[str, str]) -> tuple[str | None, str | None, list[str]]:
    if "package.json" in sources:
        try:
            manifest = json.loads(sources["package.json"])
            packages = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
            if not isinstance(packages, dict):
                raise ValueError
            if "next" in packages:
                return (
                    None,
                    None,
                    [
                        "Next.js server rendering, native dependencies and build workers "
                        "need a separately verified offline profile."
                    ],
                )
            if any(
                name not in NODE_PACKAGES
                or version not in {NODE_PACKAGES[name], "^" + NODE_PACKAGES[name], "~" + NODE_PACKAGES[name]}
                for name, version in packages.items()
            ):
                return None, None, ["This dependency declaration is outside the curated offline package profile."]
            if "vite" in packages and "index.html" in sources:
                return "vite", "index.html", []
            entry = manifest.get("main", "index.js")
            if "express" in packages and entry in {"index.js", "server.js", "app.js"} and entry in sources:
                return "express", entry, []
        except (ValueError, TypeError, AttributeError):
            return None, None, ["The package manifest could not be parsed."]
    requirements = [
        line.strip()
        for line in sources.get("requirements.txt", "").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if "app.py" in sources and requirements and all(line.lower() == "flask==3.1.3" for line in requirements):
        return "flask", "app.py", []
    return None, None, []


def scoped_snapshot(db: Session, project: Project, version: str) -> RepositorySnapshot:
    snapshot = db.get(RepositorySnapshot, version)
    if snapshot is None or (snapshot.project_id, snapshot.organization_id) != (project.id, project.organization_id):
        raise NotFoundError("Source version not found in this project.")
    return snapshot


def snapshot_plan(db: Session, project: Project, snapshot: RepositorySnapshot) -> tuple[dict, dict[str, str]]:
    rows = list(db.scalars(select(SnapshotFile).where(SnapshotFile.snapshot_id == snapshot.id).limit(401)))
    sources: dict[str, str] = {}
    reasons = []
    names = set()
    if len(rows) > 400 or sum(row.size_bytes for row in rows) > SOURCE_LIMIT:
        return {"stack": None, "blockers": ["The snapshot exceeds the preview input budget."], "environment": []}, {}
    for row in rows:
        path = row.path
        pieces = PurePosixPath(path).parts
        if (
            not _PATH.fullmatch(path)
            or path.startswith("/")
            or ".." in pieces
            or any(p.startswith(".") for p in pieces)
        ):
            if path in {".env.example", ".env.sample", ".env.template"} and row.content_status == "stored":
                try:
                    names.update(re.findall(r"(?m)^\s*([A-Z][A-Z0-9_]{0,63})\s*=", verified_content(project, row)))
                except SourceUnavailable:
                    pass
            continue
        if row.content_status != "stored":
            if path.endswith((".py", ".html", ".css", ".js", ".json")):
                reasons.append("A required source or application asset is withheld or outside the text-file budget.")
            continue
        try:
            sources[path] = verified_content(project, row)
        except SourceUnavailable:
            reasons.append("A source entry failed content verification and cannot be staged.")
    stack = None
    entry = None
    ecosystem = None
    dependencies: set[str] = set()
    if "package.json" in sources:
        ecosystem = "Node.js"
        try:
            manifest = json.loads(sources["package.json"])
            if isinstance(manifest, dict) and isinstance(manifest.get("dependencies"), dict):
                dependencies.update(name for name in manifest["dependencies"] if _DEPENDENCY.fullmatch(name))
        except (ValueError, RecursionError):
            reasons.append("The package manifest could not be parsed.")
    if "app.py" in sources:
        ecosystem = "Python"
        requirements = [
            line.strip()
            for line in sources.get("requirements.txt", "").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        for requirement in requirements:
            if match := re.match(r"[A-Za-z0-9_.-]{1,100}", requirement):
                dependencies.add(match[0])
        if requirements:
            reasons.append(
                "Python dependencies require a curated offline recipe. This profile supports standard-library WSGI."
            )
        elif "pyproject.toml" in sources or "setup.py" in sources:
            reasons.append("Package-managed Python projects need an approved offline build recipe.")
        else:
            try:
                tree = ast.parse(sources["app.py"])
            except (SyntaxError, ValueError):
                reasons.append("app.py does not parse as Python.")
            else:
                if any(isinstance(node, ast.FunctionDef) and node.name == "app" for node in tree.body):
                    stack, entry = "python", "app.py"
                else:
                    reasons.append("The Python recipe requires a top-level WSGI app(environ, start_response) function.")
    elif "index.html" in sources and "package.json" not in sources:
        stack, entry = "static", "index.html"
        ecosystem = "HTML"
    else:
        reasons.append("Supported recipes are dependency-free static HTML and standard-library Python WSGI.")
    for path, source in sources.items():
        if path.endswith(".py"):
            names.update(_ENV.findall(source))
        elif path.endswith((".js", ".ts", ".tsx", ".mjs")):
            names.update(_JS_ENV.findall(source))
    modern, modern_entry, modern_reasons = modern_recipe(sources)
    if modern:
        stack, entry = modern, modern_entry
        reasons = [
            reason
            for reason in reasons
            if not reason.startswith(("Supported recipes", "Python dependencies", "The Python recipe"))
        ]
    reasons.extend(modern_reasons)
    if len(names) > 80:
        reasons.append("The snapshot references more environment names than the preview budget allows.")
    if stack in {"python", *MODERN_STACKS} and names - _SUPPORTED_ENV:
        reasons.append("The source references environment variables without disposable defaults in this profile.")
    return {
        "stack": stack,
        "entry": entry,
        "blockers": sorted(set(reasons)),
        "environment": [{"name": name, "disposable_default": name in _SUPPORTED_ENV} for name in sorted(names)[:80]],
        "ecosystem": ecosystem,
        "dependencies": sorted(dependencies)[:40],
        "build": "Offline Vite build"
        if stack == "vite"
        else "Curated offline dependencies"
        if stack in MODERN_STACKS
        else "Compile Python sources"
        if stack == "python"
        else "Stage imported HTML"
        if stack
        else None,
        "database": "Disposable SQLite in sandbox memory" if stack in {"python", "flask"} else None,
        "interactive": stack in MODERN_STACKS,
    }, sources


def pack_sources(sources: dict[str, str]) -> bytes:
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as archive:
        for name, source in sorted(sources.items()):
            data = source.encode()
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))
    return result.getvalue()


class PassiveDocument(HTMLParser):
    # Keep a passive subset: inline styles are restricted by the opaque frame's
    # CSP and URL-bearing HTML attributes are never reconstructed.
    tags = set(
        (
            "main header footer nav section article aside div span p h1 h2 h3 h4 h5 h6 strong em b i small "
            "ol ul li table thead tbody tr td th pre code blockquote figure figcaption dl dt dd details summary br hr"
        ).split()
    )
    stripped = {"script", "iframe", "object", "svg", "math", "template", "title"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip: list[str] = []
        self.style = False

    def handle_starttag(self, tag, attrs):
        if tag in self.stripped:
            self.skip.append(tag)
        if tag == "style" and not self.skip:
            self.style = True
            self.parts.append("<style>")
        if not self.skip and tag in self.tags:
            allowed = {"id", "class", "style", "aria-label", "lang", "dir"}
            attributes = "".join(
                f' {key}="{html.escape(value, quote=True)}"'
                for key, value in attrs
                if key in allowed and value is not None
            )
            self.parts.append(f"<{tag}{attributes}>")

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag == "style" and self.style:
            self.style = False
            self.parts.append("</style>")
        elif tag in self.tags and tag not in {"br", "hr"}:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if self.style and not self.skip:
            # HTMLParser treats style as raw text. Discard markup delimiters
            # entirely so malformed closing tags cannot escape the style block.
            if "<" not in data:
                self.parts.append(data)
        elif not self.skip:
            self.parts.append(html.escape(data))


def passive_document(mime: str, body: bytes) -> str:
    text = body.decode("utf-8", errors="replace")
    if mime == "text/html":
        parser = PassiveDocument()
        parser.feed(text)
        parser.close()
        if parser.style:
            parser.parts.append("</style>")
        return "".join(parser.parts)
    if mime in {"text/plain", "application/json"}:
        return f"<pre>{html.escape(text, quote=False)}</pre>"
    return "<p>This response media type cannot be rendered in the private viewer.</p>"
