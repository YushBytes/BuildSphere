"""
Filesystem-level regression tests for code-generator / self-healer path
containment (manifest values are partly LLM-derived and must never place a
file outside the project directory).

These tests assert on what actually exists on disk afterwards, not only on
return values or raised exceptions.
"""
import contextlib
import io
import os
from pathlib import Path

import pytest

from src.code_generator.file_writer import write_project
from src.security import UnsafePathError, contained_path, validate_relative_path

ESCAPE_PATHS = [
    "../escaped.txt",
    "../../escaped.txt",
    "a/../../escaped.txt",
    "..\\escaped.txt",              # Windows separator, must be caught on POSIX too
    "a\\..\\..\\escaped.txt",
    "/etc/escaped.txt",             # POSIX absolute
    "\\escaped.txt",                # Windows root-relative
    "C:\\escaped.txt",              # drive absolute
    "C:escaped.txt",                # drive relative
    "\\\\server\\share\\escaped.txt",  # UNC
    "file.txt:stream",              # NTFS alternate data stream
    "a/./b.txt",
    "a//b.txt",
    "",
    "bad\x00name.txt",
    "nul.txt",                      # Windows reserved device
    "COM1",
    "dir./x.txt",                   # Windows strips trailing dots -> aliasing
    "dir /x.txt",
]


@pytest.fixture
def isolated_workspace(tmp_path, monkeypatch):
    """WORKSPACE_ROOT = tmp/ws, with tmp/ itself as the 'outside world' to inspect for escapes."""
    from src import config as config_module

    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv("WORKSPACE_ROOT", str(workspace))
    config_module.get_settings.cache_clear()
    yield workspace
    config_module.get_settings.cache_clear()


def _files_outside(root: Path, allowed_dir: Path):
    allowed = allowed_dir.resolve()
    return [
        p for p in root.rglob("*")
        if p.is_file() and allowed not in p.resolve().parents
    ]


def _quiet(fn, *args, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args, **kwargs)


def _make_dir_link(link: Path, target: Path) -> None:
    """Directory symlink, or a junction on Windows when symlinks need privileges."""
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    pytest.skip("Cannot create directory links in this environment")


# ── validate_relative_path / contained_path ────────────────────────────────

@pytest.mark.parametrize("bad", ESCAPE_PATHS)
def test_validate_relative_path_rejects_unsafe(bad):
    with pytest.raises(UnsafePathError):
        validate_relative_path(bad)


@pytest.mark.parametrize("good", [
    "prisma/schema.prisma",
    "src/app/api/bookings/route.ts",
    "src/app/api/items/[id]/route.ts",
    "src/components/LoginButton.tsx",
    ".env.example",
])
def test_validate_relative_path_accepts_project_files(good):
    assert str(validate_relative_path(good)) == good


def test_contained_path_rejects_symlinked_directory_escape(tmp_path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    _make_dir_link(root / "src", outside)

    with pytest.raises(UnsafePathError):
        contained_path(root, "src/evil.txt")


# ── write_project ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", [p for p in ESCAPE_PATHS if p])
def test_write_project_rejects_escape_and_writes_nothing(tmp_path, bad):
    project = tmp_path / "ws" / "proj"
    files = {"prisma/schema.prisma": "ok", bad: "pwned"}

    with pytest.raises(UnsafePathError):
        write_project(str(project), files, workspace_root=tmp_path / "ws")

    # All-or-nothing: the valid file was not written either, and nothing leaked anywhere.
    assert not (project / "prisma" / "schema.prisma").exists()
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_write_project_rejects_output_dir_outside_workspace(tmp_path):
    with pytest.raises(UnsafePathError):
        write_project(str(tmp_path / "elsewhere"), {"a.txt": "x"}, workspace_root=tmp_path / "ws")
    assert not (tmp_path / "elsewhere").exists()


def test_write_project_refuses_to_write_through_symlinked_directory(tmp_path):
    workspace = tmp_path / "ws"
    project = workspace / "proj"
    outside = tmp_path / "outside"
    project.mkdir(parents=True)
    outside.mkdir()
    _make_dir_link(project / "src", outside)

    with pytest.raises(UnsafePathError):
        write_project(str(project), {"src/components/X.tsx": "pwned"}, workspace_root=workspace)
    assert list(outside.rglob("*")) == []


# ── generate_project end to end ────────────────────────────────────────────

MALICIOUS_ROUTES = ["/../../../ESCAPED_ROUTE", "/api/..\\..\\..\\ESCAPED", "C:\\temp\\x", "/api/ok/../../..", "/api/a:b"]
MALICIOUS_COMPONENTS = ["../../../ESCAPED_COMPONENT", "..\\..\\EVIL", "/abs/Evil", "Evil\nexport const x = 1", "nul"]


def test_generate_project_unsafe_manifest_cannot_escape_project_dir(isolated_workspace):
    from src.code_generator.generator import generate_project

    manifest = {
        "business_name": "Victim",
        "plugins": ["google_auth"],
        "db_tables": ["users", "bad table; drop", "x\nmodel Evil {}"],
        "api_routes": ["/api/auth"] + MALICIOUS_ROUTES,
        "ui_components": ["LoginButton"] + MALICIOUS_COMPONENTS,
        "env_vars": ["GOOGLE_CLIENT_ID", "X\nINJECTED=1"],
    }
    summary = _quiet(generate_project, manifest, [])
    project_dir = Path(summary["output_dir"]).resolve()

    # Nothing outside the project directory — anywhere under tmp.
    assert _files_outside(isolated_workspace.parent, project_dir) == []
    assert project_dir.parent == isolated_workspace.resolve()

    # Valid entries are still generated.
    assert (project_dir / "src" / "app" / "api" / "auth" / "route.ts").exists()
    assert (project_dir / "src" / "components" / "LoginButton.tsx").exists()
    assert (project_dir / "prisma" / "schema.prisma").exists()

    # Every unsafe value is reported, none silently used.
    skipped_fields = [s["field"] for s in summary["skipped_unsafe"]]
    assert skipped_fields.count("api_routes") == len(MALICIOUS_ROUTES)
    assert skipped_fields.count("ui_components") == len(MALICIOUS_COMPONENTS)
    assert skipped_fields.count("db_tables") == 2
    assert skipped_fields.count("env_vars") == 1

    env = (project_dir / ".env.example").read_text(encoding="utf-8")
    assert "INJECTED" not in env
    assert "model Evil" not in (project_dir / "prisma" / "schema.prisma").read_text(encoding="utf-8")


def test_generate_project_sanitizes_figma_tag_data_in_generated_code(isolated_workspace):
    from src.code_generator.generator import generate_project

    manifest = {"business_name": "Shop", "plugins": [], "db_tables": [], "api_routes": [],
                "ui_components": ["ProductCard"], "env_vars": []}
    tag_results = [{
        "component": "ProductCard",
        "props": ["price", "bad-prop", "x}) ; alert(1); ({"],
        "api_route": '/api/x"); fetch("https://evil.example',
        "plugin": "inventory\nimport evil from 'evil'",
        "description": "card\nconsole.log('injected')",
    }]
    summary = _quiet(generate_project, manifest, tag_results)
    content = (Path(summary["output_dir"]) / "src" / "components" / "ProductCard.tsx").read_text(encoding="utf-8")

    assert "evil.example" not in content
    assert 'fetch("/api/data")' in content
    assert "\nimport evil" not in content
    assert "\nconsole.log('injected')" not in content
    assert "price?: string" in content
    assert "alert(1)" not in content


def test_output_name_isolates_projects_with_the_same_business_name(isolated_workspace):
    from src.code_generator.generator import generate_project

    manifest = {"business_name": "Gym", "plugins": [], "db_tables": ["users"], "api_routes": [],
                "ui_components": [], "env_vars": []}
    a = _quiet(generate_project, manifest, [], output_name="run-aaa")
    b = _quiet(generate_project, manifest, [], output_name="run-bbb")

    assert Path(a["output_dir"]).name == "run-aaa"
    assert Path(b["output_dir"]).name == "run-bbb"
    assert a["output_dir"] != b["output_dir"]


@pytest.mark.parametrize("bad_name", ["../x", "a/b", "", "x" * 101, "C:"])
def test_invalid_output_name_is_rejected_before_any_write(isolated_workspace, bad_name):
    from src.code_generator.generator import generate_project

    manifest = {"business_name": "Gym", "plugins": [], "db_tables": [], "api_routes": [],
                "ui_components": [], "env_vars": []}
    with pytest.raises(ValueError):
        _quiet(generate_project, manifest, [], output_name=bad_name)
    assert list(isolated_workspace.parent.rglob("*.*")) == []


def test_default_output_dir_is_still_the_business_name_slug(isolated_workspace):
    from src.code_generator.generator import generate_project

    manifest = {"business_name": "Iron Works Gym", "plugins": [], "db_tables": [], "api_routes": [],
                "ui_components": [], "env_vars": []}
    summary = _quiet(generate_project, manifest, [])
    assert Path(summary["output_dir"]).name == "iron-works-gym"


# ── self-healer ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad", ["../escaped.tsx", "..\\escaped.tsx", "/abs.tsx", "C:\\x.tsx"])
def test_healer_apply_fix_rejects_traversal(tmp_path, bad):
    from src.self_healer.healer import _apply_fix

    project = tmp_path / "proj"
    project.mkdir()
    with pytest.raises(UnsafePathError):
        _apply_fix({"file_path": bad, "fixed_content": "x"}, str(project))
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_healer_apply_fix_refuses_symlinked_directory(tmp_path):
    from src.self_healer.healer import _apply_fix

    project = tmp_path / "proj"
    outside = tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    _make_dir_link(project / "src", outside)

    with pytest.raises(UnsafePathError):
        _apply_fix({"file_path": "src/components/X.tsx", "fixed_content": "x"}, str(project))
    assert list(outside.rglob("*")) == []
